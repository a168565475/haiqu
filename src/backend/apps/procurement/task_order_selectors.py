"""采购单列表和采购页的读取。列表条数、页签数字和菜单角标都从 task_order_tabs 来，口径只有一份。"""
from collections import defaultdict
from datetime import datetime, time
from decimal import Decimal

from django.db.models import Count, Exists, F, OuterRef, Q, Subquery
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.boms.models import Bom, BomLine, BomStatus
from apps.material_catalog.snapshots import material_identity_key
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct

from .group_selectors import purchase_group_progress, purchase_groups_with_context
from .models import (
    PurchaseGroup, PurchaseGroupLine, PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, PurchaseScope, PurchaseTodoStart,
    SupplierPurchaseSheet,
)
from .purchase_scope import is_packaging_snapshot, packaging_bom_lines, standard_order_lines
from .selectors import production_tasks_with_purchase_sources
from .services import NON_PURCHASABLE_BOM_SECTION_TITLES, purchasable_task_statuses
from .task_ordering import ORDERED_STATUSES, blocked_products, fully_ordered, line_block, product_sources, _suggested_bars
from .tracking_selectors import arrival_rows


TABS = ("todo", "ordered", "done")


def _ready_products(task_ids):
    latest = Bom.objects.filter(product_line_id=OuterRef("pk"), archived_at__isnull=True).order_by("-version_number", "-id")
    legacy = PurchaseOrderLine.objects.filter(
        product_line_id_snapshot=OuterRef("pk"), purchase_order__purchase_group__isnull=True,
        purchase_order__source_type="PRODUCTION", purchase_order__archived_at__isnull=True,
    ).exclude(purchase_order__status=PurchaseOrderStatus.RECEIPT_ONLY)
    return ProductionTaskProduct.objects.filter(production_task_id__in=task_ids).annotate(
        latest_bom=Subquery(latest.values("pk")[:1]), latest_status=Subquery(latest.values("status")[:1]),
        latest_quantity=Subquery(latest.values("order_quantity")[:1]), confirmed_at=Subquery(latest.values("confirmed_at")[:1]),
    ).filter(~Exists(legacy), latest_status=BomStatus.VERIFIED, latest_quantity=F("quantity"))


def _purchase_components(bom_ids):
    """已确认 BOM 里要采购的行，按 BOM 分组。只取编号，不算数量。"""
    lines = BomLine.objects.filter(section__bom_id__in=bom_ids).filter(
        Q(raw_values__purchase_required__isnull=True) | ~Q(raw_values__purchase_required=False))
    for title in NON_PURCHASABLE_BOM_SECTION_TITLES:
        lines = lines.exclude(section__title__iregex=rf"^\s*{title}\s*$")
    result = defaultdict(set)
    packaging = packaging_bom_lines(BomLine.objects.filter(pk=OuterRef("pk")))
    for bom_id, line_id, component in lines.filter(~Exists(packaging)).values_list("section__bom_id", "pk", "component_identity"):
        result[bom_id].add((str(line_id), str(component)))
    return result


def _group_states(task_ids):
    """每张采购单：哪些来源行已经在单里，还剩几行没下单。"""
    groups = {group.pk: group for group in PurchaseGroup.objects.filter(
        production_task_id__in=task_ids, purchase_scope=PurchaseScope.STANDARD, archived_at__isnull=True,
        combined_into_sources__isnull=True).only("pk", "production_task_id", "manual_completed_at", "ordered_offline")}
    ordered = defaultdict(lambda: [Decimal(0), 0])
    for line_id, quantity, bars in PurchaseOrderLine.objects.filter(
            purchase_group_line__purchase_group_id__in=groups, purchase_order__archived_at__isnull=True,
            purchase_order__status__in=ORDERED_STATUSES,
    ).values_list("purchase_group_line_id", "actual_purchase_quantity", "actual_bar_count"):
        ordered[line_id][0] += quantity or 0
        ordered[line_id][1] += bars or 0
    pending, covered = defaultdict(int), defaultdict(set)
    for line in PurchaseGroupLine.objects.filter(purchase_group_id__in=groups).only(
            "pk", "purchase_group_id", "required_quantity", "source_snapshot", "source_bom_line_id_snapshot",
            "skip_reason", "compatibility_issues"):
        snapshot = line.source_snapshot
        if not isinstance(snapshot, dict):
            pending[line.purchase_group_id] += 1
            continue
        rows = [item["source_snapshot"] for item in snapshot.get("source_contributions", [])]
        rows += snapshot.get("external_source_snapshots", [])
        # 早期单款需求没存部件编号，只能按 BOM 行编号认。
        covered[line.purchase_group_id].update(row.get("component_identity") for row in rows)
        covered[line.purchase_group_id].update(row.get("bom_line_id") for row in rows)
        covered[line.purchase_group_id].add(str(line.source_bom_line_id_snapshot))
        if (line.skip_reason or snapshot.get("purchase_required") is False or is_packaging_snapshot(snapshot)
                or fully_ordered(line.required_quantity, _suggested_bars(snapshot), *ordered[line.pk])):
            continue
        pending[line.purchase_group_id] += 1
    return groups, pending, covered


