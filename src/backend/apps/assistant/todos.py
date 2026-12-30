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
from apps.core.menu_todos import PARTS, SOURCES
from apps.workflow.factory_access import is_manager
from apps.workflow.factory_selectors import list_work, personal_list

from . import proposals, whose
from .actor import ToolTimeout, looking_as
from .page_guides import GUIDES, guide_for
from .pages import as_page, task_path, task_purchase_path, visible_tasks, work_path
from .prompts import as_material
from .records import together
from .tool_queries import PAUSED, Found, paused_among

logger = logging.getLogger(__name__)
SOME = 8  # 每类最多列几条
WAGES = "/workshop/wage-schemes"
PAYMENTS = "/business-purchasing/payments"
MANY = 20  # 后面能一起办的，多列一些，好说“这几项都……”


def _row(number, title="", note="", path="") -> dict:
    """``number`` 是生产任务单号，没有挂的留空；ERP 自己编的入库单号、外发单号这些不列，员工不认。"""
    return {"number": number or "", "title": title, "note": note, "path": path}


def _text(*parts) -> str:
    return " ".join(filter(None, parts))


def _names(names) -> str:
    """同名的几款只写一次，最多写三个。"""
    return "、".join(list(dict.fromkeys(names))[:3])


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
        due = {str(pk): day for pk, day in late.items()} if late else {}
        tasks = sorted(ProductionTask.objects.filter(pk__in=list(due)), key=lambda task: (due[str(task.pk)], task.task_number))
        return [_row(task.task_number, _names(task.products.values_list("product_name_snapshot", flat=True)), f"计划 {due[str(task.pk)]} 做完") for task in tasks[:SOME]]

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
    return page["meta"]["total"], [_row(task["task_number"], _names(product["product_name"] for product in task["product_summaries"]), f"交期 {task['delivery_date']}")
                                   for task in page["data"]]


def _wage_page(actor, size=1):
    from apps.workshop_reporting.api.views import WageSchemeViewSet

    if not has_permission(actor, "workshop_reporting.approve_wagescheme"):
        return None
    with as_page(actor, WageSchemeViewSet, "list", "本人没有查看工价方案的权限。") as view:
        # 厂长和总经理各看各的：只算现在轮到本人批的
        actor.query_params = {"status": "TO_APPROVE", "page_size": str(size)}
        try:
            return view.list(actor).data
        finally:
            actor.query_params = {}


def _wages_to_approve(actor, today):
    page = _wage_page(actor)
    return None if page is None else (page["meta"]["total"], [])


def _wage_rows(actor, today):
    return [_row(row["production_task"]["task_number"], _text(row["product"]["name"], row["scope_craft"]["name"]), f"{row['created_by']} 交的", f"{WAGES}?detail={row['id']}")
            for row in _wage_page(actor, SOME)["data"]]


def _business_purchasing(what, code):
    """业务采购的单子，只给条数；明细见 ``_business_rows``。"""
    def query(actor, today):
        from apps.business_purchasing import permissions, todos

        if not permissions.enabled() or not getattr(todos, code)(actor):
            return None
        return len(getattr(todos, what)(actor)), []

    return query


def _contract_rows(actor, today):
    from apps.business_purchasing.todos import contracts_to_review

    return [_row(order.order_no, "盖章合同", f"{timezone.localdate(order.review_sent_at)} 交的" if order.review_sent_at else "", f"/business-purchasing/orders/{order.pk}")
            for order in contracts_to_review(actor)[:SOME]]


def _payment_rows(actor, today):
    from apps.business_purchasing.todos import payments_to_approve

    return [_row(payment.order.order_no if payment.order_id else payment.sample.sample_no, f"{payment.get_kind_display()} {payment.amount:,.2f}",
                 f"{payment.applied_by.display_name} 申请的",
                 PAYMENTS)  # 在付款页点开就能批；批的人不一定打得开订单
            for payment in payments_to_approve(actor)[:SOME]]


