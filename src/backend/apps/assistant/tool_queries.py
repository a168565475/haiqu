"""各查询工具的取数。只调用现有页面用的查询和权限判断，不另写一套口径；合计、差额、超期天数在这里算好。"""
import re
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import reduce
from operator import or_
from typing import Any

from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.assistant_api.factory_sections import read_section
from apps.boms.models import BomLine, BomStatus
from apps.boms.selectors import accessible_boms, order_by_task_number
from apps.core.api.permissions import BusinessActionPermission
from apps.inventory.api.warehouse_board import can_read_stock
from apps.inventory.bom_inventory_sections import RAW_SECTIONS
from apps.inventory.public_inventory_queries import public_raw_inventory_page, public_semi_inventory_page
from apps.inventory.public_stock_mode import public_flow_enabled
from apps.procurement.models import PurchaseGroupLine
from apps.procurement.tracking_permissions import tracking_task_scopes
from apps.procurement.tracking_rules import coverage_is_incomplete
from apps.procurement.tracking_selectors import arrival_rows, coverage_rows
from apps.production_tasks.dashboard import source_context
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus

from .models import AssistantFile, FileState, Turn, TurnStatus
from .menu_pages import LIST_PAGES, whose_job
from .page_guides import GUIDES, guide_for
from .pages import WAGES, list_entry, outsourcing_path, purchase_path, resolve_page, task_path, visible_tasks
from .prompts import as_material
from .records import Record

MAX_ROWS = 30
MAX_LINES = 200  # 指明了单号时列一张单的明细：少一行就会答错“这张单用哪些料”。真实的单最多见过 128 行
MAX_SUPPLIERS = 15
READ_SIZE = 5000  # 和仓库看板一样整表读出再筛：现有查询的关键词不认颜色，也不支持多个词
CLOSED = {ProductionTaskStatus.COMPLETED, ProductionTaskStatus.CANCELLED}


@dataclass
class Found:
    data: Any
    total: int | None = None
    truncated: bool = False
    warnings: tuple[str, ...] = ()
    links: dict[str, str] = field(default_factory=dict)  # 单号 → 页面地址，只给页面用，不给模型
    records: tuple[Record, ...] = ()  # 查到的采购单、外发单、工作，回答里说到的放按钮，也不给模型
    action: dict | None = None  # 要页面打开的地址


_every_row: ContextVar[int | None] = ContextVar("assistant_every_row", default=None)


@contextmanager
def full_rows(limit: int):
    """导出时用：不按给模型看的行数截断，最多 ``limit`` 行。"""
    token = _every_row.set(limit)
    try:
        yield
    finally:
        _every_row.reset(token)


def _page(rows: list, *, warnings=(), total: int | None = None, links=None, records=(), limit: int | None = None, **extra) -> Found:
    total, limit = len(rows) if total is None else total, _every_row.get() or limit or MAX_ROWS
    data = {**extra, "rows": rows[:limit]} if extra else rows[:limit]
    return Found(data, total, total > limit, tuple(warnings), links or {}, tuple(records))


def _own_number(args, **numbers) -> dict:
    """ERP 自己编的号和客户的订单号：他点名要才给模型，给了它就会写进回答。"""
    return numbers if args.get("with_numbers") else {}


def _lines(rows: list[dict], **options) -> Found:
    """指明单号后的明细：一张单常有上百行，每行都一样的内容（单号、交期等）只写一次，省下的字数用来列全。"""
    if len(rows) < 5 or _every_row.get():
        return _page(rows, limit=MAX_LINES, **options)
    shared = {key: value for key, value in rows[0].items() if all(row.get(key) == value for row in rows)}
    rows = [{key: value for key, value in row.items() if key not in shared} for row in rows]
    return _page(rows, limit=MAX_LINES, same_in_every_row=shared, **options)


def _spec(text: str) -> str:
    """规格里的乘号写法不一：25×25、25x25、25*25 算一样。"""
    return re.sub(r"(?<=\d)\s*[×xX＊]\s*(?=\d)", "*", text)


def _words(text: str) -> list[str]:
    return [word.lower() for word in _spec(text or "").replace("，", " ").replace(",", " ").split()]


MADE_OF = ("不锈钢", "碳钢", "铁", "铝", "铜", "钢")


def _has_words(words: list[str], *values) -> bool:
    haystack = _spec(" ".join(str(value) for value in values if value)).lower()
    return all(word in haystack or _with_material(word, haystack) for word in words)


def _with_material(word: str, haystack: str) -> bool:
    """“铁圆管、方铁管”：名称是圆管、方管，材质另有一栏是铁。拆开两边都对上才算。"""
    return any(made in word and made in haystack and (rest := word.replace(made, "", 1)) and rest in haystack for made in MADE_OF)


def category_words(key: str | None) -> str:
    """料的分类怎么叫：说“管材、五金”也要找得到圆管和螺丝。"""
    label, aliases = RAW_SECTIONS.get("TUBE" if key == "PROFILE" else key or "", ("", ()))
    return " ".join((label, *aliases))


