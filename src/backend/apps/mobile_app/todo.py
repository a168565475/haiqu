"""待办来源登记表：一类要办的事登记一条，待办页的看板、分段和工作台入口上的数字都从这里来。

待办页按权限加岗位给；入口上的数字只看权限。某个来源算不出来时只少它自己，不影响其他来源。
"""
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass

from django.core.cache import caches
from rest_framework.exceptions import APIException
from rest_framework.request import Request

from apps.access_control.module_policy import has_permission

from . import access, workbench


logger = logging.getLogger(__name__)

BOARD_ROWS = 5
SECTION_ROWS = 5
CACHE = "mobile_app"
CACHE_SECONDS = 60


@dataclass(frozen=True)
class Row:
    title: str
    number: str = ""
    sub: str = ""
    side: str = ""
    tone: str = ""  # 'danger' | 'action' | ''
    target: dict | None = None  # {"kind": "...", ...}
    soft: str = ""  # title 后面浅色的字：“月亮椅” “墨绿”
    tail: str = ""  # 再后面的话：“丝印还差 320”


@dataclass(frozen=True)
class TodoSource:
    key: str
    title: str  # 看板和分段上的名字
    permission: str  # 空 = 不查权限，只看岗位和 count
    count: Callable[[Request], int | None]
    roles: frozenset[str] = frozenset()  # 空 = 不限岗位；超级管理员不受岗位限制
    rows: Callable[[Request, int], list[Row]] | None = None
    target: dict | None = None  # 点看板这一行去哪
    state: Callable[[Request], str] | None = None  # 'ok' | 'not_scanned'
    board: bool = True  # False：不上待办页，只给入口的数字用
    board_rank: int | None = None  # 看板上的先后，不填的按登记先后排在后面；分段永远按登记先后


SOURCES: list[TodoSource] = []


def register(source: TodoSource) -> None:
    SOURCES.append(source)


def _attempt(source, compute):
    """没权限、功能没开等，等于没有这一类；真出错记日志。两种都返回 None。"""
    try:
        return compute()
    except APIException:
        return None
    except Exception:
        logger.exception("手机待办 %s 计算失败", source.key)
        return None


def _section(request, source, count):
    state = source.state(request) if source.state else "ok"
    if not count and state != "not_scanned":
        return None
    rows = source.rows(request, SECTION_ROWS)[:SECTION_ROWS] if count else []
    return {"key": source.key, "title": source.title, "count": count, "state": state,
            "rows": [asdict(row) for row in rows], "more": count > len(rows)}


def _todo(request) -> dict:
    roles = access.role_codes(request)
    entries = workbench.allowed_entries(request)
    on_page = [source for source in SOURCES if source.board
               and (not source.roles or request.user.is_superuser or source.roles & roles)]
    # 只数用得上的：待办页上给他看的，和他看得到的入口要的
    wanted = {source.key for source in on_page} | {key for entry in entries for key in entry.todo_sources}
    counts = {}
    for source in SOURCES:
        if source.key in wanted and (not source.permission or has_permission(request, source.permission)):
            count = _attempt(source, lambda: source.count(request))
            if count is not None:
                counts[source.key] = count

    shown = [source for source in on_page if source.key in counts]
    board = sorted(shown, key=lambda source: (source.board_rank is None, source.board_rank or 0))
    sections = [_attempt(source, lambda: _section(request, source, counts[source.key]))
                for source in shown if source.rows]
    badges = {entry.key: sum(counts.get(key, 0) for key in entry.todo_sources) for entry in entries}
    return {
        "board": [{"title": source.title, "value": counts[source.key], "target": source.target}
                  for source in board[:BOARD_ROWS]],
        "sections": [section for section in sections if section],
        "badges": {key: count for key, count in badges.items() if count},
    }


def _key(user_id) -> str:
    return f"todo:{user_id}"


def todo_for(request) -> dict:
    return caches[CACHE].get_or_set(_key(request.user.pk), lambda: _todo(request), CACHE_SECONDS)


def forget(user_id) -> None:
    """他刚办完一件，下次取重新数，不等缓存过期。"""
    caches[CACHE].delete(_key(user_id))
