"""简报和定时的后台：到点写一份，存成一段对话，通知一次。三样一起存盘，中途没了就都没有，下次重来。"""
import logging
import threading
import time
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from . import schedules
from .actor import ActorDenied, actor_for, may_still_use
from .models import AssistantSettings, Conversation, Schedule, Turn, TurnStatus
from .services import SCHEDULED
from .task_notices import tell_about

logger = logging.getLogger(__name__)

AGAIN = timedelta(minutes=10)
ROUND_SECONDS = 120.0  # 一轮最多写多久，剩下的下一轮接着写；同一个线程还要看盯单
GIVE_UP = timedelta(hours=2)  # 到点以后一直做不成，今天就算了


def open_now() -> AssistantSettings | None:
    config = AssistantSettings.load()
    return config if config.enabled and "schedule" not in config.disabled_tools else None


def due(now=None):
    return Schedule.objects.filter(active=True, next_at__lte=now or timezone.now())


def run_due(stopping: threading.Event) -> int:
    config, done, began = open_now(), 0, time.monotonic()
    if config is None:
        return 0
    for row in due().select_related("employee__user").order_by("next_at"):
        if stopping.is_set() or time.monotonic() - began > ROUND_SECONDS:
            break
        started = time.monotonic()
        run_once(row, tuple(config.disabled_tools))
        done += 1
        stopping.wait(time.monotonic() - started)  # 早上大家一起登录，写多久歇多久
    return done


def _todays(row: Schedule, now: datetime) -> bool:
    """今天该报、而且到点了。停了几天再起来，前几天的不补。"""
    today = timezone.localtime(now)
    return today.time() >= row.at and (not row.weekdays or today.isoweekday() in row.weekdays)


def run_once(row: Schedule, disabled: tuple[str, ...]) -> None:
    now, label = timezone.now(), schedules.LABELS[row.what]
    later = schedules.next_time(row.at, row.weekdays, now)
    if row.failing_since is None and not _todays(row, now):
        _save(row, next_at=later)
        return
    try:
        actor = actor_for(row.employee_id)
        actor.disabled = disabled
        may_still_use(actor)
        if why := schedules.barred(actor, row.what):
            _save(row, active=False, stopped_why=why[:200], tell=(f"{label}停了", f"{why}，以后不再报了。要的话请管理员开通后再说一次。"))
            return
        report = schedules.write(actor, row.what, row.seen)
    except ActorDenied as exc:  # 账号停用了，没有人可以告诉
        _save(row, active=False, stopped_why=str(exc)[:200])
    except Exception as exc:  # noqa: BLE001 - 一份做不成，不耽误别人的
        logger.warning("schedule=%s error=%s", row.pk, type(exc).__name__)
        since = row.failing_since or now
        if now - since >= GIVE_UP or timezone.localdate(since) != timezone.localdate(now):
            _save(row, next_at=later, failing_since=None, tell=(label, "这一次没有做成，试了几次都查不出来。下次到点会再做，急用请直接问。"))
        else:
            _save(row, next_at=now + AGAIN, failing_since=since)
    else:
        _save(row, next_at=later, failing_since=None, seen=report.seen, last_run_at=now, tell=(label, report.headline), report=report)


def _save(row: Schedule, *, tell: tuple[str, str] | None = None, report: schedules.Report | None = None, **values) -> None:
    now = timezone.now()
    with transaction.atomic():
        if not Schedule.objects.filter(pk=row.pk, active=True, next_at=row.next_at).update(**values, updated_at=now) or tell is None:
            return  # 他刚改了时间、取消了，以他的为准
        conversation_id = None
        if report is not None:
            label = schedules.LABELS[row.what]
            conversation_id = Conversation.objects.create(employee_id=row.employee_id, title=f"{label} {timezone.localtime(now):%m-%d}", last_turn_at=now).pk
            Turn.objects.create(conversation_id=conversation_id, number=1, question=label, status=TurnStatus.DONE, answer=report.text, links=report.links,
                                started_at=now, finished_at=now, stop_reason=SCHEDULED)
        tell_about(row, *tell, key=f"{now:%Y%m%d%H%M}", conversation_id=conversation_id)