def _numbers(args) -> list[str]:
    return list(dict.fromkeys(number.strip().upper() for number in args.get("task_numbers") or [] if number.strip()))


def _number_matches(wanted: list[str], number: str) -> bool:
    """HT26001 也命中它的分单 HT26001-2；反过来不行。"""
    return not wanted or any(number == item or number.startswith(item + "-") for item in wanted)


def _explain_missing(wanted: list[str], rows, tasks, nothing: str) -> list[str]:
    """给了单号却没有结果时，分清是单号不对、单子已结束，还是真的没有。否则模型会把打错的单号答成“不缺料”。"""
    found = [row["task_number"] for row in rows if row.get("task_number")]
    result = []
    for item in wanted:
        if any(_number_matches([item], number) for number in found):
            continue
        matched = list(tasks.filter(Q(task_number=item) | Q(task_number__startswith=item + "-")).values_list("status", flat=True))
        if not matched:
            result.append(f"没有查到生产任务 {item}，可能单号不对，或本人看不到。不能据此说它没有问题。")
        elif all(status in CLOSED for status in matched):
            result.append(f"{item} 已经完成或取消。{nothing}")
        else:
            result.append(f"{item} {nothing}")
    return result


def missing_tasks(args, found, tasks, nothing: str) -> list[str]:
    """给了单号的，写明哪些单号没有结果、为什么；流程用。``found`` 是查到了内容的单号，查到了就不能再说查不到。"""
    return _explain_missing(_numbers(args), [{"task_number": number} for number in found], tasks, nothing)


PAUSED = "暂停中"
MOST_PAUSED = 10  # 提醒里最多写几张单号，其余看每一行


def paused_among(numbers) -> list[str]:
    """这些生产任务单里现在暂停的。暂停的先不用买，也不用催；固定流程和待办也用它。"""
    return sorted(ProductionTask.objects.filter(task_number__in=[number for number in set(numbers) if number], status=ProductionTaskStatus.PAUSED).values_list("task_number", flat=True))


def _mark_paused(rows: list[dict]) -> list[str]:
    """暂停的单每一行都写明，再给一句提醒，说清一共几张、其中几张暂停：固定流程不算暂停的单，两边的数会不一样。没有暂停的，什么都不加。"""
    numbers = {row["task_number"] for row in rows if row["task_number"]}
    paused = paused_among(numbers)
    if not paused:
        return []
    for row in rows:
        if row["task_number"] in paused:
            row["task_status"] = PAUSED
    names, lines = "、".join(paused[:MOST_PAUSED]) + (" 等" if len(paused) > MOST_PAUSED else ""), sum("task_status" in row for row in rows)
    if len(paused) == len(numbers):
        return [f"{names} 现在{PAUSED}：先不用买料，也不用催。要告诉他这张单是暂停的。" if len(paused) == 1 else f"这 {len(paused)} 张单现在都{PAUSED}：{names}。先不用买料，也不用催，要告诉他。"]
    return [f"这里一共 {len(numbers)} 张生产任务单，其中 {len(paused)} 张{PAUSED}：{names}" + (f"，占 {lines} 行" if len(rows) > len(numbers) else "")
            + "。条数和合计里也有暂停的。暂停的先不用买料，也不用催：说清一共几张、其中几张暂停，和要办的分开说。"]


def _overdue(day, today: date, done=False) -> int:
    if not day or done:
        return 0
    day = date.fromisoformat(day) if isinstance(day, str) else day
    return max((today - day).days, 0)


def _quantity(value) -> Decimal | None:
    return None if value is None else Decimal(value)


def _section(actor, name, params=None):
    data, notes, _ = read_section(actor, name, params or {})
    return data, tuple(dict.fromkeys(notes))


# ── 生产任务 ──


def find_tasks(actor, args) -> Found:
    today = timezone.localdate()
    tasks = visible_tasks(actor)
    for word in _words(args.get("keyword", "")):
        tasks = tasks.filter(
            Q(task_number__icontains=word) | Q(order_number__icontains=word)
            | Q(customer_account__short_name__icontains=word) | Q(customer_account__account_name__icontains=word)
            | Q(customer_account__english_name__icontains=word) | Q(products__product_name_snapshot__icontains=word)
            | Q(products__customer_product_name_snapshot__icontains=word) | Q(products__color_name_snapshot__icontains=word)
            | Q(products__item_number_snapshot__icontains=word))
    status = args.get("status", "ALL")
    if status == "OPEN":
        tasks = tasks.exclude(status__in=CLOSED)
    elif status != "ALL":
        tasks = tasks.filter(status=status)
    if args.get("due_from"):
        tasks = tasks.filter(delivery_date__gte=args["due_from"])
    if args.get("due_to"):
        tasks = tasks.filter(delivery_date__lte=args["due_to"])
    ids = tasks.order_by().values("pk").distinct()
    tasks = type(tasks)(tasks.model).filter(pk__in=ids).order_by("delivery_date", "task_number", "pk")
    found = list(tasks.select_related("customer_account", "planner").prefetch_related("products__unit")[:_every_row.get() or MAX_ROWS])
    rows = [{
        "task_number": task.task_number, **_own_number(args, order_number=task.order_number), "status": task.get_status_display(),
        **({"paused_because": as_material(task.status_reason)} if task.status == ProductionTaskStatus.PAUSED and task.status_reason else {}),
        "customer": (task.customer_account.short_name or task.customer_account.account_name) if task.customer_account_id else None,
        "delivery_date": task.delivery_date, "overdue_days": _overdue(task.delivery_date, today, task.status in CLOSED),
        "planner": task.planner.display_name if task.planner_id else None,
        "products": [{"name": line.product_name_snapshot, "color": line.color_name_snapshot, "quantity": line.quantity,
                      "unit": line.unit.unit_name if line.unit_id else None} for line in task.products.all()],
    } for task in found]
    return _page(rows, total=tasks.count(), links={task.task_number: task_path(task.pk) for task in found})


