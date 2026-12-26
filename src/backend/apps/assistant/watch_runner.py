"""盯单的后台：到时间就按他当时的权限看一遍。通知和“盯完了”一起存，中途没了就都没有，下次重来，不漏也不重复。"""
import logging
import threading
import time
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .actor import ActorDenied, actor_for, may_still_use
from .models import AssistantSettings, Watch
from .models import WatchStatus as S
from .task_notices import tell_about
from .watches import EVERY, Gone, look

logger = logging.getLogger(__name__)

AT_ONCE = 200  # 一轮最多看几件，剩下的下一轮接着看
ROUND_SECONDS = 120.0  # 一轮最多看多久：同一个线程还要按时出简报
GIVE_UP = timedelta(hours=24)  # 一直查不了多久就算了
REMIND = timedelta(days=1)  # 到期前多久提醒


def open_now() -> AssistantSettings | None:
    """总开关或这个功能关着时先不看，也不结束；再打开接着盯。"""
    config = AssistantSettings.load()
    return config if config.enabled and "watch" not in config.disabled_tools else None


def due(now=None):
    return Watch.objects.filter(status=S.ACTIVE, next_at__lte=now or timezone.now())


def run_due(stopping: threading.Event) -> int:
    config, looked, began = open_now(), 0, time.monotonic()
    if config is None:
        return 0
    for watch in due().select_related("employee__user", "turn").order_by("next_at")[:AT_ONCE]:
        if stopping.is_set() or time.monotonic() - began > ROUND_SECONDS:
            break
        started = time.monotonic()
        look_once(watch, tuple(config.disabled_tools))
        looked += 1
        stopping.wait(time.monotonic() - started)  # 看多久歇多久，不长期占着处理器
    return looked


def look_once(watch: Watch, disabled: tuple[str, ...]) -> None:
    now = timezone.now()
    try:
        actor = actor_for(watch.employee_id)
        actor.disabled = disabled
        may_still_use(actor)
        text = look(actor, watch)
    except ActorDenied as exc:  # 账号停用了，或收回了使用权限，没有人可以告诉
        _save(watch, now, tell="", status=S.ENDED, result=str(exc)[:300])
    except Gone as exc:
        _save(watch, now, tell="你盯的事盯不了了", status=S.ENDED, result=str(exc)[:300])
    except Exception as exc:  # noqa: BLE001 - 一件查不了，不耽误别人的
        logger.warning("watch=%s error=%s", watch.pk, type(exc).__name__)
        since = watch.failing_since or now
        if now - since >= GIVE_UP:
            _save(watch, now, tell="你盯的事盯不了了", status=S.ENDED, result="一直查不了，已经试了一天，不再盯了。要的话请再说一次")
        else:
            _save(watch, now, tell="", failing_since=since)
    else:
        if text:
            _save(watch, now, tell="你盯的事有结果了", status=S.DONE, result=text[:300])
        elif watch.expires_at <= now:
            _save(watch, now, tell="你盯的事到期了", status=S.EXPIRED, result="盯了这么久还没等到，已经到期，不再盯了")
        elif watch.reminded_at is None and watch.expires_at - now <= REMIND:
            _save(watch, now, tell="你盯的事快到期了", reminded_at=now, failing_since=None)
        else:
            _save(watch, now, tell="", failing_since=None)


def _save(watch: Watch, now, *, tell: str, **values) -> None:
    """``tell`` 是通知的标题，空的就不通知。看的时候他点了取消、再盯 30 天的，以他的为准。"""
    ended = "status" in values
    with transaction.atomic():
        changed = Watch.objects.filter(pk=watch.pk, status=S.ACTIVE, next_at=watch.next_at, expires_at=watch.expires_at).update(
            **values, updated_at=now, **({"finished_at": now} if ended else {"next_at": now + EVERY}))
        if changed and tell:
            body = values.get("result") or f"还没等到：{watch.what}。{timezone.localdate(watch.expires_at)} 到期就不盯了，要接着盯，点开点“再盯 30 天”。"
            tell_about(watch, tell, body, key="end" if ended else f"soon:{watch.expires_at:%Y%m%d%H%M}")
