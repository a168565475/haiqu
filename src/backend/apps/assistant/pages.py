"""带路：智能体能打开的页面都在这里登记。模型只能按名字选，给不了任意地址；没权限的不下发。"""
import re
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlencode
from uuid import UUID

from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.core.api.permissions import BusinessActionPermission
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.unified_selectors import unified_order_sources
from apps.procurement.models import PurchaseOrder
from apps.production_tasks.dashboard import source_context, source_permissions
from apps.production_tasks.models import ProductionTaskStatus
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workflow.factory_access import is_manager, manager_work

TASK_VIEW = "production_tasks.view_productiontask"


@dataclass(frozen=True)
class ListPage:
    path: str
    permissions: tuple[str, ...]  # 有其中一项就能打开，和菜单一致
    search: str = ""  # 页面地址里搜索框对应的参数名；空表示不支持
    extra: tuple[tuple[str, str], ...] = ()


# 名字和菜单一致。只登记地址参数确实能带进筛选的列表。
LIST_PAGES = {
    "生产订单": ListPage("/production-tasks", (TASK_VIEW,), "search"),
    "生产总览": ListPage("/workbench/production-overview", (TASK_VIEW,)),
    "BOM 管理": ListPage("/boms", ("boms.view_bom",), "task_number"),
    "计划排产": ListPage("/workshop/scheduling", ("production_scheduling.view_productionschedule",), "search"),
    "金工作业计划": ListPage("/workshop/plans/metalworking", ("production_scheduling.view_productionschedule",), "search"),
    "裁剪作业计划": ListPage("/workshop/plans/cutting", ("production_scheduling.view_productionschedule",), "search"),
    "车缝作业计划": ListPage("/workshop/plans/sewing", ("production_scheduling.view_productionschedule",), "search"),
    "装配作业计划": ListPage("/workshop/plans/assembly", ("production_scheduling.view_productionschedule",), "search"),
    "材料跟踪": ListPage("/workshop/material-tracking", ("production_scheduling.view_productionschedule",), "task_number"),
    "委外加工": ListPage("/workshop/outsourcing", ("outsourcing.view_outsourcingorder",), "search"),
    "车间领料": ListPage("/workshop/material-issues", ("material_issues.view_materialissue",), "search"),
    "报工记录": ListPage("/workshop/work-reports", ("workshop_reporting.view_workreport",)),
    "工价方案": ListPage("/workshop/wage-schemes", ("workshop_reporting.view_wagescheme",)),
    "采购需求": ListPage("/purchase-orders", ("procurement.view_purchaseorder",)),
    "采购批次": ListPage("/purchase-orders", ("procurement.view_purchaseorder",), "q", (("view", "orders"),)),
    "采购跟踪": ListPage("/purchase-tracking", ("procurement.view_purchaseorder",)),
    "供应商": ListPage("/suppliers", ("procurement.view_supplier",)),
    "原料库存": ListPage("/inventory/materials", ("inventory.view_materialinbound",), "q", (("stock_kind", "RAW"),)),
    "半成品库存": ListPage("/inventory/materials", ("inventory.view_materialinbound",), "q", (("stock_kind", "SEMI"),)),
    "成品汇总": ListPage("/inventory/finished-goods", ("inventory.view_finishedgoodsreceipt",)),
    "考勤月表": ListPage("/attendance/workbench", ("attendance.view_attendance",)),
    "工资管理": ListPage("/payroll", ("attendance.view_payroll",)),
    "应收对账单": ListPage("/finance/statements", ("finance.view_receivablestatement",)),
    "采购应付": ListPage("/finance/purchase-payables", ("finance.view_purchasepayable",)),
    "外发应付": ListPage("/finance/outsource-payables", ("finance.view_outsourcepayable",)),
    "供应商付款": ListPage("/finance/supplier-payments", ("finance.view_supplierpayment",)),
}
RECORD_PAGES = ("生产任务单", "外发单", "采购单")
PAGE_NAMES = (*RECORD_PAGES, *LIST_PAGES)


class GoToPage(ValidationError):
    """对话里办不了，要他到页面上办。入口由程序放在回答下面，不靠模型再去开；``note`` 只说给模型。"""

    def __init__(self, reason: str, page: str, note: str = ""):
        super().__init__(f"{reason}请到“{page}”页面上办。")
        self.page, self.note = page, note


def task_path(pk) -> str:
    return f"/production-tasks/{pk}"


def schedule_path(pk) -> str:
    return f"/workshop/scheduling/{pk}"


def work_path(pk) -> str:
    return f"/factory-work/{pk}"


def outsourcing_path(pk) -> str:
    return f"/workshop/outsourcing/tube/{pk}"


def purchase_path(pk) -> str:
    return f"/purchase-orders/{pk}/details"


