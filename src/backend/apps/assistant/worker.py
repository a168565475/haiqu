"""后台程序：领问题、跑循环、边答边存。数据库通知叫醒，不靠高频查库。

一个主线程领活，最多 ``THREADS`` 个线程同时回答。中途退出的问题租约到期后标“中断”，不自动重跑。
"""
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import psycopg
from django.db import DatabaseError, close_old_connections, connection, transaction
from django.utils import timezone

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.registry import get_chat_client
from apps.ai_gateway.services import estimate_cost

from . import features, followups, library_tools, own_numbers, records, schedule_runner, task_runner, tasks, watch_runner, ways
from .actor import actor_for
from .history import build_history
from .models import AssistantSettings, Conversation, FileKind, Step, Turn, TurnStatus
from .prompts import PROMPT_VERSION
from .proposals import made_card
from .redactor import Redactor
from .runner import AgentRunner, Observer, RunResult
from .runner import Step as RunStep
from .services import CHANNEL, CLOSED, INTERRUPTED, WORKER_LOCK, clean_up, limit_problem, model_config, record_usage

logger = logging.getLogger(__name__)

THREADS = 6
LEASE = timedelta(seconds=180)  # 每做一步就续一次，要比最慢的一步（上网查 75 秒）长；一问可以更久，最长约 200 秒
SAVE_EVERY = 0.5
IDLE_CHECK = 5.0  # 没收到通知时隔多久自己看一眼，防止漏掉通知
CLEAN_EVERY = 6 * 3600.0
LOOKERS = (watch_runner, schedule_runner)
UNUSABLE = {"NOT_CONFIGURED", "NOT_OPENAI", "AUTH_FAILED", "QUOTA_EXCEEDED", "KEY_DECRYPT_FAILED", "MODEL_NOT_FOUND", "REASONING_UNSUPPORTED"}
_PARTIAL_CODE = re.compile(r"客户\s*#?\s*\d*$")


def visible_text(redactor: Redactor, partial: str, *, numbers: bool = False) -> str:
    """答到一半的文字：代号换回真名；停在代号中间时先不显示那一截（“客户#1”后面可能还有数字）。``numbers`` 是他点名要工作编号。"""
    text = redactor.unmask(_PARTIAL_CODE.sub("", partial))
    return text if numbers else own_numbers.hide_while_answering(text)


class TurnRecorder(Observer):
    """边答边存。每次存盘顺便续租约、看有没有人点停止。"""

    def __init__(self, turn: Turn, owner: UUID, redactor: Redactor, stopping: threading.Event):
        self.turn, self.owner, self.redactor, self.stopping = turn, owner, redactor, stopping
        self.partial, self.position, self.saved_at, self.cancelled = "", 0, 0.0, False

    def round_started(self, number):
        self.partial = ""
        self._save(force=True)

    def text(self, piece):
        self.partial += piece
        self._save()

    def step_started(self, tool):
        self._save(force=True)

    def step_finished(self, step: RunStep):
        self.position += 1
        total = step.result.get("total")
        Step.objects.create(
            turn=self.turn, position=self.position, round=step.round, call_id=step.call_id[:100], tool=step.tool[:50],
            arguments=step.arguments[:4000], result=step.result, row_count=total if isinstance(total, int) else None,
            succeeded="error" not in step.result, milliseconds=step.milliseconds)
        if step.action:
            self.turn.actions = [*self.turn.actions, step.action]
        self._save(force=True)

    def should_stop(self):
        return self.cancelled or self.stopping.is_set()

    def _save(self, force=False):
        now = time.monotonic()
        if not force and now - self.saved_at < SAVE_EVERY:
            return
        self.saved_at = now
        rows = Turn.objects.filter(pk=self.turn.pk, lease_owner=self.owner, status=TurnStatus.RUNNING)
        updated = rows.update(answer=visible_text(self.redactor, self.partial, numbers=own_numbers.wanted(self.turn.question)), actions=self.turn.actions,
                              lease_expires_at=timezone.now() + LEASE, updated_at=timezone.now())
        self.cancelled = not updated or rows.filter(stop_requested=True).exists()


