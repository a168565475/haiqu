from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property
from itertools import groupby

from apps.inventory.models import MaterialInboundLine, MaterialInboundStatus
from apps.inventory.pipe_receipt_basis import allocated_order_kg, is_root_receipt
from apps.procurement.purchase_plan_reminders import purchase_unit_key
from apps.procurement.set_pricing import line_set_pricing

from .purchase_payable_models import PurchasePayableLine, PurchasePayableStatus


ZERO = Decimal("0")


def receipt_unit(source):
    return "根" if is_root_receipt(source) else source.source_unit_text_snapshot


def receipt_quantity(source, kind):
    if is_root_receipt(source):
        value = getattr(source, f"{kind}_bar_count")
        return Decimal(value) if value is not None else None
    if purchase_unit_key(source.source_unit_text_snapshot) == "kg":
        if (source.accepted_weight_kg is not None or source.received_weight_kg is not None
                or source.measurement_kind == "PIPE" or source.calculation_snapshot.get("measurement_kind") == "HARDWARE_WEIGHT"):
            return getattr(source, f"{kind}_weight_kg")
    return getattr(source, f"{kind}_quantity")


def supports_quantity_review(line):
    snapshot = line.purchase_order_line.calculation_snapshot or {}
    return not line.payable.set_anchor_line_id and not (line_set_pricing(line.purchase_order_line) or snapshot.get("set_pricing_review"))


def _known_sum(quantities):
    values = list(quantities)
    return None if None in values else sum(values, ZERO)


@dataclass
class ReceiptBatch:
    sources: list

    @property
    def inbound(self):
        return self.sources[0].inbound

    @cached_property
    def unit(self):
        units = {purchase_unit_key(receipt_unit(source)) for source in self.sources}
        return receipt_unit(self.sources[0]) if len(units) == 1 and "" not in units else ""

    def quantity(self, kind):
        return _known_sum(receipt_quantity(source, kind) for source in self.sources) if self.unit else None

    def available_quantity(self):
        return self.quantity("accepted" if self.inbound.status == MaterialInboundStatus.CONFIRMED else "received")

    def ordered(self, purchase):
        source = self.sources[0]
        ordered = source.purchased_quantity_snapshot
        if not self.unit or any(row.purchased_quantity_snapshot != ordered for row in self.sources):
            return None
        if is_root_receipt(source):
            roots = source.calculation_snapshot.get("purchase_receipt_ordered_roots")
            if roots is None and ordered == purchase.actual_purchase_quantity:
                roots = purchase.actual_bar_count
            return Decimal(roots) if roots else None
        if purchase_unit_key(self.unit) != purchase_unit_key(purchase.source_unit_text):
            return None
        return ordered

    def expected(self, ordered, earlier, purchase):
        snapshots = {row.calculation_snapshot.get("purchase_receipt_expected_quantity") for row in self.sources}
        if None not in snapshots:
            return Decimal(snapshots.pop()) if len(snapshots) == 1 else None
        if ordered is None or snapshots != {None}:
            return None
        used = ZERO
        for batch in earlier:
            if purchase_unit_key(batch.unit) != purchase_unit_key(self.unit) or batch.ordered(purchase) != ordered:
                return None
            returned = batch.quantity("return")
            inspected_at = batch.inbound.quality_confirmed_at
            if returned is None or (returned and inspected_at is None):
                return None
            was_inspected = inspected_at is not None and inspected_at <= self.inbound.created_at
            quantity = batch.quantity("accepted" if was_inspected else "received")
            if quantity is None:
                return None
            used += quantity
        return max(ordered - used, ZERO)


@dataclass
class QuantityReview:
    batch: ReceiptBatch
    values: dict
    confirmed_roots: Decimal | None = None
    actual_weight: bool = False

    def charge_quantity(self, purchase, selected):
        if selected is None:
            return None
        if self.confirmed_roots is None:
            return selected
        return allocated_order_kg(purchase, self.confirmed_roots + selected) - allocated_order_kg(purchase, self.confirmed_roots)


def _settled_in_receipt_units(line, is_roots):
    selected = line.quantity_snapshot.get("selection_quantity")
    if selected is not None:
        return Decimal(selected)
    if is_roots:
        return Decimal(line.accepted_bar_count) if line.accepted_bar_count is not None else None
    return line.accepted_quantity


