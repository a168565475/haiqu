"""以原始收货行核算任务实收。后补采购只分摊数量，不复制收货、库存或应付记录。"""
from collections import defaultdict, deque
from dataclasses import dataclass, field
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.procurement.models import PurchaseOrderLine, PurchaseOrderStatus, PurchaseReturnLine, PurchaseReturnStatus
from apps.procurement.tracking_selectors import VALID_PURCHASE_STATUSES

from .direct_receipt_sources import line_key_for_snapshot
from .models import MaterialInboundLine, MaterialInboundStatus
from .pipe_receipt_basis import root_receipt_line_ids


def _identity(line):
    if line.purchase_order.status == PurchaseOrderStatus.RECEIPT_ONLY:
        return line.calculation_snapshot["direct_line_key"]
    try:
        return line_key_for_snapshot(vars(line))
    except ValidationError:
        # 例如旧米制管材缺少单重，保留在原采购单，不能凭名称猜测归属。
        return None


def _lines(task_ids):
    return PurchaseOrderLine.objects.filter(
        purchase_order__production_task_id__in=task_ids, purchase_order__archived_at__isnull=True,
        purchase_order__status__in=(*VALID_PURCHASE_STATUSES, PurchaseOrderStatus.RECEIPT_ONLY),
    ).select_related("purchase_order").order_by("purchase_order__created_at", "purchase_order_id", "line_number")


def _received(row):
    pending = row.inbound.status == MaterialInboundStatus.PENDING_QUALITY
    if row.received_bar_count is not None and row.measurement_kind == "PIPE":
        return Decimal(row.received_bar_count if pending else row.accepted_bar_count)
    weight = row.received_weight_kg if pending else row.accepted_weight_kg
    if weight is not None and row.source_unit_text_snapshot.upper() in {"KG", "公斤", "千克"}:
        return weight
    return row.received_quantity if pending else row.accepted_quantity


def resupply_line_ids(lines):
    """采购已经结案的单里，退完货还能补收的那几行。"""
    closed = [line.pk for line in lines if line.purchase_order.status == PurchaseOrderStatus.COMPLETED]
    if not closed:
        return set()
    return set(PurchaseReturnLine.objects.filter(
        inbound_line__purchase_order_line_id__in=closed, return_order__status=PurchaseReturnStatus.COMPLETED,
    ).values_list("inbound_line__purchase_order_line_id", flat=True))


def expected_quantity(line, ordered, received, resupply):
    """这一行还该等多少货。采购结案后没到的不再等，只有退完货等补的行照旧等。"""
    if line.purchase_order.status == PurchaseOrderStatus.COMPLETED and line.pk not in resupply:
        return min(Decimal(ordered), Decimal(received))
    return Decimal(ordered)


def task_totals(task, keys, *, lines=None, roots=None):
    """先按单行汇总实收，再汇总采购，拆库位或多次到货均不重复加采购量。"""
    totals = defaultdict(dict)
    by_line, ordered = {}, {}
    if lines is None:
        lines = list(_lines([task.pk]))
        roots = root_receipt_line_ids(lines)
    for line in lines:
        if (line.purchase_order.status != PurchaseOrderStatus.RECEIPT_ONLY
                and line.section_type_snapshot == "PROFILE" and line.pk not in roots):
            continue
        key = _identity(line)
        if key not in keys:
            continue
        group = totals[key].setdefault(line.supplier_id, {
            "supplier_id": str(line.supplier_id) if line.supplier_id else None,
            "supplier_name": line.supplier_name_snapshot, "purchased_quantity": None,
            "received_quantity": Decimal(0), "purchase_ids": [], "expected_quantity": Decimal(0),
        })
        if line.purchase_order.status != PurchaseOrderStatus.RECEIPT_ONLY:
            quantity = line.actual_bar_count if line.section_type_snapshot == "PROFILE" else line.actual_purchase_quantity
            if quantity is not None:
                group["purchased_quantity"] = (group["purchased_quantity"] or 0) + Decimal(quantity)
                group["purchase_ids"].append(str(line.pk))
                ordered[line.pk] = (line, quantity)
        by_line[line.pk] = group
    arrived = defaultdict(Decimal)
    for receipt in MaterialInboundLine.objects.filter(purchase_order_line_id__in=by_line).select_related("inbound"):
        amount = _received(receipt)
        by_line[receipt.purchase_order_line_id]["received_quantity"] += amount
        arrived[receipt.purchase_order_line_id] += amount
    resupply = resupply_line_ids([line for line, _ in ordered.values()])
    for line_id, (line, quantity) in ordered.items():
        by_line[line_id]["expected_quantity"] += expected_quantity(line, quantity, arrived[line_id], resupply)
    return totals