def production_overview(actor, args) -> Found:
    data, notes = _section(actor, "overview")
    return Found(data, warnings=notes)


def delivery_risks(actor, args) -> Found:
    params = {"days": args["days"]} if "days" in args else {}
    data, notes = _section(actor, "delivery-risks", params)
    rows = (data or {}).get("items")
    if rows is None:
        return Found(None, warnings=notes or ("交期风险暂时判断不了。",))
    for row in rows:
        row["progress"] = (row.get("progress") or {}).get("label")
        row["products"] = [" ".join(filter(None, (product["name"], product["color"]))) for product in row["products"]]
    return _page(rows, warnings=notes, days_ahead=data["days"],
                 links={row["task_number"]: task_path(row["task_id"]) for row in rows})


def _operations(product) -> None:
    for step in product.get("operations") or []:
        progress = step.pop("progress", None) or {}
        step["progress"] = progress.get("label")
        for order in step.get("orders") or []:
            order.pop("id", None)
            order.pop("number", None)


def _step_text(step) -> str:
    orders = "、".join(f"外发{order['status']}" for order in step.get("orders") or [])
    return f"{step['craft']} {orders or step['progress'] or '进度不明'}"


def _with_parts(actor, wanted: list[str]) -> list[str]:
    """大单号换成它的几张分单；别的查询按开头对，这里要一张张查。"""
    known = list(visible_tasks(actor).filter(reduce(or_, (Q(task_number=item) | Q(task_number__startswith=item + "-") for item in wanted))).order_by("task_number").values_list("task_number", flat=True))
    return list(dict.fromkeys(number for item in wanted for number in ([item] if item in known else [one for one in known if _number_matches([item], one)] or [item])))


def production_progress(actor, args) -> Found:
    wanted = _numbers(args)
    wanted = _with_parts(actor, wanted) if wanted else []
    warnings: list[str] = []
    if wanted:
        rows = []
        for number in wanted:
            try:
                row, notes = _section(actor, "task-detail", {"task_number": number})
            except Http404:
                warnings.append(f"没有查到生产任务 {number}，可能单号不对，或本人看不到。")
                continue
            rows.append(row)
            warnings.extend(notes)
    else:
        rows, notes = _section(actor, "production-progress")
        warnings.extend(notes)
    today = timezone.localdate()
    links, more = {row["task_number"]: task_path(row["id"]) for row in rows}, _outsourcing_list(actor)
    records = [Record("外发单", outsourcing_path(order["id"]), row["task_number"], step["craft"], more=more) for row in rows
               for product in row["products"] for step in product.get("operations") or [] for order in step.get("orders") or []]
    for row in rows:
        row["overdue_days"] = _overdue(row["delivery_date"], today, row["status"] in {"已完成", "已取消"})
        for product in row["products"]:
            _operations(product)
            steps = product.get("operations")
            # 生产单自己的计划开工、完工日不等于排产，要写明，否则会被当成已经排了。None 是没有看排产的权限。
            product["scheduled"] = "本人没有看排产的权限" if steps is None else "已排产" if steps else "没有排产"
            if not wanted:
                product["operations"] = "；".join(_step_text(step) for step in steps or []) or None
    return _page(rows, warnings=dict.fromkeys(warnings), links=links, records=records)


def material_shortages(actor, args) -> Found:
    wanted, words = _numbers(args), _words(args.get("keyword", ""))
    data, notes = _section(actor, "material-shortages", {"task_numbers": wanted})
    gaps = data["shortages"]
    if gaps is None:
        return Found(None, warnings=notes or ("缺料暂时查不了。",))
    rows = [row for row in gaps["items"] if _has_words(words, row["material"])]
    totals = defaultdict(Decimal)
    for row in rows:
        totals[row["material"], row["unit"]] += row["quantity"]
    ranked = sorted(totals.items(), key=lambda item: -item[1])
    if wanted:
        notes = [*notes, *_explain_missing(wanted, rows, visible_tasks(actor), "没有查到能核算的缺料。")]
    return _page(rows, warnings=[*_mark_paused(rows), *notes], links={row["task_number"]: task_path(row["task_id"]) for row in rows},
                 affected_tasks=len({row["task_number"] for row in rows}),
                 by_material=[{"material": name, "unit": unit, "quantity": total} for (name, unit), total in ranked[:MAX_ROWS]],
                 arriving_today=data["arriving_today"], arriving_tomorrow=data["arriving_tomorrow"])