def _punches(actor, today):
    """员工打卡时自己报的数，等主管核了提交；一张单一天算一件。"""
    from . import punch_tools

    if not punch_tools.may_submit(actor):
        return None
    found = punch_tools.to_submit(actor)
    return len(found), [_row(number, punch_tools.day_name(day), punch_tools.note(rows)) for (day, number), rows in found.items()]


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
    sales: bool = False  # 业务那边的：厂长查下面的人时不列
    late: bool = False  # 已经过了日子的：单独列，不算进“我的待办”的数字
    page_rows: Callable | None = None  # 涉及价格的，明细只给本人在“我的待办”页看，不过模型


KINDS = (
    Kind("等我验收的工作", "/factory-work", query=_submitted_work, show=MANY,
         hint=("work-verify", "看过结果后，说“这几项都验收通过”可以一起验收；要退回的，说哪一项、什么原因、改到哪天。")),
    Kind("派给我的工作", "/factory-work", query=_my_work),
    Kind("等着排产的任务", "/workshop/scheduling/new", query=_to_schedule,
         hint=("schedule-create", "说“给某张单排产”，再说材料、金工、车缝、成品四个日期和工艺，我来备好排产单。")),
    Kind("还没下完单的采购单", "/purchase-orders", _purchases_to_order, "purchase-orders"),
    Kind("逾期没到的采购", "/purchase-tracking?risk=OVERDUE", _overdue_purchases, "purchase-tracking", late=True),
    Kind("待收货的采购", "/purchase-inbound?status=WAITING_RECEIPT", _inbounds, "purchase-inbounds"),
    Kind("待检验的到货", "/purchase-inbound/records", _checks, "purchase-receipt-records"),
    Kind("该发出或收回的委外单", "/warehouse/outsourcing?waiting=1", _warehouse_outsourcing, "warehouse-outsourcing"),
    Kind("待审核的领料", "/workshop/material-issues?status=PENDING_REVIEW", _issues, "material-issues"),
    Kind("待确认的半成品入库", "/inventory/semi-finished/receipts?pending=1", _semi_receipts, "semi-receipt-records"),
    *(Kind(f"逾期的{name}作业计划", f"/workshop/plans/{page}?late=1", _late_plans(category), "workshop-internal-plan", category, late=True)
      for category, name, page in (("METAL", "金工", "metalworking"), ("CUTTING", "裁剪", "cutting"), ("SEWING", "车缝", "sewing"), ("ASSEMBLY", "装配", "assembly"))),
    Kind("等着核实的打卡报工", "/workshop/work-reports", query=_punches, guide="核实打卡报工",
         hint=("punch-submit", "说“核一下某张单的打卡报工”，我把每个人报的数放出来，你看过直接点整单提交。")),
    Kind("该开、还没开的车缝外协单", "/workshop/outsourcing", _unordered_sewing, "workshop-outsourcing", "SEWING", guide="新建车缝外发单"),
    Kind("该开、还没开的丝印外协单", "/workshop/outsourcing", _unordered_printing, "workshop-outsourcing", "SCREEN_PRINTING", guide="新建丝印外发单"),
    Kind("待审核的开发信", "/outreach/sequences", badge="outreach-sequences", sales=True),
    Kind("待审批的工价方案", f"{WAGES}?status=TO_APPROVE", query=_wages_to_approve, page_rows=_wage_rows,
         hint=("wage-decide", "说“审核某张单的工价”，我把那一份放出来，你看过直接点批准或退回。")),
    Kind("等我审的合同", "/business-purchasing/orders", query=_business_purchasing("contracts_to_review", "may_look"), page_rows=_contract_rows, sales=True),
    Kind("等我批的付款", PAYMENTS, query=_business_purchasing("payments_to_approve", "may_approve"), page_rows=_payment_rows, sales=True),
)


def _count(actor, kind: Kind, today, rows=True, badges=None) -> tuple[int, list[dict]] | None:
    """``badges`` 是这一次已经算过的角标：四种作业计划、两种外协单各是同一个角标的一部分，只算一次。"""
    if kind.query is not None:
        return kind.query(actor, today)
    badges = {} if badges is None else badges
    if kind.badge not in badges:
        badges[kind.badge] = SOURCES[kind.badge](actor, today)
    value = badges[kind.badge]
    if isinstance(value, dict):
        value = value.get(kind.plan)
    if value is None:
        return None
    return value, kind.rows(actor, today) if rows and value and kind.rows else []