@contextmanager
def as_page(actor, view_class, action: str, denied: str):
    """用页面自己的接口身份查，权限和范围都照它的来。"""
    with source_context(actor, view_class) as view:
        view.action = action
        if not BusinessActionPermission().has_permission(actor, view):
            raise PermissionDenied(denied)
        yield view


def visible_tasks(actor):
    """和“生产订单”页同一个范围。必须带上页面身份：不带时现有函数会把别的模块的授权也算进来，看到的比页面多。"""
    from apps.production_tasks.api.views import ProductionTaskViewSet

    with source_context(actor, ProductionTaskViewSet):
        return accessible_production_tasks(actor, TASK_VIEW).filter(archived_at__isnull=True)


def _visible_outsourcing(actor):
    _, sources = source_permissions(actor)
    with source_context(actor, sources["outsourcing"]):
        return TubeOutsourcingOrder.objects.filter(pk__in=unified_order_sources(actor, {}).order_by().values("pk"))


def _visible_purchases(actor):
    from .tool_queries import purchase_scopes

    ids = [pk for tasks in purchase_scopes(actor).values() for pk in tasks]
    return PurchaseOrder.objects.filter(production_task_id__in=ids, archived_at__isnull=True)


def _granted(actor, kind: str) -> bool:
    granted, _ = source_permissions(actor)
    if kind == "生产任务单":
        return granted["tasks"]
    if kind == "外发单":
        return granted["outsourcing"]
    if kind == "工作":
        return is_manager(actor)
    return has_permission(actor, "procurement.view_purchaseorder")


def resolve_page(actor, name: str, *, number: str = "", search: str = "", status: str = "") -> tuple[str, str]:
    """返回（按钮上的字，页面地址）。单据要本人看得到才给。"""
    if name in RECORD_PAGES:
        number = number.strip().upper()
        if not number:
            raise ValidationError({"number": f"打开{name}要给完整单号。"})
        if not _granted(actor, name):
            raise PermissionDenied(f"本人没有查看{name}的权限。")
        queryset, field, path = {
            "生产任务单": (visible_tasks, "task_number", task_path),
            "外发单": (_visible_outsourcing, "order_number", outsourcing_path),
            "采购单": (_visible_purchases, "order_number", purchase_path),
        }[name]
        pk = queryset(actor).filter(**{field: number}).values_list("pk", flat=True).first()
        if pk is None:
            raise ValidationError({"number": f"没有查到{name} {number}，可能单号不对，或本人看不到。"})
        return f"{name} {number}", path(pk)
    page = LIST_PAGES[name]
    if not any(has_permission(actor, code) for code in page.permissions):
        raise PermissionDenied(f"本人没有打开“{name}”的权限。")
    query = dict(page.extra)
    if search.strip():
        if not page.search:
            raise ValidationError({"search": f"“{name}”不支持带搜索词打开，请不填搜索词。"})
        query[page.search] = search.strip()
    if status:
        if name != "生产订单" or status not in ProductionTaskStatus.values:
            raise ValidationError({"status": "只有“生产订单”能按状态打开。"})
        query["status"] = status
    label = " ".join(filter(None, (name, search.strip(), ProductionTaskStatus(status).label if status else "")))
    return label, page.path + (f"?{urlencode(query)}" if query else "")


_RECORD_PATHS = (
    (re.compile(r"^/production-tasks/([0-9a-f-]{36})(?:/edit)?$"), "生产任务单", visible_tasks, "task_number"),
    (re.compile(r"^/(?:workshop|warehouse)/outsourcing/tube/([0-9a-f-]{36})$"), "外发单", _visible_outsourcing, "order_number"),
    (re.compile(r"^/purchase-orders/([0-9a-f-]{36})/\w+$"), "采购单", _visible_purchases, "order_number"),
    (re.compile(r"^/factory-work/([0-9a-f-]{36})$"), "工作", manager_work, "task__task_number"),
    (re.compile(r"^/boms/([0-9a-f-]{36})/\w+$"), "BOM", None, "production_task__task_number"),
)


def describe_page(actor, path: str) -> str:
    """提问时开着哪个页面。单号由程序按本人权限查出来，不用前端给的文字；认不出就返回空。"""
    path = path.split("?", 1)[0].split("#", 1)[0]
    for pattern, kind, queryset, field in _RECORD_PATHS:
        found = pattern.match(path)
        if not found:
            continue
        if kind == "BOM":
            from .tool_queries import can_read_boms, visible_boms

            rows = visible_boms(actor) if can_read_boms(actor) else None
        else:
            rows = queryset(actor) if _granted(actor, kind) else None
        try:
            number = rows.filter(pk=UUID(found[1])).values_list(field, flat=True).first() if rows is not None else None
        except (ValueError, PermissionDenied):
            number = None
        if not number:
            return ""
        return f"生产任务单 {number} 的 BOM" if kind == "BOM" else f"{kind} {number}"
    return next((f"“{name}”列表" for name, page in LIST_PAGES.items() if page.path == path), "")