# ── 外发、人员 ──


def _by_unit(values) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for value in values or []:
        try:
            totals[value["unit"]] += Decimal(str(value["quantity"]))
        except (InvalidOperation, TypeError, KeyError):
            continue
    return totals


def _outsourcing_list(actor) -> tuple[str, str] | None:
    return list_entry(actor, "委外加工") or list_entry(actor, "委外管理")


def outside(actor, args) -> tuple[list[tuple[dict, dict]], dict | None, tuple[str, ...]]:
    """还没回齐的外发单：[（原始的一行，给模型看的一行）]、全部的条数、查不全的原因。最急的在前；流程也用它。"""
    today = timezone.localdate()
    data, notes = _section(actor, "outsourcing-status")
    if data is None:
        return [], None, notes or ("外发暂时查不了。",)
    wanted, words, group = _numbers(args), _words(args.get("factory", "")), args.get("due", "ALL")
    found = []
    for order in sorted(data["orders"], key=lambda order: (-_overdue(order["due"], today), str(order["due"] or "9999"), order["number"])):
        if not _number_matches(wanted, order["task_number"] or "") or not _has_words(words, *order["factories"]):
            continue
        overdue = _overdue(order["due"], today)
        if (group == "OVERDUE" and not overdue) or (group == "TODAY" and order["due_group"] != "due_today"):
            continue
        sent, back = _by_unit(order["dispatched"]), _by_unit(order["returned"])
        found.append((order, {
            **_own_number(args, order_number=order["number"]), "task_number": order["task_number"], "status": order["status"],
            "factories": order["factories"], "craft": order["craft"], "color": order["color"], "due_date": order["due"],
            "overdue_days": overdue, "dispatched": order["dispatched"], "returned": order["returned"],
            "not_returned": [{"unit": unit, "quantity": max(total - back.get(unit, Decimal(0)), Decimal(0))}
                             for unit, total in sent.items()],
        }))
    return found, {"all_outside": data["outside"], "all_overdue": data["overdue"], "all_due_today": data["due_today"]}, notes


def outside_record(order: dict, more) -> Record:
    return Record("外发单", outsourcing_path(order["id"]), order["task_number"] or "", order["craft"], "、".join(order["factories"]), order["due"] or "", more)


def outsourcing_status(actor, args) -> Found:
    found, counts, notes = outside(actor, args)
    if counts is None:
        return Found(None, warnings=notes)
    rows, more = [row for _, row in found], _outsourcing_list(actor)
    return _page(rows, warnings=(*_mark_paused(rows), *notes, *_explain_missing(
        _numbers(args), rows, visible_tasks(actor), "没有还没回齐的外发单，也可能还没有外发。")),
        links={order["number"]: outsourcing_path(order["id"]) for order, _ in found}, records=[outside_record(order, more) for order, _ in found], **counts)


def workforce_today(actor, args) -> Found:
    if not actor.user.has_perm("workshop_reporting.view_workreport"):
        # 现有查询按报工的车间范围数人，没有报工权限时会数成 0 人，不能照报。
        return Found(None, warnings=("到岗人数要按报工的车间范围统计，本人没有报工权限，这里算不出来。可以打开“考勤月表”看。",))
    data, notes = _section(actor, "workforce-today")
    return Found(data, warnings=notes)


# ── 库存 ──


