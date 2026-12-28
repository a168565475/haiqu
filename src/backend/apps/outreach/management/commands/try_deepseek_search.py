"""上网搜换 DeepSeek 的试做（M11-T10）：真的上网搜，答卷存成文件，数据库里什么都不留。

只在临时库里跑，正式环境不让跑；走的就是正式的那几个函数和提示词，只把模型换掉。留下的、被筛掉的都存，还存它看过的网址。
"""
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from rest_framework.exceptions import ValidationError

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.money import yuan
from apps.ai_gateway.registry import new_client
from apps.ai_gateway.services import chat_config, estimate_cost
from apps.ai_gateway.writing import SEARCH_MODEL
from apps.assistant import web_search
from apps.organizations.models import Employee
from apps.outreach import online_research, people_ai, search
from apps.outreach.finders import FinderError
from apps.outreach.models import LeadCompany, SearchChannel
from apps.outreach.normalization import normalize_domain

from .try_deepseek_letters import TRIAL_DATABASES

TROUBLES = (LLMError, ValidationError, FinderError)


class Recorder:
    """每次调用记一行；上网搜的那次，把它的原始回答和看过的网址也留下。"""

    def __init__(self, inner, cost):
        self.inner, self.cost, self.calls, self.found = inner, cost, [], {}

    def _kept(self, request, ask):
        started, row = time.monotonic(), {"task": request.task}
        try:
            response = ask()
        except LLMError as exc:
            self.calls.append({**row, "ok": False, "code": exc.code, "error": str(exc)[:300], "seconds": round(time.monotonic() - started, 1)})
            raise
        self.calls.append({**row, "ok": True, "seconds": round(time.monotonic() - started, 1), "input_tokens": response.input_tokens, "cached_tokens": response.cached_tokens,
                           "output_tokens": response.output_tokens, "search_calls": response.raw.get("search_calls", 0), "format_retries": response.raw.get("format_retries", 0),
                           "cost_cny": str(yuan(self.cost(response.input_tokens, response.output_tokens, response.cached_tokens) or 0))})
        return response

    def complete_json(self, request):
        return self._kept(request, lambda: self.inner.complete_json(request))

    def search_json(self, request, options):
        response = self._kept(request, lambda: self.inner.search_json(request, options))
        pages = list(response.raw.get("pages") or [])
        site = normalize_domain(options.read_first)
        self.found = {"它的原始回答": response.data, "打开的网页": pages, "搜的词": list(response.raw.get("queries") or []),
                      "换过的出处": [{"它原来写的": before, "换成": after} for before, after in response.raw.get("changed_urls") or []], "看过的网址": list(response.raw.get("sources") or []),
                      **({"有没有打开官网": any(normalize_domain(url) == site for url in pages)} if site else {})}
        return response


def _lead(row: dict) -> LeadCompany:
    return LeadCompany.objects.create(name=row["name"], website_url=row.get("website", ""), country_code=row.get("country", ""), product_categories=row.get("products", []))


def _searches(row, llm, employee) -> dict:
    run = search.queue_search(market=row["market"], product=row["product"], buyer_type=row.get("buyer_type", ""), employee=employee)
    run = search.execute(run, llm=llm)
    if run.error:
        return {"failed": run.error}
    return {"数一数": run.counts, "说明": run.notes, "公司": [
        {"结果": item.get_result_display(), "名字": item.name, "网站": item.website, "国家": item.country_code, "类型": item.company_type, "产品": item.products,
         "公开邮箱": item.public_email, "理由": item.reason} for item in run.candidates.order_by("created_at")]}


def _dropped(rows: list[dict], kept: list[str], name: str, sources: list[str]) -> list[dict]:
    """原始回答里有、最后没留下的，连原因。"""
    gone = [row for row in rows if " ".join(str(row.get(name) or "").split()) not in kept]
    return [{**row, "为什么": "已经不在那儿了" if row.get("still_there") is False else "出处对不上它看过的网站" if not search._seen(normalize_domain(str(row.get("source_url") or "")) or "-", sources)
             else "重复、超过条数或内容不全"} for row in gone]


def _people(row, llm, employee) -> dict:
    kept = _kept_people(row, llm)
    return {**kept, "筛掉的": _dropped(llm.found["它的原始回答"]["people"], [item["名字"] for item in kept["留下的人"]], "full_name", llm.found["看过的网址"])}


