"""采购单列表和采购页的读取。列表、菜单角标和工作台都从 task_order_states 来，口径只有一份。"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.db.models import Exists, F, OuterRef, Q, Subquery
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.boms.confirmations import change_records, present_change_record
from apps.boms.models import Bom, BomLine, BomStatus
from apps.material_catalog.snapshots import material_identity_key
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct

from .group_selectors import purchase_group_progress, purchase_groups_with_context
from .models import (
    PurchaseGroup, PurchaseGroupLine, PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, PurchaseScope,
    PurchaseSkipReason, SupplierPurchaseSheet,
)
from .purchase_scope import is_packaging_snapshot, packaging_bom_lines, standard_order_lines
from .selectors import production_tasks_with_purchase_sources
from .services import NON_PURCHASABLE_BOM_SECTION_TITLES, purchasable_task_statuses
from .task_ordering import (
    ORDERED_STATUSES, blocked_products, follows_bom, fully_ordered, line_block, problem_text, product_sources,
    renamed_materials, same_material, _suggested_bars,
)
from .tracking_selectors import arrival_rows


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


def _bought_share(required, bars, bought, bought_bars):
    """这一行买了几成，最多算买够。定尺管材按根数看。"""
    needed, done = (bars, bought_bars) if bars else (required, bought)
    return min(Decimal(done) / Decimal(needed), Decimal(1)) if needed else Decimal(0)


def _group_states(task_ids):
    """每张采购单：哪些来源行已经在单里，还剩几行没下单，已经买了几成。"""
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
    pending, covered, bought = defaultdict(int), defaultdict(set), defaultdict(list)
    for line in PurchaseGroupLine.objects.filter(purchase_group_id__in=groups).only(
            "pk", "purchase_group_id", "required_quantity", "source_snapshot", "source_bom_line_id_snapshot",
            "skip_reason", "compatibility_issues"):
        snapshot = line.source_snapshot
        if not isinstance(snapshot, dict):
            pending[line.purchase_group_id] += 1
            bought[line.purchase_group_id].append(Decimal(0))
            continue
        rows = [item["source_snapshot"] for item in snapshot.get("source_contributions", [])]
        rows += snapshot.get("external_source_snapshots", [])
        # 早期单款需求没存部件编号，只能按 BOM 行编号认。
        covered[line.purchase_group_id].update(row.get("component_identity") for row in rows)
        covered[line.purchase_group_id].update(row.get("bom_line_id") for row in rows)
        covered[line.purchase_group_id].add(str(line.source_bom_line_id_snapshot))
        if line.skip_reason or snapshot.get("purchase_required") is False or is_packaging_snapshot(snapshot):
            continue
        bars = _suggested_bars(snapshot)
        if fully_ordered(line.required_quantity, bars, *ordered[line.pk]):
            bought[line.purchase_group_id].append(Decimal(1))
            continue
        pending[line.purchase_group_id] += 1
        bought[line.purchase_group_id].append(_bought_share(line.required_quantity, bars, *ordered[line.pk]))
    return groups, pending, covered, bought


def task_order_states(task_ids):
    """每张任务单的采购状态：一样没买是待采购，买了一部分是采购中，买完或标为已采购是已采购。"""
    task_ids = list(task_ids)
    purchasable = set(ProductionTask.objects.filter(
        pk__in=task_ids, archived_at__isnull=True, status__in=purchasable_task_statuses()).values_list("pk", flat=True))
    products = list(_ready_products(task_ids).values_list("production_task_id", "latest_bom", "confirmed_at"))
    components = _purchase_components([bom_id for _, bom_id, _ in products])
    groups, pending, covered, bought = _group_states(task_ids)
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
    missing = dict(counts)  # 还没进采购单的 BOM 行，一样都没买
    for group in groups.values():
        counts[group.production_task_id] += pending[group.pk]
    ordered = set(standard_order_lines(PurchaseOrderLine.objects.filter(
        purchase_order__production_task_id__in=task_ids, purchase_order__archived_at__isnull=True,
        purchase_order__status__in=ORDERED_STATUSES)).values_list("purchase_order__production_task_id", flat=True))
    todo = {task_id for task_id, count in counts.items() if count and task_id in purchasable
            and not (by_task.get(task_id) and by_task[task_id].manual_completed_at)}
    finished = {task_id for task_id, group in by_task.items()
                if group.manual_completed_at or (bought[group.pk] or covered[group.pk]) and not counts[task_id]}
    status = {task_id: "PURCHASING" if task_id in ordered else "PENDING" for task_id in todo}
    status |= {task_id: "DONE" for task_id in (ordered | finished) - todo}
    progress = {}
    for task_id, value in status.items():
        group = by_task.get(task_id)
        shares = bought[group.pk] if group else []
        total = len(shares) + missing.get(task_id, 0)
        # 没买完就不显示 100%。
        progress[task_id] = 100 if value == "DONE" else min(int(sum(shares) * 100 / total), 99) if total else 0
    return {"status": status, "progress": progress, "confirmed_at": confirmed_at,
            "offline": {group.production_task_id for group in groups.values() if group.ordered_offline},
            "pending": {group.production_task_id: pending[group.pk] for group in groups.values()}}


def todo_task_ids(states):
    """还没下完单的任务。菜单角标、工作台和列表的“没下完”都数这一批。"""
    return {task_id for task_id, status in states["status"].items() if status != "DONE"}


def task_order_rows(states, status="", search=""):
    ids = {"": set(states["status"]), "OPEN": todo_task_ids(states)}.get(status)
    if ids is None:
        ids = {task_id for task_id, value in states["status"].items() if value == status}
    tasks = ProductionTask.objects.filter(pk__in=ids).prefetch_related("products__unit")
    if search:
        suppliers = PurchaseOrderLine.objects.filter(
            purchase_order__production_task_id__in=ids, purchase_order__archived_at__isnull=True,
            purchase_order__status__in=ORDERED_STATUSES, supplier_name_snapshot__icontains=search,
        ).values_list("purchase_order__production_task_id", flat=True)
        tasks = tasks.filter(Q(task_number__icontains=search) | Q(order_number__icontains=search)
                             | Q(products__product_name_snapshot__icontains=search) | Q(pk__in=list(suppliers))).distinct()
    first = timezone.make_aware(datetime(2000, 1, 1))
    return sorted(tasks, key=lambda task: (
        states["status"][task.pk] != "DONE", states["confirmed_at"].get(task.pk) or first, task.task_number), reverse=True)


def task_line_counts(states, task_ids):
    """待下单几行、有问题几行。还没打开过的任务按打开后会合并成几行来数，和点进去看到的一致。"""
    result = {}
    for task in production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk__in=task_ids)):
        lines = [line for item in product_sources(task) for line in item.lines]
        pending = states["pending"].get(task.pk)
        if pending is None:
            pending = len({line.key for line in lines if not line.problem})
        result[task.pk] = (pending, sum(bool(line.problem) for line in lines))
    return result


def present_task_rows(states, tasks):
    return [{
        "production_task_id": task.pk, "task_number": task.task_number, "order_number": task.order_number,
        "delivery_date": task.delivery_date,
        "products": [{
            "product_name": item.product_name_snapshot, "specification": item.specification_snapshot,
            "color_name": " / ".join(filter(None, (item.color_card_snapshot, item.color_name_snapshot, item.color_code_snapshot))),
            "material": item.material_snapshot, "quantity": item.quantity,
            "unit_name": item.unit.unit_name if item.unit_id else "",
        } for item in task.products.all()],
        "status": states["status"][task.pk], "progress_percent": states["progress"][task.pk],
        "ordered_offline": task.pk in states["offline"],
    } for task in tasks]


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


def quantity_text(value, unit):
    return f"{format(Decimal(value).quantize(Decimal('0.0001')).normalize(), 'f')} {'kg' if unit == 'KG' else unit}".strip()


@dataclass
class LineBalance:
    """一行采购和现在的 BOM 比：BOM 要多少、买了多少。"""
    parts: list  # 现在 BOM 里还用着它的部件（产品行，部件编号）
    dropped: list  # 下过单、BOM 里已经不用的部件
    required: Decimal | None
    bars: int | None
    bought: Decimal
    bought_bars: int
    unit: str
    manual: bool  # 老采购单的行，不跟着 BOM 自动变

    @property
    def enough(self):
        return fully_ordered(self.required, self.bars, self.bought, self.bought_bars)

    @property
    def extra(self):
        """比 BOM 多买了多少。管材根数正好、公斤数不到 1 公斤的零头都不算。"""
        more = self.bought - (self.required or 0)
        if more <= 0 or (self.bars and self.bought_bars == int(self.bars)) or (self.unit == "KG" and more < 1):
            return Decimal(0)
        return more


def line_balances(group, rows, sources):
    """rows 是 purchase_group_progress 的行。来源算不清的不返回。"""
    lines = {line.pk: line for line in group.lines.prefetch_related("batch_lines__purchase_order")}
    ready = {str(item.product.pk) for item in sources if not item.blocked}
    fresh = {(str(item.product.pk), line.component): line for item in sources for line in item.lines if line.snapshot}
    renamed = renamed_materials([line for line in lines.values() if isinstance(line.source_snapshot, dict)], fresh.values())
    result = {}
    for row in rows:
        if row["purchased_quantity"] is None:
            continue
        snapshot, line = row["source_snapshot"], lines[row["id"]]
        parts = [(part["product_line_id"], part["component_identity"]) for part in snapshot.get("source_contributions", [])]
        dropped = [tuple(part) for part in snapshot.get("dropped_components", [])]
        required, bars = row["required_quantity"], _suggested_bars(snapshot)
        manual = not follows_bom(line, line.batch_lines.all())
        if manual:
            # 老采购单的行不跟着变，这里现算差多少，由采购自己决定补不补。
            gone = [part for part in parts if part[0] in ready
                    and (part not in fresh or not same_material(line, fresh[part], renamed))]
            dropped, parts = dropped + gone, [part for part in parts if part not in gone]
            if parts and all(part in fresh for part in parts):
                required = sum(Decimal(fresh[part].snapshot["required_quantity"]) for part in parts)
                bars = sum(int(fresh[part].snapshot.get("suggested_bar_count") or 0) for part in parts) if bars else None
        result[row["id"]] = LineBalance(parts, dropped, required, bars, row["purchased_quantity"], row["purchased_bar_count"] or 0,
                                        row["source_unit_text"], manual)
    return result


def _ordered_notes(group, rows, sources):
    """下过单的料和 BOM 差多少，一个部件一句，放在“已下单”那一列里。没下过单的不用说，采购明细里已经是新的量。"""
    balances = line_balances(group, rows, sources)
    notes = {}
    for row in rows:
        balance = balances.get(row["id"])
        if row["skip_reason"]:
            for part in row["source_snapshot"].get("source_contributions", []):
                notes[part["product_line_id"], part["component_identity"]] = f"不买（{PurchaseSkipReason(row['skip_reason']).label}）"
            continue
        if balance is None or not balance.bought:
            continue
        bought = quantity_text(balance.bought, balance.unit)
        if not balance.parts:
            text = f"{bought}，BOM 已不用"
        elif balance.required is None:
            continue
        elif not balance.enough:
            text = f"{bought}，还差 {quantity_text(balance.required - balance.bought, balance.unit)}"
            text += "，点“再买一些”补" if balance.manual else ""
        elif balance.extra:
            text = f"{bought}，比 BOM 多 {quantity_text(balance.extra, balance.unit)}"
        else:
            continue
        for part in balance.dropped:
            notes.setdefault(part, text)
        for part in balance.parts:
            notes[part] = text
    return notes


def bom_change_page(task_id, group, rows, sources):
    """采购单对应的 BOM 改过几次。包材在另一张单子里买，这里不列。"""
    notes = _ordered_notes(group, rows, sources) if group is not None and not group.manual_completed_at else {}
    result = []
    for record in map(present_change_record, change_records(bom__production_task_id=task_id)):
        changes = []
        for change in record["changes"]:
            if change["packaging"]:
                continue
            # 同一行改过几次，只在最近那一次写现在的差额。
            note = notes.pop((str(record["product_line_id"]), change["component"]), "")
            changes.append({**change, **({"note": note} if note else {})})
        if changes:
            seen_at = group.bom_changes_seen_at if group is not None else None
            result.append({**record, "changes": changes,
                           "is_new": group is not None and (seen_at is None or record["recorded_at"] > seen_at)})
    return result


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
                   "problem_reason": line.problem_reason, "problem_text": problem_text(line),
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
                      "specification": item.product.specification_snapshot, "material": item.product.material_snapshot,
                      "color_name": item.product.color_name_snapshot, "quantity": item.product.quantity,
                      "unit_name": item.product.unit.unit_name if item.product.unit_id else "",
                      "bom_id": item.bom.pk if item.bom else None, "blocked_reason": item.blocked} for item in sources],
        "lines": lines, "bom_changes": bom_change_page(task.pk, group, lines, sources),
        "problem_lines": [_problem_row(line) for item in sources for line in item.lines if line.problem],
        "suppliers": _ordered_suppliers(task.pk),
    }
