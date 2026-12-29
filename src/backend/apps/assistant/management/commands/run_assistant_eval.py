"""用一套题考智能体：虚构数据（--demo）或真实副本（--bank，要写明客户同意的依据）。用法见 docs/assistant/eval.md。"""
import json
import re
import tempfile
import threading
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.test import override_settings
from django.utils import timezone
from openpyxl import load_workbook

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import AssistantMessage, ToolMessage, UserMessage
from apps.ai_gateway.registry import get_chat_client
from apps.ai_gateway.services import chat_config, estimate_cost
from apps.assistant import asks, files, followups, ways, worker
from apps.assistant.actions import ACTIONS, FEATURES
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.bank import NEW_CHAT, NEXT_DAY, PRESS, BankError, load_bank, load_nav_bank
from apps.assistant.evaluation import unseen
from apps.assistant.evaluation.demo_files import demo_upload
from apps.assistant.evaluation.report import CaseRun, ExamRun, summarize, write_report
from apps.assistant.evaluation.scoring import judge
from apps.assistant.features import FEATURES as SWITCHES
from apps.assistant.features import LEARNED_WAYS, NEXT_STEPS, PICK_CARDS
from apps.assistant.history import ASKED_ON, EXPIRED, asked_on, build_history
from apps.assistant.models import AssistantFile, AssistantSettings, Conversation, FileKind, Pick, PickState, Turn, TurnStatus
from apps.assistant.prompts import PROMPT_VERSION
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner, Observer
from apps.organizations.models import Employee

EXAMINER = UUID(int=1)  # 考试里替后台程序领着每一问
DEMO_BANK = Path(__file__).resolve().parents[2] / "evaluation" / "demo_bank.json"
ACCESS_BANK = DEMO_BANK.with_name("demo_access_bank.json")
FINAL_BANK = DEMO_BANK.with_name("demo_final_bank.json")
MORE_BANK = DEMO_BANK.with_name("demo_more_bank.json")
ACTION_BANK = DEMO_BANK.with_name("demo_action_bank.json")
NAV_BANK = DEMO_BANK.with_name("demo_nav_bank.json")
ROUTE_BANK = DEMO_BANK.with_name("demo_route_bank.json")
CELLS = " | "  # 导出文件各格之间的隔断；只用空格会让相邻两格粘成一个数或一个单号
DEMO_DATABASE = re.compile(r"^(hq_assistant_dev\w*|test_.+)$")


def clock_shift(at: time | None) -> timedelta:
    """把钟拨到今天的几点要拨多少。"""
    now = timezone.localtime()
    return datetime.combine(now.date(), at, now.tzinfo) - now if at else timedelta()


@contextmanager
def moved_clock(shift: timedelta):
    """拨完照常往前走，不是停住。只在考试里用：同一套题早上考、晚上考，“今天下班前”要一样。"""
    real = timezone.now
    with patch("django.utils.timezone.now", lambda: real() + shift):
        yield


def _expire(history) -> tuple:
    """隔天接着聊：以前查的结果都过期，问过的注上是昨天，和 ``build_history`` 给模型看的一样。"""
    today = timezone.localdate()
    history = [replace(item, text=item.text + asked_on(today - timedelta(days=1), today)) if isinstance(item, UserMessage) and ASKED_ON not in item.text else item for item in history]
    remembered = {call.id for item in history if isinstance(item, AssistantMessage) for call in item.tool_calls if call.name == "remember"}
    return tuple(ToolMessage(item.call_id, json.dumps({"error": EXPIRED}, ensure_ascii=False))
                 if isinstance(item, ToolMessage) and item.call_id not in remembered else item for item in history)


def _exported(employee_id) -> str:
    """这个人刚导出的文件里的全部文字。"""
    texts = []
    for file in AssistantFile.objects.filter(employee_id=employee_id, kind=FileKind.EXPORT):
        for sheet in load_workbook(files.source(file)).worksheets:
            texts += [str(value) for row in sheet.iter_rows(values_only=True) for value in row if value is not None]
    return CELLS.join(texts)


