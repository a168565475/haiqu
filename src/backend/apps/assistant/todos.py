"""我的待办：各岗位工作台里等着本人办的事，只查只带路，不在这里办。

条数不另算：有菜单角标的直接用角标的（``core.menu_todos``），没有的用对应页面自己的查询，所以点“去办”进去看到的条数和这里一样。
明细只取前几条给人看。涉及价格和客户资料的只给条数，内容不过模型。
"""
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.access_control.module_policy import has_permission
from apps.core.menu_todos import SOURCES
from apps.workflow.factory_access import is_manager
from apps.workflow.factory_selectors import list_work, personal_list

from . import proposals
from .actor import ToolTimeout
from .page_guides import guide_for
from .pages import as_page, task_path, task_purchase_path, visible_tasks, work_path
from .prompts import as_material
from .records import together
from .tool_queries import PAUSED, Found, paused_among

logger = logging.getLogger(__name__)
SOME = 8  # 每类最多列几条
OUTSIDE = "委外加工"  # 接引导的两类都在这一页
MANY = 20  # 后面能一起办的，多列一些，好说“这几项都……”


def _row(number, title="", note="", path="") -> dict:
    """``number`` 是生产任务单号，没有挂的留空；ERP 自己编的入库单号、外发单号这些不列，员工不认。"""
    return {"number": number or "", "title": title, "note": note, "path": path}


def _text(*parts) -> str:
    return " ".join(filter(None, parts))


def _by_task(rows, title, note) -> list[dict]:
    return [_row(row["task_number"], title(row), note(row)) for row in rows]


# ── 明细：和角标同一个查询函数，取前几条 ──


def _inbounds(actor, today):
    from apps.inventory.warehouse_workbench_internal_purchase import waiting_purchases

    lines = {}
    for row, _ in waiting_purchases(actor):  # 采购入库页面里，同一张生产任务的几张采购单是一行
        lines.setdefault(row["task_number"] or row["number"], _row(row["task_number"], row["product"] if row["task_number"] else _text(row["party"], row["product"]),
                                                                   f"{row['date'] or '没写日期'} 到，{row['status']}"))
    return list(lines.values())


def _checks(actor, today):
    from apps.inventory.purchase_receipt_records import purchase_receipt_scope, receipt_record_permissions
    from apps.outsourcing.quality_services import QUALITY_CONFIRM, quality_schema_ready, scoped_quality_receipts

    rows = []
    if has_permission(actor, "inventory.quality_confirm_material"):
        records, _, _ = purchase_receipt_scope(actor, receipt_record_permissions(actor))
        rows += [_arrived(record) for record in records.filter(status="PENDING_QUALITY").prefetch_related("lines").order_by("created_at", "pk")[:SOME]]
    if has_permission(actor, QUALITY_CONFIRM) and quality_schema_ready():
        receipts = scoped_quality_receipts(actor, QUALITY_CONFIRM).filter(status="PENDING").select_related("production_task").order_by("receipt_date", "pk")
        rows += [_row(receipt.production_task and receipt.production_task.task_number, receipt.craft_name, f"{receipt.receipt_date} 回来，外发回货待检")
                 for receipt in receipts[:SOME]]
    return rows


def _arrived(record) -> dict:
    """一次到货：哪张生产单的什么料、哪家送的、哪天到的。"""
    lines = sorted(record.lines.all(), key=lambda line: line.part_name_snapshot)  # 每次先后一样
    task, supplier = (next(filter(None, (getattr(line, name) for line in lines)), "") for name in ("production_task_number_snapshot", "supplier_name_snapshot"))
    return _row(task, _text(together(line.part_name_snapshot for line in lines), supplier) or "采购到货", f"{record.inbound_date} 到，采购到货待检")


def _warehouse_outsourcing(actor, today):
    from apps.inventory.warehouse_workbench_external import ACTIONS, items

    found = {}
    for side, codes in ACTIONS.items():
        if any(has_permission(actor, code) for code in codes):
            for row in items(actor, side, {"page": 1, "page_size": SOME})[1]:
                what = "该发出" if side == "dispatch" else "该收回"
                found.setdefault(row["id"], _row(row["task_number"], row["product"], f"{row['date']} {what}，{row['party']}",
                                                 f"/warehouse/outsourcing/tube/{row['id']}"))
    return list(found.values())