def _kept_people(row, llm) -> dict:
    return {"留下的人": [{"名字": item.full_name, "职位": item.title, "邮箱": item.email, "领英": item.linkedin_url, "决策人": item.decision_maker, "出处": item.source_url}
                     for item in people_ai.find_people(_lead(row), llm=llm)]}


def _research(row, llm, employee) -> dict:
    findings, _ = online_research.search_company(_lead(row), llm=llm)
    return {"留下的事": [{"哪方面": item.topic, "事": item.fact_zh, "原文": item.fact, "产品": item.product, "出处": item.source_url} for item in findings],
            "筛掉的": _dropped(llm.found["它的原始回答"]["findings"], [item.fact for item in findings], "fact", llm.found["看过的网址"])}


def _web(row, llm, employee) -> dict:
    asker = SimpleNamespace(earlier=[("use_skill", {"skill": "research"})], refused=(), tester_id=1, employee=employee)
    with patch("apps.assistant.web_search.get_llm_client", lambda: llm):
        found = web_search.search_web(asker, {"question": row["question"], "country": row.get("country", "")})
    sources = llm.found["看过的网址"]
    gone = [item for item in llm.found["它的原始回答"]["findings"] if not search._seen(normalize_domain(item["source_url"]) or "-", sources)]
    return {"留下的事": found.data["findings"], "筛掉的": [{**item, "为什么": "出处对不上它看过的网站"} for item in gone], "没查到的": found.data["not_found"], "网页": (found.action or {}).get("pages", [])}


KINDS = {"searches": ("找客户", _searches), "people": ("找联系人", _people), "research": ("背调", _research), "web": ("智能体上网查", _web)}


class Command(BaseCommand):
    help = "试做：用 DeepSeek 真的上网搜一遍考题。只在 hq_letters_trial 开头的临时库里跑，数据全部撤回。"

    def add_arguments(self, parser):
        parser.add_argument("questions", help="考题（JSON），分 searches、people、research、web 四类")
        parser.add_argument("--out", required=True, help="答卷放哪个目录")
        parser.add_argument("--only", action="append", default=[], help="只做这几道，写 key")
        parser.add_argument("--effort", default="low")

    def handle(self, *args, **options):
        if settings.OUTREACH_ENVIRONMENT == "production" or not connection.settings_dict["NAME"].startswith(TRIAL_DATABASES):
            raise CommandError("只能在 hq_letters_trial 开头的临时库里跑。")
        questions, folder = json.loads(Path(options["questions"]).read_text(encoding="utf-8")), Path(options["out"])
        folder.mkdir(parents=True, exist_ok=True)
        config = chat_config(model=SEARCH_MODEL, reasoning_effort=options["effort"])
        client = self.client(config)
        for kind, (title, work) in KINDS.items():
            for row in questions.get(kind, []):
                if options["only"] and row["key"] not in options["only"]:
                    continue
                llm = Recorder(client, lambda i, o, c: estimate_cost(config, i, o, c))
                out = {"key": row["key"], "哪一类": title, "题": row, **self.one(work, row, llm), **llm.found, "调用": llm.calls}
                (folder / f"{row['key']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
                self.stdout.write(f"{row['key']} {title}：{'没做成，' + out['failed'] if 'failed' in out else '做成了'}；"
                                  f"搜了 {sum(call.get('search_calls', 0) for call in llm.calls)} 次，打开 {len(out.get('打开的网页', []))} 页，{round(sum(call['seconds'] for call in llm.calls))} 秒")

    def one(self, work, row: dict, llm: Recorder) -> dict:
        """一道一道做，做完就撤回。库里原有的线索先藏起来，不把别家的网址发出去。"""
        with transaction.atomic(), patch("apps.outreach.search._ai_ready", lambda: (True, "")):
            LeadCompany.objects.update(website_domain="", name="-")
            SearchChannel.objects.filter(code=search.OPENAI_WEB).update(is_enabled=True, paused_at=None, daily_limit=0, monthly_limit=0)  # 0 是不限
            user = get_user_model().objects.create_user(username=f"trial_{uuid4().hex[:8]}")
            employee = Employee.objects.create(user=user, employee_code=f"T{uuid4().hex[:6].upper()}", display_name="试做")
            try:
                with transaction.atomic():
                    result = work(row, llm, employee)
            except TROUBLES as exc:
                result = {"failed": str(exc)[:300]}
            transaction.set_rollback(True)
        return result

    def client(self, config):
        """直接用第一个 Key，用量这里自己记。"""
        if not config.keys or not config.keys[0].secret:
            raise CommandError("没有能用的 DeepSeek Key。")
        return new_client(config, config.keys[0].secret)
