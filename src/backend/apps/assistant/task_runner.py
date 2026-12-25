"""后台长任务怎么做：每一步单独问模型，结论存下来；全做完再汇总一次。

中断了从第一个没做完的步骤接着做，做完的不重做，所以不缺也不重。怎么排队、怎么领见 ``tasks.py``。
"""
import logging
import threading
import time
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.registry import get_chat_client
from apps.ai_gateway.services import estimate_cost

from .grounding import normalize
from .models import AssistantSettings, BackgroundTask, Conversation
from .models import TaskStatus as S
from .records import mentions
from .redactor import Redactor
from .runner import AgentRunner, Observer, RunLimits
from .services import CLOSED, limit_problem, model_config, record_usage
from .task_notices import tell_him
from .tasks import LEASE

logger = logging.getLogger(__name__)

KEEP_EVERY = 2.0  # 隔多久续一次租约、看一眼有没有人点停止
MOST_TIME, MOST_CALLS, MOST_COST = timedelta(minutes=30), 200, Decimal(1)
STEP = RunLimits(rounds=12, tool_calls=40, seconds=240)
SUMMARY = RunLimits(rounds=0, tool_calls=0, seconds=120)  # 不给再查，直接写
NOTE_CHARS = 3000
# 他不在跟前：不能替他开页面、填表、出卡、记东西，也不能再转一层
NOT_HERE = ("open_page", "prepare_form", "remember", "start_task", "my_todos", "change_task", "create_schedule", "create_tube_order", "assign_work", "change_work")


class Lost(Exception):
    """这个任务已经不归这个后台程序了。"""


class _Keeper(Observer):
    """做的过程中续租约，看有没有人点停止、后台程序要不要退出。"""

    def __init__(self, task: BackgroundTask, owner: UUID, stopping: threading.Event):
        self.rows = BackgroundTask.objects.filter(pk=task.pk, lease_owner=owner, status=S.RUNNING)
        self.stopping, self.seen_at, self.stopped, self.lost = stopping, 0.0, False, False

    def look(self) -> None:
        if time.monotonic() - self.seen_at < KEEP_EVERY:
            return
        self.seen_at = time.monotonic()
        self.lost = not self.rows.update(lease_expires_at=timezone.now() + LEASE, updated_at=timezone.now())
        self.stopped = self.rows.filter(stop_requested=True).exists()

    def should_stop(self) -> bool:
        self.look()
        return self.stopping.is_set() or self.stopped or self.lost


def _save(task: BackgroundTask, owner: UUID, **values) -> None:
    if not BackgroundTask.objects.filter(pk=task.pk, lease_owner=owner, status=S.RUNNING).update(updated_at=timezone.now(), **values):
        raise Lost
    for name, value in values.items():
        setattr(task, name, value)


def _why_not_go_on(task: BackgroundTask) -> str:
    """到了哪个上限就不再往下查，用已经查到的汇总。"""
    config = AssistantSettings.load()
    if not config.enabled:
        return CLOSED
    if "start_task" in config.disabled_tools:
        return "管理员关掉了后台任务。"
    if timezone.now() - task.started_at >= MOST_TIME:
        return "到了 30 分钟的上限。"
    if task.calls >= MOST_CALLS:
        return f"查了 {MOST_CALLS} 次，到了上限。"
    if task.cost_usd >= MOST_COST:
        return "到了一个后台任务的花费上限。"
    return limit_problem(config, task.employee)


def _so_far(steps: list[dict]) -> str:
    return "\n".join(f"{number}. {step['title']}：{step['note']}" for number, step in enumerate(steps, 1) if step["state"] in ("DONE", "PART")) or "（还没有）"


def _step_question(task: BackgroundTask, index: int) -> str:
    return (f"这是后台任务，他不在跟前，不要反问，拿不准的写明。整件事：{task.goal}\n一共 {len(task.steps)} 步，现在只做第 {index + 1} 步：{task.steps[index]['title']}\n"
            f"前面查到的：\n{_so_far(task.steps[:index])}\n"
            "把这一步查到的写清楚：生产任务单号、数量、日期写全，后面汇总要用。查不到的直说，不要补。")


def _summary_question(task: BackgroundTask, why: str) -> str:
    left = [step["title"] for step in task.steps if step["state"] != "DONE"]
    missing = f"\n{why}这几步没有做完，要告诉他：{'；'.join(left)}。" if left else ""
    return (f"后台任务的几步都做过了，现在写最后的回答。他要的是：{task.goal}\n各步查到的：\n{_so_far(task.steps)}{missing}\n"
            "只用上面写着的内容，先说结论，再按急的在前列出来。单号、数量、日期照抄。可以给建议，但不要说已经办了。")