def _guide(actor, kind: Kind) -> dict:
    found = guide_for(actor, GUIDES[kind.guide].pages[0], kind.guide) if kind.guide else None
    return {"guide": {"name": kind.guide, "key": found.key, "keyword": ""}} if found else {}


def numbers(actor, own=False) -> list[dict]:
    """只要每类几件、去哪办，给小助手上的数字用；和 my_todos 给的条数是同一个数。

    ``own`` 只算菜单角标没有的几类，别的写明用哪个角标（``badge``：在 /menu-todos/ 的哪一份、叫什么），页面拿已经取到的数填上，
    不再算一遍。角标里没有的，就是他没有这一类。
    """
    groups = collect(actor, rows=False, kinds=[kind for kind in KINDS if not (own and kind.badge)])[0]
    counted = {group["label"]: {key: group[key] for key in ("label", "count", "path", "late", "guide") if key in group} for group in groups}
    if own:
        counted |= {kind.label: {"label": kind.label, "path": kind.path, "late": kind.late, "badge": [PARTS[kind.badge], kind.plan] if kind.plan else ["counts", kind.badge], **_guide(actor, kind)}
                    for kind in KINDS if kind.badge}
    return [counted[kind.label] for kind in KINDS if kind.label in counted]


def collect(actor, rows=True, sales=True, kinds=None, page=False) -> tuple[list[dict], list[str], list[str]]:
    """（有事的几类，查过没有的几类，没算出来的几类）。没有权限的类别三处都不出现。

    ``page`` 是给本人在页面上看的，带上不过模型的明细。
    """
    today, groups, empty, failed, badges = timezone.localdate(), [], [], [], {}
    kinds = [kind for kind in (KINDS if kinds is None else kinds) if sales or not kind.sales]
    for index, kind in enumerate(kinds):
        try:
            with transaction.atomic():
                found = _count(actor, kind, today, rows, badges)
                if page and kind.page_rows and found and found[0]:
                    found = found[0], kind.page_rows(actor, today)
        except APIException:  # 岗位不符、功能没启用：和角标一样，等于没有这一类
            continue
        except ToolTimeout:
            failed += [rest.label for rest in kinds[index:]]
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
        groups.append({"label": kind.label, "count": count, "path": kind.path, "late": kind.late, "rows": items[:kind.show], "hint": _hint(actor, kind), **_guide(actor, kind)})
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


def page(actor) -> tuple[list[dict], list[str]]:
    """“我的待办”页：（有事的几类，没算出来的几类）。点“去办”打开整张列表，不替他筛：自动筛过的列表会让人以为单子没了。"""
    groups, _, failed = collect(actor, page=True)
    return [{**{key: group[key] for key in ("label", "count", "late", "rows")}, "path": group["path"].split("?")[0]}
            for group in _card(groups, _task_links(actor, groups))], failed


HOW = "这些都是他本人该办、能办的。回答先照 summary 把每一类和条数说全，照抄，不要自己数，也不要漏掉、合并哪一类；再细说最急的几件。"


def summary(groups: list[dict]) -> str:
    if not groups:
        return "现在没有等着他办的事"
    return f"一共 {len(groups)} 类 {sum(group['count'] for group in groups)} 件：{'；'.join(f'{group["label"]} {group["count"]} 件' for group in groups)}"


def _paused_note(groups: list[dict]) -> list[str]:
    numbers = dict.fromkeys(row["number"] for group in groups for row in group["rows"] if row["note"].endswith(f"这张单{PAUSED}"))
    return [f"{'、'.join(numbers)} 现在{PAUSED}：先不用买料，也不用催，要告诉他。条数照页面上的来，把暂停的也算在里面。"] if numbers else []


def _told(groups: list[dict], see="请他点“去办”看") -> list[dict]:
    return [{"what": group["label"], "count": group["count"], "rows": [
        {"number": row["number"], "title": as_material(row["title"]) if row["title"] else "", "note": row["note"]} for row in group["rows"]],
        **({} if group["rows"] else {"content": f"这一类的内容不经手，{see}"})} for group in groups]


