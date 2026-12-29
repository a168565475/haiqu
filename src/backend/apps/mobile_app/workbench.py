"""工作台入口登记表：手机上做好一个功能，就在这里登记一条，按权限给人看。"""
from dataclasses import dataclass

from apps.access_control.module_policy import has_permission


@dataclass(frozen=True)
class Entry:
    key: str  # 'outsourcing.printing'
    group: str  # 'outsourcing'
    title: str  # '丝印'
    permission: str
    todo_sources: tuple[str, ...] = ()  # 入口上的数字取哪几个待办来源


# 分组和先后照电脑端菜单
GROUPS = (("production", "生产"), ("workshop", "车间"), ("outsourcing", "外发"),
          ("purchasing", "采购"), ("warehouse", "仓库"), ("finance", "财务"))
ENTRIES: list[Entry] = []


def register(entry: Entry) -> None:
    ENTRIES.append(entry)


def allowed_entries(request) -> list[Entry]:
    return [entry for entry in ENTRIES if has_permission(request, entry.permission)]


def entries_for(request) -> list[dict]:
    allowed = allowed_entries(request)
    groups = [
        {"key": key, "title": title,
         "entries": [{"key": entry.key, "title": entry.title} for entry in allowed if entry.group == key]}
        for key, title in GROUPS
    ]
    return [group for group in groups if group["entries"]]
