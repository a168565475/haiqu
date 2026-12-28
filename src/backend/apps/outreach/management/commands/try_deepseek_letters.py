"""获客写信换 DeepSeek 的试做（M11）：对一份假客户名单各做一遍，答卷存成文件，数据库里什么都不留。

只在临时库里跑，正式环境不让跑；不发信，不改任何设置；走的就是正式的那几个函数和提示词，只把模型换掉。
"""
import json
import time
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.ai_gateway.llm.base import LLMError, LLMRequest, LLMResponse
from apps.ai_gateway.models import AISettings
from apps.ai_gateway.registry import new_client
from apps.ai_gateway.services import chat_config, estimate_cost
from apps.mailer.models import InboundCategory, InboundMessage, Mailbox, SecurityMode
from apps.organizations.models import Employee
from apps.outreach import claims, letter_check, replies, reply_drafts, sequences, super_letters, verification
from apps.outreach.client_templates import CLIENT_VERSION
from apps.outreach.generation import localize
from apps.outreach.models import Evidence, InboundLink, LeadCompany, LeadContact, PainList, TemplateSet, VerifyStatus

LANGUAGES = ("de", "fr")
FAKE_DOMAINS = (".example", ".test")
TRIAL_DATABASES = ("hq_letters_trial", "test_")
TROUBLES = (LLMError, ValidationError, localize.LocalizeError, reply_drafts.ReplyDraftError)


class Recorder:
    """每次调用记一行：哪一步、成没成、格式有没有要第二次、几秒、多少钱。"""

    def __init__(self, inner, cost):
        self.inner, self.cost, self.step, self.calls = inner, cost, "", []
        self.product_card = ""
        self.drafts: list[dict] = []  # 自由写的两步：每一稿原样，和这一稿查出来的全部

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        started, row = time.monotonic(), {"step": self.step, "task": request.task}
        try:
            response = self.inner.complete_json(request)
        except LLMError as exc:
            self.calls.append({**row, "ok": False, "code": exc.code, "error": str(exc)[:300], "blank_answers": getattr(exc, "blank_answers", 0), "seconds": round(time.monotonic() - started, 1)})
            raise
        if request.task == super_letters.WRITE_TASK:  # 判有没有出处时，对着它当时看到的产品卡
            parts = [request.user.partition(f"\n{title}\n")[2].partition("\n\n---\n\n")[0] for title in ("PRODUCT", "SECOND PRODUCT")]
            self.product_card = "\n\n搭配的产品：\n".join(part for part in parts if part)
        if request.task in (super_letters.WRITE_TASK, reply_drafts.TASK):
            self.drafts.append({"第几稿": len(self.drafts) + 1, "写的": response.data})
        elif self.drafts and request.task in RAW:
            self.drafts[-1][RAW[request.task]] = response.data
        self.calls.append({
            **row, "ok": True, "format_retries": int(response.raw.get("format_retries") or 0),
            "blank_answers": int(response.raw.get("blank_answers") or 0), "seconds": round(time.monotonic() - started, 1),
            "input_tokens": response.input_tokens, "cached_tokens": response.cached_tokens, "output_tokens": response.output_tokens,
            "cost_usd": str(self.cost(response.input_tokens, response.output_tokens, response.cached_tokens) or 0)})
        return response


RAW = {claims.TASK: "逐条核对_AI原始", super_letters.CHECK_TASK: "原来那道AI检查_原始"}


@contextmanager
def watched(llm: Recorder):
    """把每一稿的核对结果记全：重写以后就看不到的第一稿的问题也留下，程序查的和 AI 查的分开放。只看，不改结果。"""
    check, rules = claims.check, super_letters._program_check

    def claims_check(texts, material, client, *, cards=(), theirs=""):
        found = check(texts, material, client, cards=cards, theirs=theirs)
        program = claims.by_program(texts, cards, theirs)
        amounts = reply_drafts._amounts(texts["reply"]) if "reply" in texts else []
        llm.drafts[-1].update({"逐条核对_程序": [*amounts, *program], "逐条核对_AI": [item for item in found if item not in program]})
        return found

    def program_check(*args, **options):
        llm.drafts[-1]["写信规矩_程序"] = issues = rules(*args, **options)
        return issues

    with patch("apps.outreach.claims.check", claims_check), patch("apps.outreach.super_letters._program_check", program_check):
        yield


