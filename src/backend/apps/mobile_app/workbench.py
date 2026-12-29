"""工作台入口登记表：手机上做好一个功能，就在这里登记一条，按权限给人看。"""
import logging
from collections.abc import Callable
from dataclasses import dataclass

from rest_framework.request import Request

from apps.access_control.module_policy import has_permission


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Entry:
    key: str  # 'outsourcing.printing'
    group: str  # 'outsourcing'
    title: str  # '丝印'
    permission: str
    todo_sources: tuple[str, ...] = ()  # 入口上的数字取哪几个待办来源
    visible: Callable[[Request], bool] | None = None  # 有权限以外再问一句


# 分组和先后照电脑端菜单
GROUPS = (("production", "生产"), ("workshop", "车间"), ("outsourcing", "外发"),
          ("purchasing", "采购"), ("warehouse", "仓库"), ("finance", "财务"))
ENTRIES: list[Entry] = []


def register(entry: Entry) -> None:
    ENTRIES.append(entry)


def _visible(entry, request) -> bool:
    if entry.visible is None:
        return True
    try:
        return entry.visible(request)
    except Exception:
        logger.exception("手机入口 %s 判断不了给不给看，先不显示", entry.key)
        return False


def allowed_entries(request) -> list[Entry]:
    return [entry for entry in ENTRIES if has_permission(request, entry.permission) and _visible(entry, request)]


def entries_for(request) -> list[dict]:
    allowed = allowed_entries(request)
    groups = [
        {"key": key, "title": title,
         "entries": [{"key": entry.key, "title": entry.title} for entry in allowed if entry.group == key]}
        for key, title in GROUPS
    ]
    return [group for group in groups if group["entries"]]