def run(task: BackgroundTask, owner: UUID, stopping: threading.Event, *, client=None) -> None:
    """从第一个没做完的步骤接着做。任何意外都要给出说法。"""
    conversation = task.turn.conversation
    try:
        config = AssistantSettings.load()
        llm = model_config(config)
        redactor = Redactor.from_database(conversation.customer_codes)
        keeper = _Keeper(task, owner, stopping)
        steps, why = [dict(step) for step in task.steps], ""

        def ask(question: str, limits: RunLimits):
            runner = AgentRunner(client or get_chat_client(config=llm), task.employee_id, redactor=redactor, limits=limits, task="assistant.task", observer=keeper,
                                 disabled_tools=config.disabled_tools, not_here=NOT_HERE, turn_id=task.turn_id, conversation_id=conversation.pk,
                                 role_notes=config.role_notes_enabled, cost=lambda i, o, c: estimate_cost(llm, i, o, c))
            result = runner.ask(question)
            Conversation.objects.filter(pk=conversation.pk).update(customer_codes=redactor.codes)
            record_usage(task.employee_id, result.cost_usd, questions=0)  # 花了就记账，哪怕这一步没做完
            BackgroundTask.objects.filter(pk=task.pk).update(calls=F("calls") + len(result.steps), cost_usd=F("cost_usd") + (result.cost_usd or 0))
            task.refresh_from_db(fields=["calls", "cost_usd"])
            return result

        for index, step in enumerate(steps):
            if step["state"] == "DONE":
                continue
            why = _why_not_go_on(task)
            if why:
                break
            result = ask(_step_question(task, index), STEP)
            if _interrupted(task, owner, keeper, result):
                return
            links = {**task.links, **{number: path for found in result.steps for number, path in found.links.items()}}
            steps[index] = {**step, "state": "DONE" if result.stop_reason == "answered" else "PART", "note": result.text[:NOTE_CHARS]}
            _save(task, owner, steps=steps, links=links)
        if not any(step["note"] for step in steps):
            return _finish(task, owner, S.FAILED, error=why or "没有查到内容。")
        result = ask(_summary_question(task, why), SUMMARY)
        if _interrupted(task, owner, keeper, result):
            return
        text = normalize(result.text)
        _finish(task, owner, S.DONE, answer=result.text, error=why, links={number: path for number, path in task.links.items() if mentions(text, number)})
    except Lost:
        logger.info("后台任务已经不归这个程序 task=%s", task.pk)
    except LLMError as exc:
        _finish(task, owner, S.FAILED, error="AI 暂时用不了，请联系管理员。ERP 其他功能不受影响。" if exc.code else "")
    except Exception:  # noqa: BLE001 - 一个任务出错不能影响别人，也不能没有说法
        logger.exception("后台任务出错 task=%s", task.pk)
        _finish(task, owner, S.FAILED, error="做的时候出错了，请再试一次；还不行就告诉管理员。")


def _interrupted(task, owner, keeper: _Keeper, result) -> bool:
    """这一步没有正常做完：他点了停止、后台程序要退出、本人不能再用，或 AI 用不了。"""
    if result.stop_reason == "stopped":
        if keeper.lost:
            raise Lost
        if keeper.stopped:
            _finish(task, owner, S.STOPPED, answer=_partly(task), error="你点了停止。")
        else:  # 后台程序要重启：放回去，下一个程序从这一步接着做
            BackgroundTask.objects.filter(pk=task.pk, lease_owner=owner, status=S.RUNNING).update(
                status=S.QUEUED, lease_owner=None, lease_expires_at=None, attempts=F("attempts") - 1, updated_at=timezone.now())
        return True
    if result.stop_reason in ("denied", "model_error"):
        _finish(task, owner, S.FAILED, answer=_partly(task), error=result.error if result.stop_reason == "denied" else "AI 没有答完，请再试一次。")
        return True
    return False


def _partly(task: BackgroundTask) -> str:
    """没做完也把已经查到的给他。"""
    done = [f"**{step['title']}**\n\n{step['note']}" for step in task.steps if step["note"]]
    return "没有全部做完，已经查到的：\n\n" + "\n\n".join(done) if done else ""


def _finish(task: BackgroundTask, owner: UUID, status: str, **values) -> None:
    with transaction.atomic():
        if BackgroundTask.objects.filter(pk=task.pk, lease_owner=owner, status=S.RUNNING).update(
                status=status, finished_at=timezone.now(), updated_at=timezone.now(), lease_expires_at=None, **values):
            Conversation.objects.filter(turns=task.turn_id).update(last_turn_at=timezone.now())
            if status != S.STOPPED:  # 自己点的停止不用再通知
                tell_him(BackgroundTask.objects.select_related("employee", "turn").get(pk=task.pk))