@contextmanager
def undone():
    """里面写进数据库的，出来就撤回：标准信和超级信用的是同一个联系人，不能同时有两组。"""
    with transaction.atomic():
        yield
        transaction.set_rollback(True)


def prepare() -> None:
    """用客户给的五封，打开 AI 读回信。已经是这样就不写，免得几份一起跑时互相等。"""
    AISettings.load()
    AISettings.objects.filter(classify_replies=False).update(classify_replies=True)
    call_command("load_client_templates", verbosity=0, stdout=open("/dev/null", "w"))
    TemplateSet.objects.filter(is_active=True).exclude(version=CLIENT_VERSION).update(is_active=False)
    TemplateSet.objects.filter(is_active=False, version=CLIENT_VERSION).update(is_active=True)


def check_companies(rows: list[dict]) -> None:
    for row in rows:
        for text in (row["website_url"], *([row["contact"]["email"]] if "contact" in row else []), *(page["url"] for page in row.get("pages", []))):
            if not text.split("/")[2 if "//" in text else 0].endswith(FAKE_DOMAINS):
                raise CommandError(f"{row['key']} 不是假域名（只收 .example、.test），不做。")


class Trial:
    def __init__(self, llm: Recorder):
        self.llm = llm
        user = get_user_model().objects.create_user(username=f"trial_{uuid4().hex[:8]}")
        self.employee = Employee.objects.create(user=user, employee_code=f"T{uuid4().hex[:6].upper()}", display_name="试做", email="lily@hitree.example")
        self.mailbox = Mailbox.objects.create(
            email_address=f"{uuid4().hex[:8]}@hitree.example", display_name="Lily Chen", username="", smtp_host="none.example", smtp_port=1025,
            smtp_security=SecurityMode.NONE, is_active=True, owner_employee=self.employee)
        prepare()

    def step(self, out: dict, name: str, work) -> None:
        """一步做不成，记下原因接着做下一步。"""
        self.llm.step, self.llm.drafts = name, []
        try:
            with transaction.atomic():
                out[name] = work()
        except TROUBLES as exc:
            out[name] = {"failed": super_letters._message(exc)}
        if self.llm.drafts:
            out[name].update({"重写了几遍": len(self.llm.drafts) - 1, "每一稿": self.llm.drafts})

    def verify(self, row: dict) -> dict:
        """官网核验：网页文字已经给好，直接判，不抓网页。"""
        out: dict = {"key": row["key"], "company": row["name"]}
        company = LeadCompany(**{name: row[name] for name in ("name", "website_url", "country_code", "notes")})
        self.step(out, "官网核验", lambda: verification.ai_verdict(company, row["pages"], self.llm))
        out["分级规则"] = "默认" if verification.grading_rules() == verification.DEFAULT_GRADING_RULES else "改过的（用的是这份）：" + verification.grading_rules()
        out["calls"], self.llm.calls = self.llm.calls, []
        return out

    def run(self, row: dict) -> dict:
        company, contact = self._customer(row)
        out: dict = {"key": row["key"], "company": row["name"]}
        if "super" in row:  # 只重跑超级信；写了产品就用指定的，像业务员在页面上改选那样
            with undone():
                self.step(out, "超级开发信", lambda: self._super(company, contact, row["super"]))
            out["calls"], self.llm.calls = self.llm.calls, []
            return out
        with undone():
            self.step(out, "五封", lambda: self._five(contact))
            if "failed" not in out["五封"]:
                sequence = contact.sequences.get()
                self.step(out, "发前检查", lambda: self._check(sequence))
                self._translations(out, "五封", out["五封"]["letters"])
                sequences.approve(sequence=sequence, actor_employee=self.employee)  # 只为了回信草稿里带上我们发的那封；没有发信程序在跑，出来就撤回
                link = self._reply(row, contact, sequence)
                self.step(out, "回信分类", lambda: self._classify(link))
                if row["reply"]["expected_label"] in reply_drafts.AUTO_LABELS:
                    self.step(out, "回信草稿", lambda: self._draft(link))
        with undone():
            self.step(out, "超级开发信", lambda: self._super(company, contact))
            if "letters" in out["超级开发信"]:
                self._translations(out, "超级开发信", out["超级开发信"]["letters"])
        out["calls"], self.llm.calls = self.llm.calls, []
        return out

    def _customer(self, row: dict) -> tuple[LeadCompany, LeadContact]:
        company = LeadCompany.objects.create(owner_employee=self.employee, **{name: row[name] for name in (
            "name", "website_url", "country_code", "company_type", "product_categories")})
        for item in row["evidence"]:
            Evidence.objects.create(company=company, retrieved_at=timezone.now(), **item)
        # 语言写成英文：德语、法语每家都要译，由下面统一译，不让生成时自己先译一遍
        contact = LeadContact.objects.create(company=company, **{**row["contact"], "language_code": "en"})
        return company, contact

    def _five(self, contact) -> dict:
        sequence = sequences.generate_sequence(contact=contact, actor_employee=self.employee, llm=self.llm)
        return {**{name: sequence.generation.get(name) for name in ("variant", "values", "values_zh", "evidence_refs", "issues", "warnings", "notes_zh")},
                "letters": _letters(sequence)}

    def _check(self, sequence) -> dict:
        result = letter_check.check(sequence, llm=self.llm).generation["ai_check"]
        return {"problems": result["problems"], "summary_zh": result["summary_zh"]}

    def _translations(self, out: dict, name: str, letters: list[dict]) -> None:
        source = [(row["step"], row["subject"], row["body"]) for row in letters]
        for language in LANGUAGES:
            def work(language=language):
                done = localize.translate_letters(source, language, self.llm)
                return {"letters": [{"step": step, "subject": done[step][0], "body": super_letters.with_marker(body, done[step][1])} for step, _, body in source]}

            self.step(out, f"{name}_{language}", work)

    def _reply(self, row: dict, contact, sequence) -> InboundLink:
        first = sequence.drafts.get(step_number=1).outbound_message
        inbound = InboundMessage.objects.create(
            mailbox=self.mailbox, message_id=f"<{uuid4().hex}@trial.example>", from_address=contact.email, from_name=contact.full_name,
            subject=f"Re: {first.subject}"[:500], text_body=row["reply"]["text"], received_at=timezone.now(), category=InboundCategory.REPLY,
            counterpart_email=contact.email_normalized, outbound_message=first)
        return InboundLink.objects.create(inbound=inbound, contact=contact, company=contact.company, sequence=sequence, owner_employee=self.employee)

    def _classify(self, link) -> dict:
        found = replies._ai_classify(link.inbound, self.llm)
        return {"label": found[0], "summary_zh": found[1]} if found else {"failed": "没有判断出来，原因见调用记录"}

    def _draft(self, link) -> dict:
        link = reply_drafts.draft(link, llm=self.llm)
        return {"subject": link.reply_subject, "body": link.reply_body, "check_zh": link.reply_check_zh}

    def _super(self, company, contact, chosen: dict | None = None) -> dict:
        pains = super_letters.find_pains(company, self.llm)
        if not pains:
            return {"pains": [], "skipped": "没找出能用的痛点，照规矩要业务员自己写，这里就不写了"}
        PainList.objects.create(company=company, status=VerifyStatus.DONE, items=pains)
        company = LeadCompany.objects.get(pk=company.pk)
        options = super_letters.clean_options({"pain": 0, "product": pains[0]["product"], **(chosen or {})}, company)
        sequence = super_letters.generate(contact=LeadContact.objects.get(pk=contact.pk), options=options, actor_employee=self.employee, llm=self.llm)
        sequence = type(sequence).objects.get(pk=sequence.pk)  # 检查结果和海报是后来存的，重新读一遍
        poster = getattr(sequence, "poster", None)
        return {"product_card": self.llm.product_card, "pains": pains, "instruction_zh": sequence.generation["instruction_zh"], "issues": sequence.generation["issues"], "letters": _letters(sequence),
                "poster": poster.texts if poster else None, "ai_check": sequence.generation["ai_check"]["problems"]}