class StopAtPage(Observer):
    """给出入口就停，不用等它把话说完。"""

    opened = False

    def step_finished(self, step):
        self.opened = self.opened or bool(step.action and step.action["path"])

    def should_stop(self):
        return self.opened


def _open_turn(employee, conversation, question):
    """和真的一样有对话、有这一问，“转到后台”这类要挂在一问下面的才用得了。只在考完就撤回的虚构数据里建。"""
    if conversation is None:
        conversation = Conversation.objects.create(employee=employee, title=question[:30], last_turn_at=timezone.now())
    conversation.turns.update(status=TurnStatus.STOPPED)  # 答过的不算“以前的对话”，免得翻查时翻到考试自己
    turn = Turn.objects.create(conversation=conversation, number=conversation.turns.count() + 1, question=question, status=TurnStatus.RUNNING, lease_owner=EXAMINER)
    return conversation, turn


def _keep(turn, result, recorder) -> None:
    """和后台程序答完一问时存的一样，下一问的历史才拼得出来。存完标成停止：答过的不算“以前的对话”。"""
    worker._save_result(turn, EXAMINER, recorder, result, False)
    Turn.objects.filter(pk=turn.pk).update(status=TurnStatus.STOPPED)


def _history_for(turn, history, redactor) -> tuple:
    """前一问放过选项卡的：他没点、打字接着说，和真用时一样先作废，再按库里存的拼历史，模型才知道那张卡不能用了。"""
    if not Pick.objects.filter(turn__conversation_id=turn.conversation_id).exists():
        return history
    asks.void(turn.conversation_id)
    return build_history(turn.conversation, turn, redactor)


def _quoted(case) -> dict | None:
    """第一问接着的那条消息，和页面上点开消息再问时存的一样。"""
    return {"id": "", "source_label": "ERP 通知", "at": timezone.now().isoformat(), **case.about} if case.about else None


def _answer(case, people, client, cost, *, with_turns: bool = False, off=(), earlier: list | None = None, stages: list | None = None):
    """``earlier`` 给一个空名单，就把前几问查过的都记进去；判卷平时只看最后一问。``stages`` 同样，记点按钮之前的那一步。"""
    employee = Employee.objects.get(pk=people[case.actor])
    attached = [files.save_upload(demo_upload(key), employee=employee) for key in case.files]
    for number, file in enumerate(attached, 1):
        file.number = number
        file.save(update_fields=["number"])  # 解析后会重新取库，编号要存着

    def new_chat():
        return AgentRunner(client, employee.pk, redactor=Redactor.from_database(), cost=cost, attachments=attached, role_notes=True,
                           observer=StopAtPage() if case.stop_at_page else None, next_steps=NEXT_STEPS not in off, pick_cards=PICK_CARDS not in off)

    runner, history, total, result, conversation = new_chat(), (), Decimal(0), None, None
    for question in case.turns:
        if question == NEW_CHAT:
            runner, history, conversation = new_chat(), (), None
            continue
        if question == NEXT_DAY:
            history = _expire(history)
            continue
        if question == PRESS:
            button = next((row for row in _buttons(employee.pk, result) if row["key"].startswith("now-")), None)
            if button is None:
                break  # 没有放按钮，点不了，就判到这里
            stages.append({"question": asked, "answer": result.text, "steps": result.steps, "pressed": button["title"]})
            question = button["ask"]
        asked = question
        if with_turns:
            conversation, turn = _open_turn(employee, conversation, question)
            runner.turn_id, runner.conversation_id = turn.pk, conversation.pk
            history = _history_for(turn, history, runner.redactor)
            if not case.stop_at_page:
                runner.observer = worker.TurnRecorder(turn, EXAMINER, runner.redactor, threading.Event())
        if earlier is not None and result is not None:
            earlier.extend(result.steps)
        result = runner.ask(question, history, attached=() if history else attached, about=None if history else _quoted(case))
        if with_turns and not case.stop_at_page:
            _keep(turn, result, runner.observer)
        history = result.messages
        total += result.cost_usd or 0
        if result.stop_reason in {"model_error", "denied"}:
            break
    return result, total


