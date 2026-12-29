"""带路：智能体能打开的页面都在这里登记。模型只能按名字选，给不了任意地址；没权限的不下发。"""
import re
from contextlib import contextmanager
from urllib.parse import urlencode
from uuid import UUID

from django.db.models import F, Q
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.core.api.permissions import BusinessActionPermission
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.unified_selectors import unified_order_sources
from apps.procurement.models import PurchaseOrder
from apps.production_tasks.dashboard import source_context, source_permissions
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workflow.factory_access import is_manager, manager_work

from .grounding import plain
from .menu_pages import LIST_PAGES, can_open, denied_hint
from .records import title, together

TASK_VIEW = "production_tasks.view_productiontask"


WAGES = "工价方案"
RECORD_PAGES = ("生产任务单", "外发单", "采购单")
PAGE_NAMES = tuple(dict.fromkeys((*RECORD_PAGES, *LIST_PAGES)))  # “采购单”既是清单页也是一张单：给了单号开那张，没给开清单


class Missing(ValidationError):
    """办这件事还缺 ``field``，或模型填的那个不是他说的。开着选项卡就放选项给他点，没开就把这句话交给模型去问。

    ``tell`` 是他说了、可是用不了的原因，写在卡上给他看；是模型自己猜的，不写。
    """

    def __init__(self, field: str, detail: str, tell: str = ""):
        super().__init__(detail)
        self.field, self.tell = field, tell
        self.also: tuple[str, ...] = ()  # 同时还缺的


class GoToPage(ValidationError):
    """对话里办不了，要他到页面上办。入口由程序放在回答下面，不靠模型再去开；``note`` 只说给模型。"""

    def __init__(self, reason: str, page: str, note: str = "", *, number: str = ""):
        super().__init__(f"{reason}请到“{' '.join(filter(None, (page, number)))}”页面上办。")
        self.page, self.note, self.number = page, note, number  # number：打开的是哪张单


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


def task_purchase_path(pk) -> str:
    return f"/purchase-orders/tasks/{pk}"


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


def purchase_tasks(actor):
    """采购单页面看得到的生产任务。采购的人多半没有看生产订单的权限，不能拿 visible_tasks 判断。"""
    from apps.procurement.api.task_order_views import TaskOrderViewSet

    with as_page(actor, TaskOrderViewSet, "list", "本人没有查看采购单的权限。"):
        return ProductionTask.objects.filter(pk__in=list(accessible_production_tasks(actor).filter(archived_at__isnull=True).order_by().values_list("pk", flat=True)))


def _granted(actor, kind: str) -> bool:
    granted, _ = source_permissions(actor)
    if kind == "生产任务单":
        return granted["tasks"]
    if kind == "外发单":
        return granted["outsourcing"]
    if kind == "工作":
        return is_manager(actor)
    return has_permission(actor, "procurement.view_purchaseorder")


def _orders(actor, name: str) -> tuple:
    """（本人看得到的单，生产任务单号在哪个字段，一张单 → 每种料或工艺的说法和厂家，地址）。"""
    if name == "采购单":
        return (_visible_purchases(actor).prefetch_related("lines"), "production_task__task_number", purchase_path,
                lambda order: [(line.part_name_snapshot, line.specification_snapshot, line.supplier_name_snapshot) for line in order.lines.all()])
    return (_visible_outsourcing(actor).select_related("craft").prefetch_related("lines__factory"), "product_line__production_task__task_number", outsourcing_path,
            lambda order: [(order.craft.name, "", line.factory.name) for line in order.lines.all()] or [(order.craft.name, "", "")])


def _find_order(actor, name: str, number: str, search: str) -> tuple[str, str]:
    """按生产任务单号找它的采购单、外发单；有几张时靠料名、工艺、厂家分。给的是单据自己的编号也认。"""
    rows, task, path, describe = _orders(actor, name)
    found = []
    for order in rows.annotate(of_task=F(task)).filter(
            Q(of_task=number) | Q(of_task__startswith=f"{number}-") | Q(order_number=number)).order_by("created_at", "pk")[:50]:
        lines = describe(order)
        if all(plain(word) in plain(" ".join(map(" ".join, lines))) for word in search.split()):
            who = "、".join(dict.fromkeys(filter(None, (line[2] for line in lines))))
            found.append((title(name, order.of_task or "", together(line[0] for line in lines), who), who, path(order.pk)))
    if not found:
        about = f"（{search.strip()}）" if search.strip() else ""
        raise ValidationError({"number": f"没有查到 {number} 的{name}{about}，可能单号不对、还没有开，或本人看不到。"})
    if len(found) > 1:
        listed = "；".join(f"{label.removeprefix('打开 ')}（{who}）" for label, who, _ in found[:8])
        raise ValidationError({"search": f"{number} 有 {len(found)} 张{name}：{listed}。他说了是哪一张，就把料名、工艺或厂家填进 search；没说就先问他。"})
    return found[0][0], found[0][2]