def find_stock(actor, args) -> Found:
    if not can_read_stock(actor):
        raise PermissionDenied("本人没有查看库存的权限。")
    words, kind, legacy = _words(args["keyword"]), args.get("kind", "ALL"), not public_flow_enabled()
    rows, warnings, total_read = [], [], 0
    if kind in ("ALL", "RAW"):
        count, raw = public_raw_inventory_page(page=1, page_size=READ_SIZE, legacy=legacy)
        total_read = max(total_read, count)
        rows += [{
            "kind": "原料", "name": row["raw_material__material_name"], "specification": row["raw_material__specification"],
            "material": row["raw_material__material"],
            "color": row["raw_material__color__color_name"] or row["raw_material__color_snapshot"],
            "category": row["raw_material__category__category_name"], "quantity": row["inventory_quantity"],
            "unit": row["unit__unit_name"], "bar_length_m": row["raw_bar_length_m"], "meters": row["meter_quantity"],
            "weight_kg": row.get("weight_quantity"), "warehouse": row["zone__warehouse__warehouse_name"],
            "zone": row["zone__zone_name"], "last_inbound": row["latest_inbound_time"],
        } for row in raw]
    if kind in ("ALL", "SEMI"):
        page = public_semi_inventory_page(page=1, page_size=READ_SIZE, legacy=legacy)
        total_read = max(total_read, page["count"])
        rows += [{
            "kind": "半成品", "name": row["part_name"], "specification": row["specification"], "material": row["material"],
            "color": row["color"], "category": row["category"], "stage": row["processing_status_label"],
            "quantity": row["inventory_quantity"], "unit": row["unit"], "warehouse": row["warehouse_name"],
            "zone": row["zone_name"], "last_inbound": row["latest_inbound_time"],
        } for row in page["results"]]
    if total_read > READ_SIZE:
        warnings.append("库存条目太多，没有全部读完，结果可能不全。")

    def matching(wanted):
        return [row for row in rows if _has_words(wanted, row["name"], row["specification"], row["material"], row["color"],
                                                  row["category"], row.get("stage"))]

    found, shorter = matching(words), [_without_length(word) for word in words]
    if not found and shorter != words:
        found = matching(shorter)
        if found:
            warnings.append(f"整串规格没有对上。管材规格的最后一段是长度，BOM 写下料长度，库存是原管长度，所以按 {' '.join(shorter)} 查的。")
    if not found:
        warnings.append("没有对上的库存。先只用名称，或名称加颜色再查一次；还是没有，才能说没有库存。")
    rows = found
    totals = defaultdict(Decimal)
    for row in rows:
        totals[row["kind"], row["unit"]] += row["quantity"] or 0
    rows.sort(key=lambda row: (row["kind"], str(row["name"]), str(row["specification"]), str(row["warehouse"])))
    return _page(rows, warnings=warnings,
                 total_by_unit=[{"kind": k, "unit": unit, "quantity": total} for (k, unit), total in sorted(totals.items())])


def _without_length(word: str) -> str:
    """25*25*1.2*700 → 25*25*1.2；20*1.0*590 → 20*1.0。"""
    return word.rsplit("*", 1)[0] if re.fullmatch(r"\d+(?:\.\d+)?(?:\*\d+(?:\.\d+)?){2,}", word) else word


# ── 采购 ──


def purchase_scopes(actor) -> dict:
    """和“采购跟踪”页同一个范围，也必须带上页面身份。"""
    from apps.procurement.api.tracking_views import PurchaseTrackingViewSet

    with source_context(actor, PurchaseTrackingViewSet):
        return tracking_task_scopes(actor, "ALL")


def can_read_purchases(actor) -> bool:
    try:
        purchase_scopes(actor)
    except PermissionDenied:
        return False
    return True


def arrivals(actor, args) -> tuple[list[tuple[dict, dict]], list]:
    """采购到货：[（页面用的原始一行，给模型看的一行）]，最早该到的在前；另给看得到的生产任务。流程也用它。"""
    today = timezone.localdate()
    wanted, words, supplier = _numbers(args), _words(args.get("keyword", "")), _words(args.get("supplier", ""))
    status, start, end = args.get("status", "OPEN"), args.get("due_from"), args.get("due_to")
    found, scopes = [], {scope: list(tasks) for scope, tasks in purchase_scopes(actor).items()}
    for scope, tasks in scopes.items():
        for row in arrival_rows(task_ids=tasks, today=today, purchase_scope=scope, include_history=status == "ALL"):
            if not (_number_matches(wanted, row["task_number"]) and _has_words(supplier, row["supplier_name"])
                    and _has_words(words, row["material_name"], row["material"], row["specification"], row["raw_material"])):
                continue
            waiting = row["unreceived_quantity"]
            done = waiting is not None and Decimal(waiting) <= 0
            overdue = _overdue(row["delivery_date"], today, done)
            if (status == "OPEN" and done) or (status == "OVERDUE" and not overdue):
                continue
            if (start or end) and not row["delivery_date"]:
                continue
            if (start and row["delivery_date"] < start) or (end and row["delivery_date"] > end):
                continue
            found.append((row, {
                **_own_number(args, purchase_order=row["purchase_order_no"]), "task_number": row["task_number"], "product": row["product_name"],
                "material": row["material_name"], "specification": row["specification"], "supplier": row["supplier_name"],
                "unit": row["unit"], "ordered": _quantity(row["ordered_quantity"]), "received": _quantity(row["received_quantity"]),
                "not_received": _quantity(waiting), "waiting_quality_check": row["pending_quality_quantity"],
                "due_date": row["delivery_date"], "overdue_days": overdue,
                "notes": row["verification_notes"] or None,
            }))
    found.sort(key=lambda pair: (pair[1]["due_date"] or "9999-12-31", pair[1]["task_number"], pair[1]["material"] or ""))
    return found, [pk for tasks in scopes.values() for pk in tasks]


def arrival_record(row: dict, more) -> Record:
    return Record("采购单", purchase_path(row["purchase_order_id"]), row["task_number"] or "", row["material_name"] or "", row["supplier_name"] or "", row["delivery_date"] or "", more)