def answer_links(text: str, links: dict[str, str]) -> dict[str, str]:
    """回答里出现、并且在这次对话的查询结果里见过的单号。"""
    return {number: path for number, path in links.items() if records.mentions(text, number)}


def _with_records(actions: list[dict], text: str, steps) -> list[dict]:
    """在模型开的页面后面，补上回答里说到的采购单、外发单、工作的按钮。有确认卡的不补：卡上本来就能点开。"""
    if any(made_card(step.result) for step in steps):
        return actions
    opened, titles = {action["path"] for action in actions}, {action["title"] for action in actions}
    rows = [row for step in steps for row in step.records if f"{row.kind} {row.task}" not in titles]  # 整张采购单已经打开了，不再给其中一次下单的按钮
    title, pages = library_tools.sources(text, steps)
    return [*actions, *(entry for entry in records.buttons(text, rows) if entry["path"] not in opened),
            *([{"title": title, "path": "", "now": False, "sources": pages}] if pages else [])]


@transaction.atomic
def claim(owner: UUID) -> Turn | None:
    turn = Turn.objects.select_for_update(skip_locked=True, of=("self",)).filter(status=TurnStatus.QUEUED).select_related(
        "conversation__employee").order_by("created_at").first()
    if turn is None:
        return None
    turn.status, turn.lease_owner, turn.started_at = TurnStatus.RUNNING, owner, timezone.now()
    turn.lease_expires_at = turn.started_at + LEASE
    turn.save(update_fields=["status", "lease_owner", "lease_expires_at", "started_at", "updated_at"])
    return turn


def expire_leases(*, left_by_others_than: UUID | None = None) -> int:
    """租约到期的标为中断。刚拿到唯一锁时，别的后台程序留下的都已经没人管，不用等到期。"""
    now = timezone.now()
    rows = Turn.objects.filter(status=TurnStatus.RUNNING)
    rows = rows.exclude(lease_owner=left_by_others_than) if left_by_others_than else rows.filter(lease_expires_at__lt=now)
    return rows.update(
        status=TurnStatus.INTERRUPTED, error=INTERRUPTED, finished_at=now, updated_at=now)


def _finish(turn: Turn, owner: UUID, **values) -> bool:
    now = timezone.now()
    return bool(Turn.objects.filter(pk=turn.pk, lease_owner=owner, status=TurnStatus.RUNNING).update(
        finished_at=now, updated_at=now, lease_expires_at=None, **values))


def _save_result(turn: Turn, owner: UUID, recorder: TurnRecorder, result: RunResult, stopping: bool, buttons: list[dict] | None = None) -> None:
    if result.stop_reason == "stopped":
        status = TurnStatus.INTERRUPTED if stopping and not recorder.cancelled else TurnStatus.STOPPED
        error = INTERRUPTED if status == TurnStatus.INTERRUPTED else ""
    elif result.stop_reason == "model_error":
        status = TurnStatus.FAILED
        error = "AI 暂时用不了，请联系管理员。ERP 其他功能不受影响。" if result.error in UNUSABLE else "AI 没有答完，请再问一次。"
    elif result.stop_reason == "denied":
        status, error = TurnStatus.FAILED, result.error
    elif not result.text:
        status, error = TurnStatus.FAILED, "AI 没有给出回答，请换个说法再问一次。"
    else:
        status, error = TurnStatus.DONE, ""
    known: dict[str, str] = {}
    for earlier in turn.conversation.turns.filter(number__lt=turn.number).values_list("links", flat=True):
        known.update(earlier)
    warnings: list[str] = []
    for step in result.steps:
        known.update(step.links)
        warnings += [step.result["truncated"]] if step.result.get("truncated") else []
        warnings += step.result.get("warnings", [])
    text = result.text or visible_text(recorder.redactor, recorder.partial, numbers=own_numbers.wanted(turn.question))
    with transaction.atomic():
        Conversation.objects.filter(pk=turn.conversation_id).update(customer_codes=recorder.redactor.codes)
        # 花了钱就记账，哪怕租约已经过期、答案不再写回。管理员的测试只算在全公司里。
        if turn.conversation.tested_by_id is None:
            record_usage(turn.conversation.employee_id, result.cost_usd)
        _finish(turn, owner, status=status, error=error, answer=text, links=answer_links(text, known), actions=_with_records(turn.actions, text, result.steps), followups=buttons,
                warnings=list(dict.fromkeys(warnings))[:20], unverified=result.unverified, stop_reason=result.stop_reason,
                input_tokens=result.input_tokens, cached_tokens=result.cached_tokens, output_tokens=result.output_tokens,
                cost_usd=result.cost_usd or 0, first_text_ms=result.first_text_ms, latency_ms=result.latency_ms)