def _issues(actor, today):
    from apps.inventory.warehouse_workbench_internal import ISSUE, REVIEW
    from apps.material_issues.selectors import accessible_material_issues

    waiting = accessible_material_issues(actor, ISSUE).filter(
        pk__in=accessible_material_issues(actor, REVIEW).order_by().values("pk"), status="PENDING_REVIEW", assembly_root__isnull=True)
    return [_row(issue.production_task and issue.production_task.task_number, f"{issue.workshop.name if issue.workshop_id else '车间'}领料",
                 f"{timezone.localdate(issue.submitted_at)} 提交" if issue.submitted_at else "")
            for issue in waiting.select_related("production_task", "workshop").order_by("submitted_at", "pk")[:SOME]]


def _semi_receipts(actor, today):
    from apps.inventory.warehouse_workbench_internal import receipt_page

    rows = receipt_page(actor, "PENDING", 0, SOME * 4)[1]
    return [_row(row["task_number"], row["product"], row["party"]) for row in rows if row["kind"] == "semi"]


def _tracked(actor):
    from apps.procurement.tracking_permissions import accessible_tracking_task_ids

    return accessible_tracking_task_ids(actor)


def _purchases_to_order(actor, today):
    from apps.procurement.task_order_selectors import task_line_counts, task_order_rows, task_order_states
    from apps.production_tasks.selectors import accessible_production_tasks

    states = task_order_states(accessible_production_tasks(actor).filter(archived_at__isnull=True).order_by().values_list("pk", flat=True))
    tasks = task_order_rows(states, "OPEN")[:SOME]
    counts = task_line_counts(states, [task.pk for task in tasks])
    return [_row(task.task_number, "、".join(dict.fromkeys(item.product_name_snapshot for item in task.products.all())),
                 f"{sum(counts[task.pk])} 种料还没下单", task_purchase_path(task.pk)) for task in tasks]


def _overdue_purchases(actor, today):
    from apps.procurement.workbench import arrival_queues

    rows = sorted(arrival_queues(_tracked(actor), today)[0]["overdue"], key=lambda row: row["delivery_date"] or "")
    return [_row(row["task_number"], row["material_name"], f"{row['supplier_name']}，约定 {row['delivery_date']} 到") for row in rows]


def _late_plans(category):
    def rows(actor, today):
        from apps.production_tasks.director_workbench import late_plan_tasks
        from apps.production_tasks.models import ProductionTask

        late = late_plan_tasks(actor, today).get(category, ())
        tasks = ProductionTask.objects.filter(pk__in=late).order_by("delivery_date", "task_number")
        return [_row(task.task_number, "、".join(task.products.values_list("product_name_snapshot", flat=True)[:3]), f"交期 {task.delivery_date}") for task in tasks[:SOME]]

    return rows


def _late_tasks(rows, today):
    return _by_task([row for row in rows["tasks"] if row["sewing_return_date"] < today],
                    lambda row: row["products"], lambda row: f"计划 {row['sewing_return_date']} 车缝回货")


def _unordered_sewing(actor, today):
    from apps.outsourcing.sewing_workbench import unordered_tasks

    return _late_tasks(unordered_tasks(actor, today), today)


def _unordered_printing(actor, today):
    from apps.outsourcing.printing_todos import unordered_printing_tasks

    return _late_tasks(unordered_printing_tasks(actor, today), today)


# ── 角标没有的几类，用对应页面自己的查询 ──


def _submitted_work(actor, today):
    if not is_manager(actor):
        return None
    page = list_work(actor, status="SUBMITTED")
    return page["count"], [_row(row["number"], row["title"], f"{row['assignee']} 交的", work_path(row["id"])) for row in page["items"]]


def _my_work(actor, today):
    rows = [row for row in personal_list(actor)["items"] if row["can_feedback"]]
    note = {"PENDING": "还没接单", "BLOCKED": "遇到阻碍"}
    return len(rows), [_row(row["number"], row["title"], f"{row['manager']} 派的，{row['due_at'][:10]} 前" + (f"，{note[row['status']]}" if row["status"] in note else ""),
                            work_path(row["id"])) for row in rows]


def _to_schedule(actor, today):
    from apps.production_scheduling.api.views import ProductionScheduleViewSet

    if not has_permission(actor, "production_scheduling.add_productionschedule"):
        return None
    with as_page(actor, ProductionScheduleViewSet, "task_candidates", "本人没有查看排产的权限。") as view:
        page = view.task_candidates(actor).data
    return page["meta"]["total"], [_row(task["task_number"], "、".join(product["product_name"] for product in task["product_summaries"][:3]), f"交期 {task['delivery_date']}")
                                   for task in page["data"]]