@dataclass
class DirectAllocation:
    received: Decimal = Decimal(0)
    confirmed: Decimal = Decimal(0)
    pending_batches: set = field(default_factory=set)
    confirmed_batches: set = field(default_factory=set)
    by_roots: bool = False
    confirmed_lines: list = field(default_factory=list)


def direct_allocations(line_ids, *, include_returns=False):
    """先保留已指定采购批次的收货，再按采购顺序用直收抵扣。合格和待检共用一份额度。"""
    from .selectors import recorded_material_totals
    requested = PurchaseOrderLine.objects.filter(pk__in=line_ids, purchase_order__status__in=VALID_PURCHASE_STATUSES)
    direct = PurchaseOrderLine.objects.filter(
        purchase_order__production_task_id__in=requested.values("purchase_order__production_task_id"),
        purchase_order__status=PurchaseOrderStatus.RECEIPT_ONLY, purchase_order__archived_at__isnull=True,
    )
    receipts = MaterialInboundLine.objects.filter(purchase_order_line__in=direct).select_related(
        "inbound", "purchase_order_line__purchase_order").order_by("inbound__created_at", "id")
    if include_returns:
        receipts = receipts.select_related("purchase_return_line__return_order")
    available = defaultdict(deque)
    for receipt in receipts:
        line = receipt.purchase_order_line
        amount = _received(receipt)
        # 全退的来源也要核对退货流程，但不再占用下单数量。
        if amount > 0 or (include_returns and receipt.inbound.status == MaterialInboundStatus.CONFIRMED):
            key = (line.purchase_order.production_task_id, line.supplier_id, _identity(line))
            available[key].append((receipt, amount))
    if not available:
        return {}
    # 不按调用端传入的行截断，分页、查单和单行收货须取得同样的分配结果。
    targets = set(line_ids)
    candidates = {}
    for line in _lines({task_id for task_id, _, _ in available}).filter(
            purchase_order__status__in=VALID_PURCHASE_STATUSES, actual_purchase_quantity__gt=0):
        key = (line.purchase_order.production_task_id, line.supplier_id, _identity(line))
        if key in available:
            candidates[line] = key
    root_ids = root_receipt_line_ids(list(candidates))
    explicit = recorded_material_totals([line.pk for line in candidates])
    allocated = {}
    for line, key in candidates.items():
        roots = line.pk in root_ids
        if line.section_type_snapshot == "PROFILE" and not roots:
            # 历史实称 KG 批次无本次实重，不能用直收点数冲抵。
            continue
        ordered = line.actual_bar_count if roots else line.actual_purchase_quantity
        remaining = ordered - explicit.get(line.pk, 0)
        batches = available[key]
        while batches and remaining > 0:
            receipt, quantity = batches.popleft()
            used = min(quantity, remaining)
            remaining -= used
            if quantity > used:
                batches.appendleft((receipt, quantity - used))
            if line.pk not in targets:
                continue
            entry = allocated.setdefault(line.pk, DirectAllocation(by_roots=roots))
            entry.received += used
            if receipt.inbound.status == MaterialInboundStatus.CONFIRMED:
                entry.confirmed += used
                entry.confirmed_batches.add(receipt.inbound_id)
                if include_returns:
                    entry.confirmed_lines.append(receipt)
            else:
                entry.pending_batches.add(receipt.inbound_id)
    return allocated