def _letters(sequence) -> list[dict]:
    return [{"step": draft.step_number, "subject": draft.subject, "body": draft.body, "subject_zh": draft.subject_zh, "body_zh": draft.body_zh}
            for draft in sequence.drafts.order_by("step_number")]


COLUMNS = ("调用", "第一次就对", "重要一次才对", "重要以后还不对", "别的原因没成", "回空白", "秒", "美元")
WRONG_FORMAT = ("SCHEMA_MISMATCH", "BAD_RESPONSE")


def _counts(calls: list[dict]) -> list:
    done = [call for call in calls if call["ok"]]
    wrong = sum(call.get("code") in WRONG_FORMAT for call in calls)
    again = sum(bool(call["format_retries"]) for call in done)
    return [len(calls), len(done) - again, again, wrong, len(calls) - len(done) - wrong, sum(call["blank_answers"] for call in calls),
            round(sum(call["seconds"] for call in calls), 1), sum((Decimal(call.get("cost_usd", "0")) for call in calls), Decimal(0)).quantize(Decimal("0.0001"))]


def table(folder: Path) -> str:
    """总表：每家每步调用几次、格式几次才对、几秒、多少钱；没写的、没做成的单独列。"""
    lines = [f"| 客户 | 步骤 | {' | '.join(COLUMNS)} |", "|" + "---|" * (len(COLUMNS) + 2)]
    everything, skipped, failed = [], [], []
    for path in sorted(folder.glob("*.json")):
        out = json.loads(path.read_text(encoding="utf-8"))
        name = f"{out['key']} {out['company']}"
        for step in dict.fromkeys(call["step"] for call in out["calls"]):
            lines.append(f"| {name} | {step} | {' | '.join(map(str, _counts([call for call in out['calls'] if call['step'] == step])))} |")
        everything += out["calls"]
        steps = {step: value for step, value in out.items() if isinstance(value, dict)}
        skipped += [f"- {name}：{step}，{value['skipped']}" for step, value in steps.items() if "skipped" in value]
        failed += [f"- {name}：{step}，{value['failed']}" for step, value in steps.items() if "failed" in value]
    lines.append(f"| 合计 | | {' | '.join(map(str, _counts(everything)))} |")
    return "\n".join([*lines, "", "## 没写", "", *(skipped or ["没有。"]), "", "## 没做成", "", *(failed or ["没有。"])]) + "\n"