def _wages_to_approve(actor, today):
    from apps.workshop_reporting.api.views import WageSchemeViewSet

    if not has_permission(actor, "workshop_reporting.approve_wagescheme"):
        return None
    with as_page(actor, WageSchemeViewSet, "list", "本人没有查看工价方案的权限。") as view:
        # 厂长和总经理各看各的：只算现在轮到本人批的
        actor.query_params = {"status": "TO_APPROVE", "page_size": "1"}
        try:
            return view.list(actor).data["meta"]["total"], []
        finally:
            actor.query_params = {}


@dataclass(frozen=True)
class Kind:
    label: str
    path: str  # “去办”打开的页面，和菜单角标点进去的一样
    rows: Callable | None = None  # 只列前几条
    badge: str = ""  # 菜单角标的名字，条数用它的
    plan: str = ""  # 角标分开给数字的，取哪一份：作业计划按车间，外协单按工艺
    query: Callable | None = None  # 没有角标的：一次给出条数和明细，没有权限给 None
    hint: tuple[str, str] = ("", "")  # （哪个操作开了、本人能办才说，接着可以怎么说）
    show: int = SOME
    guide: str = ""  # “去办”打开页面后接哪项操作引导，见 page_guides；他办不了的不接


KINDS = (
    Kind("等我验收的工作", "/factory-work", query=_submitted_work, show=MANY,
         hint=("work-verify", "看过结果后，说“这几项都验收通过”可以一起验收；要退回的，说哪一项、什么原因、改到哪天。")),
    Kind("派给我的工作", "/factory-work", query=_my_work),
    Kind("等着排产的任务", "/workshop/scheduling/new", query=_to_schedule,
         hint=("schedule-create", "说“给某张单排产”，再说材料、金工、车缝、成品四个日期和工艺，我来备好排产单。")),
    Kind("还没下完单的采购单", "/purchase-orders", _purchases_to_order, "purchase-orders"),
    Kind("逾期没到的采购", "/purchase-tracking?risk=OVERDUE", _overdue_purchases, "purchase-tracking"),
    Kind("待收货的采购", "/purchase-inbound?status=WAITING_RECEIPT", _inbounds, "purchase-inbounds"),
    Kind("待检验的到货", "/purchase-inbound/records", _checks, "purchase-receipt-records"),
    Kind("该发出或收回的委外单", "/warehouse/outsourcing?waiting=1", _warehouse_outsourcing, "warehouse-outsourcing"),
    Kind("待审核的领料", "/workshop/material-issues?status=PENDING_REVIEW", _issues, "material-issues"),
    Kind("待确认的半成品入库", "/inventory/semi-finished/receipts?pending=1", _semi_receipts, "semi-receipt-records"),
    *(Kind(f"逾期的{name}作业计划", f"/workshop/plans/{page}?late=1", _late_plans(category), "workshop-internal-plan", category)
      for category, name, page in (("METAL", "金工", "metalworking"), ("CUTTING", "裁剪", "cutting"), ("SEWING", "车缝", "sewing"), ("ASSEMBLY", "装配", "assembly"))),
    Kind("该开、还没开的车缝外协单", "/workshop/outsourcing", _unordered_sewing, "workshop-outsourcing", "SEWING", guide="新建车缝外发单"),
    Kind("该开、还没开的丝印外协单", "/workshop/outsourcing", _unordered_printing, "workshop-outsourcing", "SCREEN_PRINTING", guide="新建丝印外发单"),
    Kind("待审核的开发信", "/outreach/sequences", badge="outreach-sequences"),
    Kind("待审批的工价方案", "/workshop/wage-schemes?status=TO_APPROVE", query=_wages_to_approve),
)


def _count(actor, kind: Kind, today, rows=True) -> tuple[int, list[dict]] | None:
    if kind.query is not None:
        return kind.query(actor, today)
    value = SOURCES[kind.badge](actor, today)
    if isinstance(value, dict):
        value = value.get(kind.plan)
    if value is None:
        return None
    return value, kind.rows(actor, today) if rows and value and kind.rows else []


def _guide(actor, kind: Kind) -> dict:
    found = guide_for(actor, OUTSIDE, kind.guide) if kind.guide else None
    return {"guide": {"name": kind.guide, "key": found.key, "keyword": ""}} if found else {}


def numbers(actor) -> list[dict]:
    """只要每类几件、去哪办，给小助手上的数字用；和 my_todos 给的条数是同一个数。"""
    return [{key: group[key] for key in ("label", "count", "path", "guide") if key in group} for group in collect(actor, rows=False)[0]]