def _older_task_ids(first_confirmed, grouped):
    start = PurchaseTodoStart.objects.values_list("started_on", flat=True).first()
    if start is None:
        return set()
    cutoff = timezone.make_aware(datetime.combine(start, time.min))
    return {task_id for task_id, confirmed in first_confirmed.items()
            if task_id not in grouped and (confirmed is None or confirmed < cutoff)}


def task_order_tabs(task_ids):
    """三个页签各有哪些任务单。一张任务可以同时在“待下单”和“已下单”里。"""
    task_ids = list(task_ids)
    purchasable = set(ProductionTask.objects.filter(
        pk__in=task_ids, archived_at__isnull=True, status__in=purchasable_task_statuses()).values_list("pk", flat=True))
    products = list(_ready_products(task_ids).values_list("production_task_id", "latest_bom", "confirmed_at"))
    components = _purchase_components([bom_id for _, bom_id, _ in products])
    groups, pending, covered = _group_states(task_ids)
    by_task = {group.production_task_id: group for group in groups.values()}
    counts, confirmed_at = defaultdict(int), {}
    for task_id, bom_id, confirmed in products:
        rows = components.get(bom_id, set())
        group = by_task.get(task_id)
        if group is not None:
            rows = {row for row in rows if covered[group.pk].isdisjoint(row)}
        counts[task_id] += len(rows)
        if confirmed and (task_id not in confirmed_at or confirmed > confirmed_at[task_id]):
            confirmed_at[task_id] = confirmed
        else:
            confirmed_at.setdefault(task_id, confirmed)
    for group in groups.values():
        counts[group.production_task_id] += pending[group.pk]
    todo = {task_id: count for task_id, count in counts.items() if count and task_id in purchasable
            and not (by_task.get(task_id) and by_task[task_id].manual_completed_at)}
    older = _older_task_ids({task_id: confirmed_at.get(task_id) for task_id in todo}, set(by_task))

    waiting = defaultdict(set)
    for row in arrival_rows(task_ids=task_ids):
        if not row["is_history"] and row["unreceived_quantity"] and Decimal(row["unreceived_quantity"]) > 0:
            waiting[row["production_task_id"]].add(row["supplier_name"])
    ordered_tasks = set(standard_order_lines(PurchaseOrderLine.objects.filter(
        purchase_order__production_task_id__in=task_ids, purchase_order__archived_at__isnull=True,
        purchase_order__status__in=ORDERED_STATUSES)).values_list("purchase_order__production_task_id", flat=True))
    ordered = {task_id for task_id in ordered_tasks if waiting.get(str(task_id))}
    offline = {group.production_task_id for group in groups.values() if group.ordered_offline}
    done = {task_id for task_id in ordered_tasks | offline if task_id not in ordered and task_id not in todo}
    return {"todo": todo, "older": older, "ordered": ordered, "done": done, "offline": offline,
            "waiting": waiting, "confirmed_at": confirmed_at, "groups": by_task,
            "pending": {group.production_task_id: pending[group.pk] for group in groups.values()}}


def todo_task_ids(task_ids):
    """菜单角标的数，等于“待下单”页签默认的条数。"""
    tabs = task_order_tabs(task_ids)
    return [task_id for task_id in tabs["todo"] if task_id not in tabs["older"]]


def task_order_rows(tabs, tab, *, include_older=False, search=""):
    ids = set(tabs[tab])
    if tab == "todo" and not include_older:
        ids -= tabs["older"]
    tasks = ProductionTask.objects.filter(pk__in=ids).prefetch_related("products")
    if search:
        suppliers = [task_id for task_id, names in tabs["waiting"].items()
                     if any(search.lower() in name.lower() for name in names)]
        tasks = tasks.filter(Q(task_number__icontains=search) | Q(order_number__icontains=search)
                             | Q(products__product_name_snapshot__icontains=search) | Q(pk__in=suppliers)).distinct()
    order = {pk: tabs["confirmed_at"].get(pk) for pk in ids}
    first = timezone.make_aware(datetime(2000, 1, 1))
    return sorted(tasks, key=lambda task: (order.get(task.pk) or first, task.task_number), reverse=True)


def _supplier_counts(task_ids):
    return dict(PurchaseOrderLine.objects.filter(
        purchase_order__production_task_id__in=task_ids, purchase_order__archived_at__isnull=True,
        purchase_order__status__in=ORDERED_STATUSES, purchase_group_line__purchase_group__purchase_scope=PurchaseScope.STANDARD,
    ).values_list("purchase_order__production_task_id").annotate(total=Count("supplier_id", distinct=True)))