OWN = "提问的人自己"
HOW_OTHERS = "这些是 whose 里写的那位该办的，不是提问的人的。回答第一句先写明是谁的，再照 summary 把每一类和条数说全，照抄；几个人分开的，分开说。只看，不能替他办。"


def _others(actor, people) -> Found:
    """按每个人自己的权限算，几个人一样的合在一起说。点不了“去办”：那是别人的活，提问的人打开页面看到的也不是那位的。"""
    roles, seen = whose.roles_of(people), {}
    for person in people:
        them = looking_as(actor, person)
        groups, empty, failed = collect(them, sales=actor.user.is_superuser) if them else ([], [], [])
        groups = [{**group, "label": group["label"].replace("等我", "等本人").replace("给我", "给本人"), "path": "", "hint": "",
                   "rows": [{**row, "path": ""} for row in group["rows"]]} for group in groups]
        for group in groups:
            group.pop("guide", None)
        same = seen.setdefault(json.dumps(groups, ensure_ascii=False, sort_keys=True), ([], groups, empty, failed, them is not None))
        same[0].append(person)
    parts, cards, links, warnings = [], [], {}, []
    for same, groups, empty, failed, usable in seen.values():
        name = whose.called(same, roles)
        parts.append({"whose": name, "summary": summary(groups) if usable else "这位还用不了 ERP，没有待办", "todos": _told(groups, "页面上只有本人看得到"), "nothing_in": empty})
        links |= _task_links(actor, groups)
        cards += [{**group, "label": f"{name}：{group['label']}"} if len(seen) > 1 else group for group in groups]
        warnings += [*_paused_note(groups), *((f"{name} 的这几类没有算出来：{'、'.join(failed)}",) if failed else ())]
    title = whose.called(people, roles)
    return Found({**(parts[0] if len(parts) == 1 else {"people": parts}), "how": HOW_OTHERS}, total=sum(group["count"] for group in cards), warnings=tuple(warnings), links=links,
                 action={"title": f"{title}的待办", "path": "", "now": False, "todos": _card(cards, links), "whose": title} if cards else None)


def _somebody(actor, who: str) -> Found | None:
    """问的是别人的；是他自己的给 None。"""
    if not who and (name := whose.mentioned(actor)):
        return Found({"note": f"他这句问的像是“{name}”有什么要办的，不是他自己的：把 who 填成“{name}”再查。真是问他自己的，who 填“自己”再查。"})
    if not who or who in whose.SELF or who == actor.employee.display_name:
        return None
    asked = whose.find(actor, who)
    if [person.pk for person in asked.people] == [actor.employee.pk]:
        return None
    if not asked.people:
        return Found({"note": asked.note, **({"choices": list(asked.choices)} if asked.choices else {})})
    return _others(actor, asked.people)


def my_todos(actor, args) -> Found:
    if (found := _somebody(actor, args.get("who", "").strip())) is not None:
        return found
    groups, empty, failed = collect(actor)
    links = _task_links(actor, groups)
    return Found({"whose": OWN, "summary": summary(groups), "todos": _told(groups), "nothing_in": empty, **({"how": HOW} if groups else {})}, total=sum(group["count"] for group in groups),
                 warnings=(*_paused_note(groups), *((f"这几类没有算出来，请他到页面上看：{'、'.join(failed)}",) if failed else ())),
                 links={**links, **{row["number"]: row["path"] for group in groups for row in group["rows"] if row["path"].startswith("/factory-work/")}},
                 action={"title": "我的待办", "path": "", "now": False, "todos": _card(groups, links)} if groups else None)


def listed_in(output: str) -> list[str]:
    """从给模型的结果里取出卡上列了哪几条，按先后；后面他说“这些都……”时用来认是哪几条。"""
    try:
        data = json.loads(output)["data"]
        found = data["todos"] if data.get("whose", OWN) == OWN else []  # 别人的待办，不能接着说“这些都办了”
    except (ValueError, KeyError, TypeError):
        return []
    return [_text(row.get("number"), row.get("title")) for group in found for row in group.get("rows", ())]