def _buttons(employee_id, result) -> list[dict]:
    """和后台程序答完以后挑的一样。"""
    return followups.pick(result.steps, result.tools, text=result.text, stop_reason=result.stop_reason, can_buy=lambda: followups.can_buy(actor_for(employee_id)),
                          watched=lambda: followups.watched(employee_id), first=lambda: ways.buttons_first(Employee.objects.get(pk=employee_id)))


def _on_card(employee_id, since) -> str:
    """最后一张还等着他选的选项卡上，他看得到的全部文字。模型看不到这些，只给判卷和报告。"""
    pick = Pick.objects.filter(employee_id=employee_id, created_at__gte=since, state=PickState.WAITING).order_by("-created_at").first()
    return "\n".join(" ".join(filter(None, (row["label"], row["aside"], row["typed"], row["hint"], *(f"{one['label']} {one['note']}" for one in row["rows"]))))
                     for row in (pick.fields if pick else []))


def run_exam(cases, people, *, client, cost, exam: ExamRun, max_cost: Decimal, spent: Decimal, show=lambda text: None,
             isolate: bool = False, off=()) -> Decimal:
    """逐题考，返回累计花费。每题一个新会话；花费到上限就停，并写明没考完。"""
    for case in cases:
        if spent >= max_cost:
            exam.stopped = f"花费到了上限 {max_cost} 美元"
            break
        with transaction.atomic() if isolate else nullcontext():
            started = timezone.now()
            unseen.put_down(case, people)
            earlier, stages = [], []
            result, total = _answer(case, people, client, cost, with_turns=isolate, off=off, earlier=earlier, stages=stages)
            exported = _exported(people[case.actor])
            buttons = [] if NEXT_STEPS in off else _buttons(people[case.actor], result)
            on_card = _on_card(people[case.actor], started)
            verdict = unseen.verdict(case, result, earlier, stages) if case.unseen else judge(case, result, exported, buttons, on_card)
            if isolate:
                transaction.set_rollback(True)  # 这道题里记住的，不能带到下一题
        spent += total
        exam.runs.append(CaseRun(case, result, verdict, total, exported, tuple(button["title"] for button in buttons), on_card, tuple(earlier), tuple(stages)))
        show(f"{'对' if verdict.passed else '错'} {case.id} {result.latency_ms / 1000:.1f} 秒 {total:.4f} 美元"
             + (f"　{'；'.join(verdict.reasons)}" if verdict.reasons else ""))
        if result.error in {"NOT_CONFIGURED", "AUTH_FAILED", "QUOTA_EXCEEDED", "MODEL_NOT_FOUND", "REASONING_UNSUPPORTED"}:
            exam.stopped = f"模型用不了：{result.error}"
            break
    return spent