def purchase_arrivals(actor, args) -> Found:
    found, scope_ids = arrivals(actor, args)
    rows, wanted, more = [row for _, row in found], _numbers(args), list_entry(actor, "采购跟踪")
    links = {number: path for row, _ in found for number, path in (
        (row["purchase_order_no"], purchase_path(row["purchase_order_id"])), (row["task_number"], task_path(row["production_task_id"])))}
    nothing = "没有查到采购单。" if args.get("status") == "ALL" else "没有还没到的采购；可能都到了，也可能还没下采购单，要分清请用 ALL 再查。"
    warnings = _mark_paused(rows) + (_explain_missing(wanted, rows, ProductionTask.objects.filter(pk__in=scope_ids), nothing) if wanted else [])
    known = [row for row in rows if None not in (row["ordered"], row["received"], row["not_received"])]
    if len(known) < len(rows):
        warnings.append(f"有 {len(rows) - len(known)} 行的数量核对不出来，没有算进合计。")
    suppliers = _by_supplier(rows)
    if len(suppliers) > MAX_SUPPLIERS:
        warnings.append(f"一共 {len(suppliers)} 家供应商，只列出前 {MAX_SUPPLIERS} 家。")
    return _page(rows, warnings=warnings, links=links, records=[arrival_record(row, more) for row, _ in found], overdue_lines=sum(1 for row in rows if row["overdue_days"]),
                 total_by_unit=_total_by_unit(known, "ordered", "received", "not_received"), by_supplier=suppliers[:MAX_SUPPLIERS])


def _total_by_unit(rows, *fields) -> list[dict]:
    totals = defaultdict(lambda: dict.fromkeys(fields, Decimal(0)))
    for row in rows:
        for name in fields:
            totals[row["unit"] or "单位不明"][name] += row[name]
    return [{"unit": unit, **values} for unit, values in sorted(totals.items())]


def _by_supplier(rows) -> list[dict]:
    """每家还有几行、其中几行超期，超期多的在前。"""
    found = defaultdict(lambda: [0, 0])
    for row in rows:
        found[row["supplier"] or "没有写供应商"][0] += 1
        found[row["supplier"] or "没有写供应商"][1] += bool(row["overdue_days"])
    return [{"supplier": name, "lines": lines, "overdue_lines": overdue}
            for name, (lines, overdue) in sorted(found.items(), key=lambda item: (-item[1][1], -item[1][0], item[0]))]


NEEDS_NOTE = "这里是要买的减去已经下单的，没有扣掉仓库现有库存。够不够用要再查库存。"
BOUGHT_NOTE = "已经买够的单不在这里：他还问已经下单多少、一共买了多少的，再用 purchase_arrivals 查，不能只拿这里的数答。"


def not_buying(rows) -> dict[str, str]:
    """采购单里标了“不买”的行（有库存、客供、线下已买）：{行的编号: 原因}。采购单页面不算它们没下单，这里也不能算。"""
    marks = {}
    for line in PurchaseGroupLine.objects.filter(purchase_group_id__in={row["purchase_group_id"] for row in rows} - {None}).exclude(skip_reason=""):
        inside = [item.get("bom_line_id") for item in (line.source_snapshot or {}).get("source_contributions", [])]
        for pk in (line.pk, line.source_bom_line_id_snapshot, *inside):
            marks[str(line.purchase_group_id), str(pk)] = line.get_skip_reason_display()
    return {row["row_key"]: mark for row in rows if (mark := marks.get((str(row["purchase_group_id"]), row["row_key"].rsplit(":", 1)[-1])))}


def needs(actor, args) -> tuple[list[dict], dict[str, str], list]:
    """还没下单的料，口径同“采购跟踪”页的采购缺料；已经完成的采购单、标了“不买”的料不算，和采购单页面一致。最急的在前；流程也用它。"""
    wanted, words = _numbers(args), _words(args.get("keyword", ""))
    rows, links, scope_ids = [], {}, []
    for scope, tasks in purchase_scopes(actor).items():
        tasks = list(tasks)
        scope_ids += tasks
        found = coverage_rows(task_ids=tasks, purchase_scope=scope)
        skipped = not_buying(found)
        for row in found:
            if (row["row_key"] in skipped or not coverage_is_incomplete(row) or row["group_status"] == "人工完成需求" or not _number_matches(wanted, row["task_number"])
                    or not _has_words(words, row["material_name"], row["material"], row["raw_material"], row["specification"],
                                      category_words(row["material_category_key"]))):
                continue
            left, bought = _quantity(row["remaining_quantity"]), _quantity(row["purchased_quantity"])
            links[row["task_number"]] = task_path(row["production_task_id"])
            rows.append({
                "task_number": row["task_number"], "product": row["product_name"], "material": row["material_name"],
                "raw_material": row["raw_material"] if row["raw_material"] != row["material_name"] else None,
                "specification": row["specification"], "unit": row["unit"], "required": _quantity(row["required_quantity"]),
                "ordered": bought, "not_ordered": left,
                "status": "待核对" if left is None else "下了一部分" if bought else "还没下单",
                "check_why": "；".join(row["verification_notes"]) or None, "needed_by": row["material_inbound_date"],
                "buy_before": row["latest_purchase_date"] or (row["bom_purchase_due_at"] or "")[:10] or None,
                "delivery_date": row["order_delivery_date"],
            })
    rows.sort(key=lambda row: (row["buy_before"] or "9999-12-31", row["delivery_date"] or "9999-12-31", row["task_number"], row["material"]))
    return rows, links, scope_ids


