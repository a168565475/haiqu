"""后台里代表某个员工查数据：每次都从数据库重读账号和权限；查询一律只读、限时。"""
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from django.db import connection, transaction

from apps.access_control.module_policy import has_permission
from apps.access_control.superuser_services import sync_role_superuser
from apps.core.auth import active_employee_for
from apps.organizations.models import Employee
from apps.wecom.selectors import waiting_for_role

from .permissions import USE


class ActorDenied(Exception):
    """这个员工现在不能用 ERP（停用、归档、还没分配岗位等）。"""


class ToolTimeout(Exception):
    """一次工具调用的查询时间用完了。"""


@dataclass
class ActorContext:
    """现有查询函数需要的那部分 request。权限会缓存在它和 user 上，所以每次调用工具都要新建。"""

    user: Any
    employee: Any
    method: str = "GET"
    auth: Any = None
    tester_id: Any = None  # 管理员切换成这个员工来测试时，是哪位管理员
    said: Any = None  # 本人在这次对话里说过的话，只有“记住”用
    turn_id: Any = None
    conversation_id: Any = None
    files: tuple = ()  # 这个对话里上传过的文件
    disabled: tuple = ()  # 管理员关掉的工具，导出时也不能绕过
    earlier: tuple = ()  # 这一问里前面做成了的：（工具名，参数）
    refused: tuple = ()  # 这一问里前面没做成的工具名
    picks: bool = False  # 缺一项时放选项卡，见 asks.py
    quote: str = ""  # 模型指出的、他要求办这件事的那几个字，见 spoken.pointed
    by_quote: bool = False  # 这一次是凭 quote 认的，不是词表认得的：认是哪几条、认原因要更严
    picking: Any = None  # 正接着哪张选项卡往下办
    narrowed: tuple = ()  # 他说的单号有几张分单：选项卡只列这几张
    parser_context: dict = field(default_factory=dict)
    query_params: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)
    META: dict = field(default_factory=dict)
    request_id: Any = None  # 审计用
    action_trace: Any = None  # 在对话里办事时，写进审计的来源和卡的编号


def actor_for(employee_id, tester_id=None) -> ActorContext:
    """网页请求里由中间件做的检查，后台要自己做一遍。"""
    employee = Employee.objects.select_related("user").filter(pk=employee_id).first()
    if employee is None or employee.user_id is None:
        raise ActorDenied("没有可用的员工账号。")
    user = sync_role_superuser(employee.user)  # 可能写库，所以不能放进只读事务
    current = active_employee_for(user)
    if current is None:
        raise ActorDenied("这个员工账号已停用。")
    if waiting_for_role(user):
        raise ActorDenied("这个员工还没有分配岗位。")
    return ActorContext(user=user, employee=current, tester_id=tester_id)


def looking_as(viewer: ActorContext, employee) -> ActorContext | None:
    """按这位员工的权限看，只能查。用不了 ERP 的给 None。

    在只读事务里用，所以不像 ``actor_for`` 那样顺手更新账号；能不能看这位，由调用的地方先判断。
    """
    if active_employee_for(employee.user) is None or waiting_for_role(employee.user):
        return None
    return ActorContext(user=employee.user, employee=employee, tester_id=viewer.tester_id, disabled=viewer.disabled)


def may_still_use(actor: ActorContext) -> None:
    """后台替他做事之前：还能不能用企业智能体。收回了就停。"""
    if not has_permission(actor, USE):
        raise ActorDenied("这个员工已经不能使用企业智能体。")


@contextmanager
def quick_locks(*, seconds: int = 5):
    """拟卡和执行要锁单据：别人正在改就尽快放弃，不能一直等。"""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT set_config('lock_timeout', %s, true), set_config('statement_timeout', %s, true)", [f"{seconds}s", "15s"])
        yield


@contextmanager
def read_only(*, statement_ms: int = 10_000, total_seconds: float = 20.0):
    """里面的查询由 PostgreSQL 拒绝写入；单条语句和总时长都有上限。"""
    deadline = time.monotonic() + total_seconds

    def guard(execute, sql, params, many, context):
        if time.monotonic() > deadline:
            raise ToolTimeout("查询太久，已停止。")
        return execute(sql, params, many, context)

    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SELECT set_config('statement_timeout', %s, true)", [str(int(statement_ms))])
        with connection.execute_wrapper(guard):
            yield