def task_line_counts(tabs, task_ids):
    """待下单几行、有问题几行。还没打开过的任务按打开后会合并成几行来数，和点进去看到的一致。"""
    result = {}
    for task in production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk__in=task_ids)):
        lines = [line for item in product_sources(task) for line in item.lines]
        pending = tabs["pending"].get(task.pk)
        if pending is None:
            pending = len({line.key for line in lines if not line.problem})
        result[task.pk] = (pending, sum(bool(line.problem) for line in lines))
    return result


def present_task_rows(tabs, tab, tasks):
    ids = [task.pk for task in tasks]
    suppliers = _supplier_counts(ids)
    counts = task_line_counts(tabs, ids) if tab == "todo" else {}
    rows = []
    for task in tasks:
        products = list(task.products.all())
        rows.append({
            "production_task_id": task.pk, "task_number": task.task_number, "order_number": task.order_number,
            "delivery_date": task.delivery_date,
            "products": [{"product_name": item.product_name_snapshot, "color_name": item.color_name_snapshot,
                          "quantity": item.quantity} for item in products],
            "pending_line_count": counts.get(task.pk, (0, 0))[0], "problem_line_count": counts.get(task.pk, (0, 0))[1],
            "ordered_supplier_count": suppliers.get(task.pk, 0),
            "waiting_suppliers": sorted(tabs["waiting"].get(str(task.pk), ())),
            "bom_confirmed_at": tabs["confirmed_at"].get(task.pk),
            "is_older": task.pk in tabs["older"], "ordered_offline": task.pk in tabs["offline"],
        })
    return rows


def _material_keys(snapshot):
    """同一个物料（品名加全部属性）的键，和只认品名的键。"""
    catalog_id = snapshot.get("material_catalog_id")
    selected = snapshot.get("material_selection_snapshot") or {}
    if catalog_id:
        try:
            exact = material_identity_key(selected)
        except KeyError:
            exact = None
        return exact, ("catalog", str(catalog_id))
    raw = (snapshot.get("calculation_snapshot") or {}).get("raw_material_id")
    return (f"raw:{raw}", ("raw", str(raw))) if raw else (None, None)


def last_purchases(lines, task_ids):
    """每行带出上次下单的供应商和单价。先找同规格的，没有再找同品名最近一次。"""
    wanted = {line["id"]: _material_keys(line["source_snapshot"]) for line in lines}
    catalogs = {key[1] for _, key in wanted.values() if key and key[0] == "catalog"}
    raws = {key[1] for _, key in wanted.values() if key and key[0] == "raw"}
    if not catalogs and not raws:
        return {}
    history = PurchaseOrderLine.objects.filter(
        Q(material_catalog_id__in=catalogs) | Q(material_catalog__isnull=True, calculation_snapshot__raw_material_id__in=raws),
        purchase_order__archived_at__isnull=True, purchase_order__status__in=ORDERED_STATUSES,
        purchase_order__production_task_id__in=task_ids,
        supplier__archived_at__isnull=True, supplier__is_disabled=False,
    ).order_by("-purchase_order__created_at", "-id").values(
        "material_catalog_id", "material_selection_snapshot", "calculation_snapshot", "supplier_id", "supplier__supplier_name",
        "unit_price", "source_unit_text", "purchase_order__created_at")[:3000]
    exact, similar = {}, {}
    for row in history:
        exact_key, name_key = _material_keys(row)
        if exact_key:
            exact.setdefault((exact_key, row["source_unit_text"]), row)
        if name_key:
            similar.setdefault((name_key, row["source_unit_text"]), row)
    result = {}
    for line in lines:
        exact_key, name_key = wanted[line["id"]]
        unit = line["source_unit_text"]
        row = exact.get((exact_key, unit)) if exact_key else None
        same = row is not None
        row = row or (similar.get((name_key, unit)) if name_key else None)
        if row is None:
            continue
        # 套餐里的部件没有自己的单价。
        priced = not (row["calculation_snapshot"] or {}).get("set_pricing") and row["unit_price"]
        result[line["id"]] = {
            "supplier_id": row["supplier_id"], "supplier_name": row["supplier__supplier_name"],
            "unit_price": row["unit_price"] if priced else None,
            "ordered_on": timezone.localtime(row["purchase_order__created_at"]).date(), "same_specification": same}
    return result