def _next_steps(turn: Turn, result: RunResult) -> list[dict] | None:
    """挑不出来不影响回答。"""
    conversation = turn.conversation
    try:
        return followups.pick(result.steps, result.tools, text=result.text, stop_reason=result.stop_reason,
                              can_buy=lambda: followups.can_buy(actor_for(conversation.employee_id, conversation.tested_by_id)),
                              first=lambda: ways.buttons_first(conversation.employee, tested=conversation.tested_by_id is not None),
                              watched=lambda: followups.watched(conversation.employee_id))
    except Exception:  # noqa: BLE001
        logger.exception("下一步按钮没有挑出来 turn=%s", turn.pk)
        return None


def answer(turn: Turn, owner: UUID, stopping: threading.Event, *, client=None) -> None:
    """回答一问。任何意外都要给出说法，不能让页面一直转圈。"""
    try:
        config = AssistantSettings.load()
        conversation = turn.conversation
        problem = CLOSED if not config.enabled else limit_problem(config, conversation.employee)
        if problem:
            _finish(turn, owner, status=TurnStatus.FAILED, error=problem, stop_reason="limit")
            return
        llm = model_config(config)
        Turn.objects.filter(pk=turn.pk).update(model_name=llm.model, reasoning_effort=llm.reasoning_effort, prompt_version=PROMPT_VERSION)
        redactor = Redactor.from_database(conversation.customer_codes)
        recorder = TurnRecorder(turn, owner, redactor, stopping)
        history = build_history(conversation, turn, redactor)
        uploads = list(conversation.files.filter(kind=FileKind.UPLOAD, turn__number__lte=turn.number).order_by("number"))
        try:
            runner = AgentRunner(
                client or get_chat_client(config=llm), conversation.employee_id, redactor=redactor, tester_id=conversation.tested_by_id,
                disabled_tools=config.disabled_tools, observer=recorder, turn_id=turn.pk, conversation_id=conversation.pk,
                attachments=uploads, role_notes=config.role_notes_enabled, next_steps=features.is_on(features.NEXT_STEPS, config.disabled_tools),
                pick_cards=features.is_on(features.PICK_CARDS, config.disabled_tools),
                cost=lambda i, o, c: estimate_cost(llm, i, o, c))
            result = runner.ask(turn.question, history, page_path=turn.page_path, about=turn.about, attached=[file for file in uploads if file.turn_id == turn.pk])
        except LLMError as exc:  # 没有可用的 Key 等，还没开始问
            result = RunResult(stop_reason="model_error", error=exc.code)
        buttons = _next_steps(turn, result) if features.is_on(features.NEXT_STEPS, config.disabled_tools) else None
        _save_result(turn, owner, recorder, result, stopping.is_set(), buttons)
        ways.set_up(turn)
    except Exception:  # noqa: BLE001 - 一问出错不能影响别人，也不能没有说法
        logger.exception("企业智能体回答出错 turn=%s", turn.pk)
        _finish(turn, owner, status=TurnStatus.FAILED, error="回答时出错了，请再问一次；还不行就告诉管理员。", stop_reason="error")


def _suggest_ways() -> None:
    try:
        ways.suggest()
    except Exception:  # noqa: BLE001 - 提议做不成不影响回答问题
        logger.exception("做法提议没有做完")