class Command(BaseCommand):
    help = "试做：假客户各写一遍开发信、译文、检查、回信，用 DeepSeek。只在 hq_letters_trial 开头的临时库里跑，数据全部撤回。"

    def add_arguments(self, parser):
        parser.add_argument("companies", help="假客户名单（JSON）；带 pages 的是官网核验题")
        parser.add_argument("--out", required=True, help="答卷放哪个目录")
        parser.add_argument("--only", action="append", default=[], help="只做这几家，写 key")
        parser.add_argument("--model", default="deepseek-flash")
        parser.add_argument("--effort", default="low")
        parser.add_argument("--table", action="store_true", help="不做题，只把已有答卷汇成总表")

    def handle(self, *args, **options):
        folder = Path(options["out"])
        if options["table"]:
            (folder / "总表.md").write_text(table(folder), encoding="utf-8")
            return
        if settings.OUTREACH_ENVIRONMENT == "production" or not connection.settings_dict["NAME"].startswith(TRIAL_DATABASES):
            raise CommandError("只能在 hq_letters_trial 开头的临时库里跑。")
        rows = json.loads(Path(options["companies"]).read_text(encoding="utf-8"))
        rows = [row for row in (rows if isinstance(rows, list) else rows["companies"]) if not options["only"] or row["key"] in options["only"]]
        check_companies(rows)
        config = chat_config(model=options["model"], reasoning_effort=options["effort"])
        if config.provider != "deepseek":
            raise CommandError("这里只试 DeepSeek 的型号。")
        folder.mkdir(parents=True, exist_ok=True)
        client = self.client(config)
        before = self.balance(config)
        with transaction.atomic(), patch("apps.outreach.site_reading.deepen", return_value=0):  # 假网址，不去读官网
            recorder = Recorder(client, lambda i, o, c: estimate_cost(config, i, o, c))
            trial = Trial(recorder)
            for row in rows:
                with watched(recorder):
                    out = trial.verify(row) if "pages" in row else trial.run(row)  # 带网页文字的是官网核验题
                (folder / f"{row['key']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
                self.stdout.write(f"{row['key']} {row['name']}：{len(out['calls'])} 次调用，没做成的步骤 {[k for k, v in out.items() if isinstance(v, dict) and 'failed' in v] or '没有'}")
            transaction.set_rollback(True)
        self.stdout.write(f"账号余额：开始 {before or '查不到'}，结束 {self.balance(config) or '查不到'}")

    def client(self, config):
        """直接用第一个 Key，不换、不在库里记用量：用量这里自己记。"""
        if not config.keys or not config.keys[0].secret:
            raise CommandError("没有能用的 DeepSeek Key。")
        return new_client(config, config.keys[0].secret)

    def balance(self, config) -> str:
        return new_client(config, config.keys[0].secret).balance() if config.keys and config.keys[0].secret else ""