def _ordered_suppliers(task_id):
    """已下单按供应商列出。一家分几次买就是几行，各有自己的采购表。"""
    orders = {order.pk: order for order in PurchaseOrder.objects.filter(
        production_task_id=task_id, archived_at__isnull=True, status__in=ORDERED_STATUSES,
    ).filter(Q(purchase_group__isnull=True) | Q(purchase_group__purchase_scope=PurchaseScope.STANDARD))}
    waiting = {row["purchase_order_line_id"] for row in arrival_rows(task_ids=[task_id])
               if not row["is_history"] and row["unreceived_quantity"] and Decimal(row["unreceived_quantity"]) > 0}
    sheets = {(sheet.purchase_order_id, sheet.supplier_id): sheet for sheet in SupplierPurchaseSheet.objects.filter(
        purchase_order_id__in=orders, is_current=True, archived_at__isnull=True).only(
            "pk", "purchase_order_id", "supplier_id", "status", "sheet_number", "total_amount")}
    grouped = defaultdict(list)
    for line in PurchaseOrderLine.objects.filter(purchase_order_id__in=orders).only(
            "purchase_order_id", "supplier_id", "supplier_name_snapshot", "amount", "delivery_date"):
        grouped[line.purchase_order_id, line.supplier_id].append(line)
    rows = []
    for (order_id, supplier_id), lines in grouped.items():
        order, sheet = orders[order_id], sheets.get((order_id, supplier_id))
        amounts = [line.amount for line in lines]
        rows.append({
            "purchase_order_id": order_id, "order_number": order.order_number, "supplier_id": supplier_id,
            "supplier_name": lines[0].supplier_name_snapshot, "line_count": len(lines),
            "total_amount": None if None in amounts else sum(amounts), "ordered_at": order.created_at,
            "delivery_date": min((line.delivery_date for line in lines if line.delivery_date), default=None),
            "waiting_line_count": sum(str(line.pk) in waiting for line in lines),
            "sheet_id": sheet.pk if sheet else None, "sheet_status": sheet.status if sheet else "",
        })
    return sorted(rows, key=lambda row: (row["ordered_at"], row["supplier_name"]))


def _problem_row(checked):
    return {"bom_id": checked.bom.pk, "bom_line_id": checked.line.pk, "section_title": checked.line.section.title,
            "line_number": checked.line.line_number, "name": checked.name,
            "product_name": " ".join(filter(None, (checked.product.product_name_snapshot, checked.product.color_name_snapshot))),
            "reason": checked.problem}


def task_order_page(task_id, visible_task_ids):
    task = production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk=task_id)).get()
    sources = product_sources(task)
    blocked = blocked_products(sources)
    group = purchase_groups_with_context(PurchaseGroup.objects.filter(
        production_task_id=task_id, purchase_scope=PurchaseScope.STANDARD, archived_at__isnull=True,
        combined_into_sources__isnull=True)).order_by("created_at", "id").first()
    lines = []
    if group is not None:
        saved = {line.pk: line for line in group.lines.all()}
        for row in purchase_group_progress(group)["lines"]:
            line = saved[row["id"]]
            suggested = _suggested_bars(row["source_snapshot"])
            unclear = bool(group.compatibility_issues or row["compatibility_issues"])
            row = {**row, "terms": line.order_terms, "skip_reason": line.skip_reason,
                   "is_ordered": not unclear and fully_ordered(
                       row["required_quantity"], suggested, row["purchased_quantity"], row["purchased_bar_count"] or 0),
                   "blocked_reason": "来源对不上，请联系管理员核对" if unclear else line_block(line, blocked)}
            if not unclear:
                # 旧页面留下的草稿会在打开时并进来，剩余量只扣正式下过单的。
                row["remaining_purchase_quantity"] = max(row["required_quantity"] - row["purchased_quantity"], Decimal(0))
            lines.append(row)
        last = last_purchases([row for row in lines if not row["is_ordered"] and not row["skip_reason"]], visible_task_ids)
        for row in lines:
            row["last_purchase"] = last.get(row["id"])
    confirmed = [item.bom.confirmed_at for item in sources if not item.blocked and item.bom.confirmed_at]
    return group, {
        "production_task_id": task.pk, "task_number": task.task_number, "order_number": task.order_number,
        "delivery_date": task.delivery_date, "group_id": group.pk if group else None,
        "group_number": group.group_number if group else "",
        "closed": "OFFLINE" if group and group.ordered_offline else "COMPLETED" if group and group.manual_completed_at else "",
        "can_order": task.status in purchasable_task_statuses() and task.archived_at is None,
        "bom_confirmed_at": max(confirmed, default=None),
        "products": [{"product_line_id": item.product.pk, "product_name": item.product.product_name_snapshot,
                      "color_name": item.product.color_name_snapshot, "quantity": item.product.quantity,
                      "unit_name": item.product.unit.unit_name if item.product.unit_id else "",
                      "bom_id": item.bom.pk if item.bom else None, "blocked_reason": item.blocked} for item in sources],
        "lines": lines,
        "problem_lines": [_problem_row(line) for item in sources for line in item.lines if line.problem],
        "suppliers": _ordered_suppliers(task.pk),
    }