def _purchase_page(actor, number: str) -> tuple[str, str] | None:
    """一张生产任务单就是一张采购单，还没下过单的也有；有几张分单就开清单搜出来。"""
    try:
        tasks = dict(purchase_tasks(actor).filter(Q(task_number=number) | Q(task_number__startswith=f"{number}-")).values_list("task_number", "pk"))
    except PermissionDenied:  # 只管包材的人没有这一页
        return None
    if len(tasks) > 1 and number not in tasks:
        return resolve_page(actor, "采购单", search=number)
    found = number if number in tasks else next(iter(tasks), None)
    return (f"采购单 {found}", task_purchase_path(tasks[found])) if found else None


def _wage_page(actor, number: str) -> tuple[str, str] | None:
    """等他批的只有一份就直接打开那一份；有几份就只列这张单等他批的。没有等他批的照常按单号搜。"""
    from . import wage_tools

    if not number or not wage_tools.may_decide(actor):
        return None
    try:
        rows = wage_tools.waiting(actor, number)
    except PermissionDenied:
        return None
    if len(rows) == 1:
        return f"{WAGES} {number}", wage_tools.wage_path(rows[0]["id"], {})
    return (f"{WAGES} {number}", f"{LIST_PAGES[WAGES].path}?{urlencode({'status': 'TO_APPROVE', 'search': number})}") if rows else None


def list_entry(actor, name: str) -> tuple[str, str] | None:
    """这个清单页面的入口；他打不开就没有。"""
    try:
        return resolve_page(actor, name)
    except PermissionDenied:
        return None


def resolve_page(actor, name: str, *, number: str = "", search: str = "", status: str = "") -> tuple[str, str]:
    """返回（按钮上的字，页面地址）。单据要本人看得到才给。"""
    if name in RECORD_PAGES and (number.strip() or name not in LIST_PAGES):
        number = number.strip().upper()
        if not number:
            raise ValidationError({"number": f"打开{name}要给完整的生产任务单号。"})
        if not _granted(actor, name):
            raise PermissionDenied(f"本人没有查看{name}的权限。")
        if name == "采购单" and not search.strip() and (page := _purchase_page(actor, number)):
            return page  # 他还说了料名或厂家的，往下找那一次下单的明细
        if name != "生产任务单":
            return _find_order(actor, name, number, search)
        pk = visible_tasks(actor).filter(task_number=number).values_list("pk", flat=True).first()
        if pk is None:
            raise ValidationError({"number": f"没有查到{name} {number}，可能单号不对，或本人看不到。"})
        return f"{name} {number}", task_path(pk)
    page = LIST_PAGES[name]
    if not can_open(actor, page):
        raise PermissionDenied(f"本人没有打开“{name}”的权限。" + denied_hint(actor, name))
    if name == WAGES:
        search = search.strip() or number
        if found := _wage_page(actor, search.upper()):
            return found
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
    (re.compile(r"^/(?:workshop|warehouse)/outsourcing/tube/([0-9a-f-]{36})$"), "外发单", _visible_outsourcing, "product_line__production_task__task_number"),
    (re.compile(r"^/purchase-orders/([0-9a-f-]{36})/\w+$"), "采购单", _visible_purchases, "production_task__task_number"),
    (re.compile(r"^/purchase-orders/tasks/([0-9a-f-]{36})$"), "采购单", purchase_tasks, "task_number"),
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
        return f"生产任务单 {number} 的{' BOM' if kind == 'BOM' else kind}" if kind in ("BOM", "采购单", "外发单") else f"{kind} {number}"
    return next((f"“{name}”列表" for name, page in LIST_PAGES.items() if page.path == path), "")