class Worker:
    """聊天和后台任务各用各的线程，后台任务再多也不挤占聊天。"""

    def __init__(self, *, threads: int = THREADS, client=None):
        self.threads, self.client = threads, client
        self.owner = uuid4()
        self.stopping = threading.Event()
        self._busy = self._tasks = 0
        self._looking, self._rest_until = False, 0.0
        self._lock = threading.Lock()

    def _run(self, turn: Turn) -> None:
        try:
            close_old_connections()
            answer(turn, self.owner, self.stopping, client=self.client)
        finally:
            connection.close()
            with self._lock:
                self._busy -= 1

    def dispatch(self, pool: ThreadPoolExecutor) -> int:
        """有空位就领，返回这次领了几个。"""
        started = 0
        while not self.stopping.is_set():
            with self._lock:
                if self._busy >= self.threads:
                    break
            turn = claim(self.owner)
            if turn is None:
                break
            with self._lock:
                self._busy += 1
            pool.submit(self._run, turn)
            started += 1
        return started

    def _work(self, task) -> None:
        try:
            close_old_connections()
            task_runner.run(task, self.owner, self.stopping, client=self.client)
        finally:
            connection.close()
            with self._lock:
                self._tasks -= 1

    def dispatch_tasks(self, pool: ThreadPoolExecutor) -> int:
        started = 0
        while not self.stopping.is_set():
            with self._lock:
                if self._tasks >= tasks.THREADS:
                    break
            task = tasks.claim(self.owner)
            if task is None:
                break
            with self._lock:
                self._tasks += 1
            pool.submit(self._work, task)
            started += 1
        return started

    def _look(self) -> None:
        began = time.monotonic()
        try:
            close_old_connections()
            for runner in LOOKERS:
                try:
                    runner.run_due(self.stopping)
                except Exception:  # 出错不能影响回答问题，也不耽误另一样
                    logger.exception("%s 这一轮没有做完", runner.__name__)
        finally:
            connection.close()
            self._rest_until = time.monotonic() + (time.monotonic() - began) / 2  # 看得久，下一轮就晚一点开始
            self._looking = False

    def look_at_watches(self, pool: ThreadPoolExecutor) -> bool:
        """盯单和定时单独一个线程，不占回答和后台任务的。上一轮没看完就等它。"""
        if self._looking or time.monotonic() < self._rest_until or not any(runner.due().exists() and runner.open_now() for runner in LOOKERS):
            return False
        self._looking = True
        pool.submit(self._look)
        return True

    def run(self) -> None:
        listener, cleaned_at = None, 0.0
        with ThreadPoolExecutor(max_workers=self.threads, thread_name_prefix="assistant") as pool, ThreadPoolExecutor(
                max_workers=tasks.THREADS, thread_name_prefix="assistant-task") as slow, ThreadPoolExecutor(max_workers=1, thread_name_prefix="assistant-watch") as eyes:
            while not self.stopping.is_set():
                try:
                    close_old_connections()
                    if listener is None:
                        listener = _listen()
                        if listener is None:  # 另一个后台程序还在跑
                            self.stopping.wait(2)
                            continue
                        expire_leases(left_by_others_than=self.owner)
                        tasks.take_back(left_by_others_than=self.owner)
                    expire_leases()
                    tasks.take_back()
                    self.dispatch(pool)
                    self.dispatch_tasks(slow)
                    self.look_at_watches(eyes)
                    if time.monotonic() - cleaned_at > CLEAN_EVERY or not cleaned_at:
                        clean_up()
                        _suggest_ways()
                        cleaned_at = time.monotonic()
                    # 位子满了就勤看一眼，好让排队的尽快接上；平时等通知。
                    wait = 0.5 if self._busy >= self.threads else IDLE_CHECK
                    for _ in listener.notifies(timeout=wait, stop_after=1):
                        pass
                except (DatabaseError, psycopg.Error) as exc:
                    logger.warning("企业智能体后台连不上数据库：%s", type(exc).__name__)
                    connection.close()
                    if listener is not None:
                        listener.close()
                    listener = None
                    self.stopping.wait(2)
        if listener is not None:
            listener.close()


def _listen() -> psycopg.Connection | None:
    """单独一条连接用来等通知，并拿住“只有一个后台程序在跑”的锁；连接断了锁自动放开。"""
    params = connection.get_connection_params()
    params.pop("cursor_factory", None)
    params.pop("context", None)
    listener = psycopg.connect(**params, autocommit=True)
    if not listener.execute("SELECT pg_try_advisory_lock(%s, %s)", WORKER_LOCK).fetchone()[0]:
        listener.close()
        return None
    listener.execute(f"LISTEN {CHANNEL}")
    return listener
