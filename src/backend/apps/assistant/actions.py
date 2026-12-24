"""能在对话里办的事。每个操作登记一条：影响、能不能改回、去哪改回、受影响的单据、页面上对应哪个接口。

现有接口的影响说明是按一类操作写的，用在单个操作上会误导，所以卡片一律用这里的说明。没登记的操作，管理员开不了，模型也看不见。
"""
import re
from collections.abc import Callable
from dataclasses import dataclass

from apps.assistant_api.write_catalog import OPERATIONS
from apps.production_tasks.models import ProductionTaskStatus

from .pages import task_path

PRODUCTION_TASK = "PRODUCTION_TASK"


def _task_view():
    from apps.production_tasks.api.views import ProductionTaskViewSet

    return ProductionTaskViewSet


def _task_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    status = {key: ProductionTaskStatus(row["status"]).label for key, row in (("before", before), ("after", after))}
    return [{"name": "状态", **status}, {"name": "原因", "before": "", "after": parameters["reason"]}]


@dataclass(frozen=True)
class Action:
    name: str
    label: str
    impact: str  # 点了以后会怎样
    change_back: str  # 能不能改回，去哪改回
    record: str  # 受影响的单据类型，页面按它刷新
    wants: re.Pattern  # 他的话里要有这个意思才出卡
    page: Callable[[], type]  # 页面上做这件事的接口，权限和范围照它的来
    page_action: str
    rows: Callable[[dict, dict, dict], list[dict]]  # 卡片上“现在 → 之后”的几行
    path: Callable[[object], str]  # 单据页面的地址
    undo: str = ""  # 反向操作；有的才给“撤回”

    @property
    def permission(self) -> str:
        return OPERATIONS[self.name][0]


ACTIONS = {action.name: action for action in (
    Action("task-pause", "暂停生产任务", "暂停期间这张任务不能领料、下采购、外发和成品入库；报工照常可以录。", "可以撤回，或到生产任务页面点“恢复任务”。",
           PRODUCTION_TASK, re.compile("暂停|停一下|停一停|停下来|先停|停掉|停产|停工|别做了|先别做"), _task_view, "pause", _task_rows, task_path, undo="task-resume"),
    Action("task-resume", "恢复生产任务", "任务回到暂停前的状态，领料、下采购、外发和入库都恢复。", "可以撤回，或到生产任务页面点“暂停任务”。",
           PRODUCTION_TASK, re.compile("恢复|继续做|继续生产|接着做|复工|重新开始"), _task_view, "resume", _task_rows, task_path, undo="task-pause"),
)}


# 办事题库里写着“要有什么才考得了”，除了操作名，还有这些；做到哪一段就加到哪一段。
FEATURES: frozenset[str] = frozenset()


def open_actions(names) -> list[str]:
    """管理员开放的，而且现在的程序还支持。"""
    return [name for name in ACTIONS if name in set(names)]