def purchase_needs(actor, args) -> Found:
    today, wanted, words = timezone.localdate(), _numbers(args), _words(args.get("keyword", ""))
    rows, links, scope_ids = needs(actor, args)
    warnings = [NEEDS_NOTE, *([BOUGHT_NOTE] if words else [])] if rows else []
    if wanted:
        warnings = [*_explain_missing(wanted, rows, ProductionTask.objects.filter(pk__in=scope_ids), "没有还没下单的料。"), *warnings]
    if not wanted and not words:
        rows = _needs_by_task(rows, today)
        return _page(rows, warnings=[*_mark_paused(rows), *warnings], links=links, limit=MAX_LINES)
    warnings = [*_mark_paused(rows), *warnings]
    known = [row for row in rows if row["not_ordered"] is not None]
    return (_lines if wanted else _page)(rows, warnings=warnings, links=links, total_by_unit=_total_by_unit(known, "not_ordered"))


def _needs_by_task(rows, today) -> list[dict]:
    """全厂常有上千行，先按单给几种料，要细看再给单号查。"""
    tasks = {}
    for row in rows:
        task = tasks.setdefault(row["task_number"], {
            "task_number": row["task_number"], "delivery_date": row["delivery_date"], "materials": 0, "to_check": 0,
            "buy_before": row["buy_before"], "buy_overdue_days": _overdue(row["buy_before"], today)})
        task["to_check" if row["not_ordered"] is None else "materials"] += 1
    return list(tasks.values())


# ── BOM ──


def can_read_boms(actor) -> bool:
    from apps.boms.api.views import BomViewSet

    with source_context(actor, BomViewSet) as view:
        return BusinessActionPermission().has_permission(actor, view)


def visible_boms(actor):
    """和 BOM 页同一个范围，也必须带上页面身份。"""
    from apps.boms.api.views import BomViewSet

    with source_context(actor, BomViewSet):
        return accessible_boms(actor, permission="boms.view_bom")


def bom_lines(actor, args) -> Found:
    if not can_read_boms(actor):
        raise PermissionDenied("本人没有查看 BOM 的权限。")
    wanted, words = _numbers(args), _words(args.get("keyword", ""))
    if not wanted and not words:
        return Found(None, warnings=("请给生产任务单号，或给材料、部件名称。",))
    boms = visible_boms(actor)
    if wanted:
        match = Q()
        for number in wanted:
            match |= Q(production_task__task_number=number) | Q(production_task__task_number__startswith=number + "-")
        boms = boms.filter(match)
    # 同一产品只看最新版。
    latest = {}
    for bom in order_by_task_number(boms.select_related("production_task"), descending=False):
        latest.setdefault(bom.product_line_id, bom)
    lines = BomLine.objects.filter(section__bom__in=[bom.pk for bom in latest.values()])
    for word in words:
        lines = lines.filter(Q(part_name__icontains=word) | Q(material__icontains=word) | Q(raw_material__icontains=word)
                             | Q(specification__icontains=word) | Q(category__icontains=word) | Q(section__title__icontains=word)
                             | Q(material_selection_snapshot__display_name__icontains=word))
    by_id = {bom.pk: bom for bom in latest.values()}
    order = {pk: index for index, pk in enumerate(by_id)}
    found = sorted(lines.select_related("section"),
                   key=lambda line: (order[line.section.bom_id], line.section.line_number, line.line_number))
    rows = []
    for line in found:
        bom = by_id[line.section.bom_id]
        rows.append({
            "task_number": bom.production_task.task_number, "product": bom.product_name_snapshot,
            "color": bom.product_color_name_snapshot, "bom_status": bom.get_status_display(), "section": line.section.title,
            "part": line.part_name, "material": line.material or line.raw_material, "specification": line.specification,
            "per_product": line.unit_consumption, "total": line.total_consumption, "unit": line.unit,
        })
    tasks = list(dict.fromkeys(bom.production_task.task_number for bom in latest.values()))
    warnings = [f"没有查到 {number} 的 BOM。" for number in wanted if not any(_number_matches([number], task) for task in tasks)]
    pending = sorted({bom.production_task.task_number for bom in latest.values() if bom.status != BomStatus.VERIFIED}) if wanted else []
    if pending:
        warnings.append(f"{'、'.join(pending)} 的 BOM 还没有确认，用量可能会改。")
    used = list(dict.fromkeys(row["task_number"] for row in rows))
    return (_lines if wanted else _page)(
        rows, warnings=warnings, links={bom.production_task.task_number: task_path(bom.production_task_id) for bom in latest.values()},
        used_by_tasks=used[:MAX_ROWS], used_by_task_count=len(used))