def _build_review(line, batch, earlier, history, *, multiple_batches):
    purchase = line.purchase_order_line
    ordered = batch.ordered(purchase)
    expected = batch.expected(ordered, earlier, purchase)
    gross = batch.quantity("received")
    returned = batch.quantity("return")
    qualified = batch.quantity("accepted") if batch.inbound.status == MaterialInboundStatus.CONFIRMED else None
    usable = qualified if batch.inbound.status == MaterialInboundStatus.CONFIRMED else gross
    roots = is_root_receipt(batch.sources[0])
    actual_weight = not roots and purchase_unit_key(batch.unit) == "kg" and batch.sources[0].measurement_kind == "PIPE"
    earlier_ids = {row.inbound.pk for row in earlier}
    reserved = _known_sum(
        row.available_quantity() if purchase_unit_key(row.unit) == purchase_unit_key(batch.unit) else None
        for row in earlier
    )
    used_later = _known_sum(
        Decimal(row.quantity_snapshot["order_quantity_used"])
        if row.quantity_snapshot.get("order_quantity_used") is not None else _settled_in_receipt_units(row, roots)
        for row in history if row.payable.material_inbound_id not in earlier_ids
    )
    previous = _known_sum(_settled_in_receipt_units(row, roots) for row in history
                          if row.payable.material_inbound_id in earlier_ids)
    limit = (max(min(usable, ordered - reserved - used_later), ZERO)
             if None not in (expected, usable, ordered, reserved, used_later) else None)
    direct = purchase.calculation_snapshot.get("warehouse_direct", False)
    # 仓库直收只按实际数量结算。后补采购不回写原单的应收量或已结算金额。
    known = (None not in (gross, returned, usable) if direct else
             None not in (limit, gross, expected, returned, usable))
    return QuantityReview(batch, {
        "order_quantity": ordered,
        "expected_quantity": expected,
        "received_quantity": gross,
        "return_quantity": returned,
        "accepted_quantity": qualified,
        "accepted_option": usable,
        "previously_settled_quantity": previous,
        "order_limit": limit,
        "difference_quantity": gross - expected if gross is not None and expected is not None else None,
        "receipt_unit": batch.unit,
        "by_roots": roots,
        "multiple_batches": multiple_batches,
        "quantity_known": known,
        "selection_required": bool(known and not direct and not actual_weight and usable > ZERO
                                   and (gross != expected or returned or limit != usable)),
    }, confirmed_roots=_known_sum(_settled_in_receipt_units(row, True) for row in history) if roots else None,
       actual_weight=actual_weight or direct)


def quantity_reviews(lines):
    candidates = [line for line in lines if supports_quantity_review(line)]
    purchase_ids = {line.purchase_order_line_id for line in candidates}
    if not purchase_ids:
        return {}
    sources = defaultdict(list)
    for source in MaterialInboundLine.objects.filter(purchase_order_line_id__in=purchase_ids).select_related(
        "inbound", "location", "zone",
    ).order_by("inbound__created_at", "inbound_id", "id"):
        sources[source.purchase_order_line_id].append(source)
    settled = defaultdict(list)
    for line in PurchasePayableLine.objects.filter(
        purchase_order_line_id__in=purchase_ids, payable__status=PurchasePayableStatus.WAITING_PAYMENT,
        payable__confirmed_at__isnull=False, batch_detail=False,
    ).select_related("payable"):
        settled[line.purchase_order_line_id].append(line)
    batches = {
        purchase_id: [ReceiptBatch(list(rows)) for _, rows in groupby(items, key=lambda source: source.inbound_id)]
        for purchase_id, items in sources.items()
    }
    result = {}
    for line in candidates:
        relevant = batches[line.purchase_order_line_id]
        historical = line.payable.status == PurchasePayableStatus.WAITING_PAYMENT
        earlier = []
        for batch in relevant:
            if batch.inbound.pk == line.payable.material_inbound_id:
                if historical and not line.quantity_snapshot:
                    batch = ReceiptBatch([line.material_inbound_line])
                result[line.pk] = _build_review(line, batch, earlier, [
                    row for row in settled[line.purchase_order_line_id] if row.payable_id != line.payable_id
                ], multiple_batches=len(relevant) > 1)
                break
            earlier.append(batch)
    return result