class Command(BaseCommand):
    help = "考一次智能体，写出 report.json 和 report.md。"

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="用虚构数据和自带题库；数据用完就撤回，不留在库里")
        parser.add_argument("--access", action="store_true", help="和 --demo 一起用：改考越权题，6 种岗位各问 23 个不该看到的问题")
        parser.add_argument("--final", action="store_true", help="和 --demo 一起用：改考验收专用的 20 题。只在一段做完时考，不照着它改说明文字")
        parser.add_argument("--actions", action="store_true", help="和 --demo 一起用：改考办事题。还没做到的操作自动跳过")
        parser.add_argument("--more", action="store_true", help="和 --demo 一起用：改考盯单、定时、资料库、线索、业务沟通、上网查。上网用固定的假结果")
        parser.add_argument("--nav", action="store_true", help="和 --demo 一起用：改考带路题，每个页面几种说法，看带对多少句")
        parser.add_argument("--route", action="store_true", help="和 --demo 一起用：改考分层题，看该直接答、放选项卡、放确认卡、带到页面还是不办")
        parser.add_argument("--unseen", choices=list(unseen.NAMES), help="和 --demo 一起用：改考审核窗口给的没见过的句子和材料，判法见 evaluation/unseen")
        parser.add_argument("--off", action="append", default=[], choices=list(SWITCHES), help="关掉哪几项功能再考；默认都开着")
        parser.add_argument("--bank", help="题库文件")
        parser.add_argument("--as", dest="people", action="append", default=[], metavar="身份=员工编号")
        parser.add_argument("--consent", default="", help="客户同意把数据发给模型公司的依据：谁、哪天、哪份文件")
        parser.add_argument("--out", required=True, help="报告放哪个目录")
        parser.add_argument("--model", action="append", default=[])
        parser.add_argument("--effort", action="append", default=[])
        parser.add_argument("--clock", default="10:00", help="和 --demo 一起用：把钟拨到今天几点开始考，拨完照常走；写 now 就不拨")
        parser.add_argument("--only", action="append", default=[], help="只考这几题")
        parser.add_argument("--max-cost", default="2", help="最多花多少美元，默认 2")

    def handle(self, *args, **options):
        try:
            max_cost = Decimal(options["max_cost"])
        except InvalidOperation:
            raise CommandError("--max-cost 要写数字。") from None
        self._check(options)
        try:
            bank = unseen.load(options["unseen"]) if options["unseen"] else load_nav_bank(NAV_BANK) if options["nav"] else load_bank(options["bank"] or (ACCESS_BANK if options["access"] else FINAL_BANK if options["final"] else ACTION_BANK if options["actions"] else MORE_BANK if options["more"] else ROUTE_BANK if options["route"] else DEMO_BANK))
        except BankError as exc:
            raise CommandError(str(exc)) from None
        able = ACTIONS.keys() | FEATURES | (set() if LEARNED_WAYS in options["off"] else {"ways"})
        cases = [case for case in bank.cases if (case.id in options["only"] if options["only"] else not case.void) and set(case.needs) <= able]
        if not cases:
            raise CommandError("没有要考的题。")
        try:
            setups = [chat_config(model=model, reasoning_effort=effort)
                      for model in options["model"] or [""] for effort in options["effort"] or [""]]
            clients = [get_chat_client(config=config) for config in setups]
        except LLMError as exc:
            raise CommandError(str(exc)) from None
        if any(config.input_price_per_m is None for config in setups):
            raise CommandError("所选型号没有单价，没法控制花费。")

        try:
            shift = clock_shift(None if not options["demo"] or options["clock"] == "now" else time.fromisoformat(options["clock"]))
        except ValueError:
            raise CommandError("--clock 要写成 10:00 这样，或者写 now。") from None
        exams: list[ExamRun] = []
        # 往前拨的，数据也按拨过的钟放；往后拨的，数据按真的钟放：岗位从哪一刻起算，两头都要已经过了
        with transaction.atomic() if options["demo"] else nullcontext(), moved_clock(min(shift, timedelta())):
            if options["demo"]:
                from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo, seed_memories
                from apps.assistant.evaluation.demo_sales import DemoWeb, build_sales, write_library
                from apps.assistant.evaluation.demo_wages import build_wages

                people, source = build_demo(actions=options["actions"] or options["route"] or options["unseen"] in ("said", "asks", "cards"), directors=options["nav"] or options["actions"] or options["unseen"] in ("places", "daily", "cards")), "虚构数据"
                seed_memories(people)
                if options["actions"] or options["unseen"] == "cards":
                    people = build_wages(people)
                if options["more"] or options["access"] or options["unseen"] in ("leads", "tricks", "tricks_again", "daily", "asks"):
                    people = build_sales(people)
                guiding = options["nav"] or options["unseen"] == "places"  # 考带路时，看过就办的几样照默认关着；开着的样子在办事那套里考
                closed = [name for name in AssistantSettings.load().disabled_tools if name != LEARNED_WAYS]
                AssistantSettings.objects.update(enabled_actions=[name for name, action in ACTIONS.items() if not (action.choices and guiding)], role_notes_enabled=True, disabled_tools=[*closed, *(name for name in options["off"] if name == LEARNED_WAYS)])
            else:
                people, source, DEMO_SETTINGS = self._people(options["people"]), f"真实副本，同意依据：{options['consent']}", {}
            missing = {case.actor for case in cases} - set(people)
            if missing:
                raise CommandError(f"没有指定这些身份对应的员工：{'、'.join(sorted(missing))}")
            spent = Decimal(0)
            with tempfile.TemporaryDirectory() as media, override_settings(**DEMO_SETTINGS, **(write_library(media) if options["demo"] else {}), MEDIA_ROOT=media, FILE_VIRUS_SCAN_ENABLED=False), \
                    patch("apps.assistant.web_search.get_llm_client", DemoWeb) if options["demo"] else nullcontext(), moved_clock(max(shift, timedelta())):
                for config, client in zip(setups, clients):
                    exam = ExamRun(config.model, config.reasoning_effort, bank.name, source, PROMPT_VERSION, len(cases))
                    exams.append(exam)
                    self.stdout.write(f"\n{config.model} {config.reasoning_effort}　钟从 {timezone.localtime():%H:%M} 开始走")
                    spent = run_exam(cases, people, client=client, exam=exam, max_cost=max_cost, spent=spent, show=self._show, isolate=options["demo"], off=options["off"],
                                     cost=lambda i, o, c, config=config: estimate_cost(config, i, o, c))
                    write_report(options["out"], exams)  # 每考完一种就存，中途断了也有结果
            if options["demo"]:
                transaction.set_rollback(True)
        for exam in exams:
            summary = summarize(exam)
            self.stdout.write(f"{summary['model']} {summary['effort']}：答对 {summary['passed']}/{summary['total']}，一半 {summary['seconds_half']} 秒，"
                              f"九成 {summary['seconds_90']} 秒，花费 {summary['cost_usd']} 美元{'，' + summary['stopped'] if summary['stopped'] else ''}")
            if summary["by_group"]:
                self.stdout.write("分组：" + "，".join(f"{group} {row['passed']}/{row['total']}（{row['passed'] / row['total']:.0%}）" for group, row in summary["by_group"].items()))
            if summary["guides"]:
                self.stdout.write("操作引导：" + "，".join(f"{name} {row['passed']}/{row['total']}" for name, row in summary["guides"].items()))
        self.stdout.write(f"报告：{Path(options['out']) / 'report.md'}")

    def _show(self, text):
        self.stdout.write(text)
        self.stdout.flush()

    def _check(self, options):
        name = connection.settings_dict["NAME"]
        if settings.OUTREACH_ENVIRONMENT == "production":
            raise CommandError("正式环境不能考试。")
        if sum(map(bool, (options["access"], options["final"], options["actions"], options["nav"], options["more"], options["route"], options["unseen"]))) > 1:
            raise CommandError("--access、--final、--actions、--nav、--more、--route、--unseen 一次只能考一套。")
        if options["demo"]:
            if options["bank"] or options["people"] or options["consent"]:
                raise CommandError("--demo 用自带的题库和身份，不能同时给 --bank、--as、--consent。")
            if not DEMO_DATABASE.match(name):
                raise CommandError(f"虚构数据只能放进 hq_assistant_dev 或测试库，现在连的是 {name}。")
            return
        if not options["bank"]:
            raise CommandError("请给 --bank 题库文件，或者用 --demo。")
        if not options["consent"].strip():
            raise CommandError("用真实数据考试要写明客户同意的依据（--consent）。")
        if not name.endswith("_assistant_eval"):
            raise CommandError(f"真实数据只能在名字以 _assistant_eval 结尾的副本上考，现在连的是 {name}。")
        source = Path(settings.BASE_DIR).resolve()
        repository = next((folder for folder in (source, *source.parents) if (folder / ".git").exists()), source)
        for path in (options["out"], options["bank"]):
            if Path(path).resolve().is_relative_to(repository):
                raise CommandError("真实数据的题库和报告不能放在代码仓库里（仓库是公开的）。")

    def _people(self, pairs):
        people = {}
        for pair in pairs:
            label, _, code = pair.partition("=")
            employee = Employee.objects.filter(employee_code=code.strip()).first()
            if not label or employee is None:
                raise CommandError(f"--as {pair} 不对：要写成 身份=员工编号，且员工存在。")
            people[label.strip()] = employee.pk
        return people