# ── 上传的文件 ──


def read_file(actor, args) -> Found:
    from . import files

    file = next((item for item in actor.files if item.number == args["file"]), None)
    if file is None or file.send_original:
        raise ValidationError("没有这个附件，或者它是 PDF、图片，不能按行读。" if actor.files else "他没有上传文件。请他点输入框旁边的“选文件”。")
    if not AssistantFile.objects.filter(pk=file.pk, employee=actor.employee, tested_by_id=actor.tester_id, expires_at__gt=timezone.now()).exists():
        raise ValidationError("这个文件已经过期或删除，请他重新上传。")
    file = files.prepare(file)
    if file.state != FileState.READY:
        raise ValidationError(file.error)
    return Found(files.read_rows(file, sheet=args.get("sheet"), from_row=args.get("from_row", 1), find=args.get("find", ""), total=args.get("sum", "")))


# ── 带路、翻查历史 ──


def _approval(actor, page: str, number: str) -> dict:
    """打开某张单的工价时，顺带说各到哪一步了：问“批了没有”的，不用他自己去页面上看。"""
    from . import wage_tools

    now = wage_tools.standing(actor, number) if page == WAGES and number else ""
    return {"approval_now": f"{number} 的工价：{now}"} if now else {}


def open_page(actor, args) -> Found:
    try:
        return _open_page(actor, args)
    except PermissionDenied as refused:
        guide, page = GUIDES.get(args.get("guide", "")), LIST_PAGES.get(args["page"])
        who = whose_job(guide.permissions or guide.any_of if guide else page.permissions if page else ())
        if not who or "由仓库办" in str(refused.detail):
            raise
        what = f"“{args['guide']}”" if guide else f"“{args['page']}”这一页的事"
        raise PermissionDenied(f"{refused.detail}{what}平时是{who}在办。不是他岗位上的事，就说这件事归{who}办、请那边去办，不要劝他找管理员开权限。") from refused


def _open_page(actor, args) -> Found:
    page, search, now = args["page"], args.get("search", ""), bool(args.get("now"))
    done = "已经替他打开" if now else "已经在回答下面放了打开按钮"
    if not args.get("guide"):
        number = args.get("number", "")
        title, path = resolve_page(actor, page, number=number, search=search, status=args.get("status", ""))
        return Found({"page": title, "done": done, **_approval(actor, page, (search or number).strip().upper())}, action={"title": title, "path": path, "now": now})
    title, path = resolve_page(actor, page)
    guide = guide_for(actor, page, args["guide"])
    if guide is None:
        return Found({"page": title, "done": f"{done}。他能看这一页，但没有“{args['guide']}”的权限，要告诉他"}, action={"title": title, "path": path, "now": now})
    # 单号填进选单窗口，不拿去筛页面上的列表
    keyword = (search or args.get("number", "")).strip()
    if keyword and guide.finished(actor, keyword.upper()):
        title, path = resolve_page(actor, page, search=keyword)
        return Found({"page": title, "done": f"{done}。{keyword} 的这件事已经办过了（{args['guide']}），不用再办，列出来的就是，要告诉他"}, action={"title": title, "path": path, "now": now})
    how = "弹出窗口让他选一张单，选好后一步步带着填" if guide.picks else "一步步带着他填"
    return Found({"page": title, "done": f"{done}，页面会{how}" if now else f"{done}，他点了以后页面会{how}"},
                 action={"title": title, "path": path, "now": now, "guide": {"name": args["guide"], "key": guide.key, "keyword": keyword}})


def search_history(actor, args) -> Found:
    """只翻本人的对话；管理员切换身份测试时只翻自己的测试对话。"""
    turns = Turn.objects.filter(conversation__employee=actor.employee, conversation__tested_by_id=actor.tester_id,
                                status=TurnStatus.DONE).order_by("-created_at")
    for word in _words(args["keyword"]):
        turns = turns.filter(Q(question__icontains=word) | Q(answer__icontains=word))
    rows = [{"asked_at": turn.created_at, "question": as_material(turn.question[:200]), "answer": as_material(turn.answer[:400])} for turn in turns[:10]]
    total = turns.count()
    if not rows:  # “昨天问的那种”多半就在这次对话里，隔了一天还是同一个对话
        return Found({"rows": [], "note": "没有翻到。先看这次对话前面说过的，他说“昨天、上次”的多半就在上面；上面也没有，再请他说是哪一个。"}, total=0)
    return Found(rows, total=total, truncated=total > len(rows), warnings=("这是以前的回答，里面的数字可能已经变了，要用请重新查。",) if rows else ())