def collect(actor, rows=True) -> tuple[list[dict], list[str], list[str]]:
    """（有事的几类，查过没有的几类，没算出来的几类）。没有权限的类别三处都不出现。"""
    today, groups, empty, failed = timezone.localdate(), [], [], []
    for index, kind in enumerate(KINDS):
        try:
            with transaction.atomic():
                found = _count(actor, kind, today, rows)
        except APIException:  # 岗位不符、功能没启用：和角标一样，等于没有这一类
            continue
        except ToolTimeout:
            failed += [rest.label for rest in KINDS[index:]]
            break
        except Exception:
            logger.exception("待办 %s 没有算出来", kind.label)
            failed.append(kind.label)
            continue
        if found is None:
            continue
        count, items = found
        if not count:
            empty.append(kind.label)
            continue
        groups.append({"label": kind.label, "count": count, "path": kind.path, "rows": items[:kind.show], "hint": _hint(actor, kind), **_guide(actor, kind)})
    paused = set(paused_among(row["number"] for group in groups for row in group["rows"]))
    for group in groups:  # 条数照页面和角标，暂停的单也在里面，所以每条写明
        group["rows"] = [{**row, "note": "，".join(filter(None, (row["note"], f"这张单{PAUSED}")))} if row["number"] in paused else row for row in group["rows"]]
    return groups, empty, failed


def _hint(actor, kind: Kind) -> str:
    action, text = kind.hint
    return text if action and actor.tester_id is None and action in proposals.enabled_actions() and proposals.can_do(actor, action) else ""


def _task_links(actor, groups: list[dict]) -> dict[str, str]:
    """生产任务单号能点开的给地址；本人看不到的不给。"""
    if not has_permission(actor, "production_tasks.view_productiontask"):
        return {}
    numbers = {row["number"] for group in groups for row in group["rows"]}
    return {number: task_path(pk) for number, pk in visible_tasks(actor).filter(task_number__in=numbers).values_list("task_number", "pk")}


def _card(groups: list[dict], links: dict[str, str]) -> list[dict]:
    """给他看的卡：工作编号只给模型办事用，不列。点生产任务单号打开那张单；委外单、工作打开它自己。"""
    return [{**group, "rows": [{**row, "number": "" if row["path"].startswith("/factory-work/") else row["number"], "path": row["path"] or links.get(row["number"], "")}
                               for row in group["rows"]]} for group in groups]


HOW = "这些都是他本人该办、能办的。回答先照 summary 把每一类和条数说全，照抄，不要自己数，也不要漏掉、合并哪一类；再细说最急的几件。"


def summary(groups: list[dict]) -> str:
    if not groups:
        return "现在没有等着他办的事"
    return f"一共 {len(groups)} 类 {sum(group['count'] for group in groups)} 件：{'；'.join(f'{group["label"]} {group["count"]} 件' for group in groups)}"


def _paused_note(groups: list[dict]) -> list[str]:
    numbers = dict.fromkeys(row["number"] for group in groups for row in group["rows"] if row["note"].endswith(f"这张单{PAUSED}"))
    return [f"{'、'.join(numbers)} 现在{PAUSED}：先不用买料，也不用催，要告诉他。条数照页面上的来，把暂停的也算在里面。"] if numbers else []


def my_todos(actor, args) -> Found:
    groups, empty, failed = collect(actor)
    links = _task_links(actor, groups)
    told = [{"what": group["label"], "count": group["count"], "rows": [
        {"number": row["number"], "title": as_material(row["title"]) if row["title"] else "", "note": row["note"]} for row in group["rows"]],
        **({} if group["rows"] else {"content": "这一类的内容不经手，请他点“去办”看"})} for group in groups]
    return Found({"summary": summary(groups), "todos": told, "nothing_in": empty, **({"how": HOW} if groups else {})}, total=sum(group["count"] for group in groups),
                 warnings=(*_paused_note(groups), *((f"这几类没有算出来，请他到页面上看：{'、'.join(failed)}",) if failed else ())),
                 links={**links, **{row["number"]: row["path"] for group in groups for row in group["rows"] if row["path"].startswith("/factory-work/")}},
                 action={"title": "我的待办", "path": "", "now": False, "todos": _card(groups, links)} if groups else None)


def listed_in(output: str) -> list[str]:
    """从给模型的结果里取出卡上列了哪几条，按先后；后面他说“这些都……”时用来认是哪几条。"""
    try:
        found = json.loads(output)["data"]["todos"]
    except (ValueError, KeyError, TypeError):
        return []
    return [_text(row.get("number"), row.get("title")) for group in found for row in group.get("rows", ())]
