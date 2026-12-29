from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from itertools import groupby

from django.db.models import F, Q

from apps.inventory.models import MaterialInbound, MaterialInboundLine, MaterialInboundStatus
from apps.procurement.models import PurchaseOrderLine, PurchaseOrderStatus
from apps.procurement.purchase_sheet_line_display import COLOR_KEYS
from apps.procurement.set_pricing import line_set_pricing, whole_order_pricing

from .purchase_payable_models import PurchasePayableLine, PurchasePayableStatus
from .purchase_payable_quantities import ReceiptBatch, ZERO


WAITING_COMPONENTS = "WAITING_COMPONENTS"
WAITING_QUALITY = "WAITING_QUALITY"
READY = "READY"
NEEDS_REVIEW = "NEEDS_REVIEW"
PACKAGE_STATUS_LABELS = {
    WAITING_COMPONENTS: "待齐套",
    WAITING_QUALITY: "待质检",
    NEEDS_REVIEW: "待核实",
}


def payable_status_display(payable):
    if payable.set_anchor_line_id and payable.status == PurchasePayableStatus.WAITING_PRICE:
        if payable.set_snapshot.get("whole_order") and payable.set_snapshot.get("state") == WAITING_COMPONENTS:
            return "待到齐"
        return PACKAGE_STATUS_LABELS.get(payable.set_snapshot.get("state"), payable.get_status_display())
    return payable.get_status_display()


def package_purchase_line(line):
    return bool(line_set_pricing(line) or (line.calculation_snapshot or {}).get("set_pricing_review"))


def legacy_package_line(line):
    return (not line.payable.set_anchor_line_id
            and line.payable.status in (PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM)
            and package_purchase_line(line.purchase_order_line))


def legacy_package_sources(member_ids):
    return PurchasePayableLine.objects.filter(
        purchase_order_line_id__in=member_ids, payable__set_anchor_line__isnull=True, batch_detail=False,
    )


def confirmed_package_sources(member_ids):
    return legacy_package_sources(member_ids).filter(
        Q(payable__confirmed_at__isnull=False) | Q(payable__status=PurchasePayableStatus.WAITING_PAYMENT),
    )


def snapshot_color(material_attributes, material_selection):
    color = (material_selection or {}).get("attributes", {}).get("color")
    if color:
        return str(color)
    return " / ".join(dict.fromkeys(
        str(field["value"]) for field in (material_attributes or {}).get("fields") or []
        if isinstance(field, dict) and field.get("value") and (field.get("key") in COLOR_KEYS or field.get("label") == "颜色")
    ))


def _decimal_text(quantity):
    return format(quantity, "f") if quantity is not None else None


def _contract(pricing):
    if not isinstance(pricing, dict):
        return None, None
    try:
        count = Decimal(str(pricing["quantity"]))
        price = Decimal(str(pricing["unit_price"]))
    except (KeyError, InvalidOperation):
        return None, None
    if not count.is_finite() or count <= ZERO or count != count.to_integral_value() or not price.is_finite() or price < ZERO:
        return None, None
    return count, price


def _component(purchase, sources):
    batches = [ReceiptBatch(list(rows)) for _, rows in groupby(sources, key=lambda source: source.inbound_id)]
    if sources:
        aggregate = ReceiptBatch(sources)
        unit = aggregate.unit
        ordered = aggregate.ordered(purchase)
        received = aggregate.quantity("received")
        returned = aggregate.quantity("return")
    else:
        ordered, unit = purchase.actual_purchase_quantity, purchase.source_unit_text
        received = returned = ZERO
    accepted = ZERO
    available = ZERO
    events = []
    details = []
    for batch in batches:
        inbound = batch.inbound
        confirmed = inbound.status == MaterialInboundStatus.CONFIRMED
        received_batch = batch.quantity("received")
        returned_batch = batch.quantity("return")
        qualified_batch = batch.quantity("accepted") if confirmed else None
        effective = qualified_batch if confirmed else received_batch
        if available is not None:
            available = available + effective if effective is not None else None
        if confirmed:
            if accepted is not None:
                accepted = accepted + qualified_batch if qualified_batch is not None else None
            if qualified_batch is not None and qualified_batch > ZERO:
                events.append((inbound, purchase.pk, qualified_batch))
        details.append({
            "inbound_id": str(inbound.pk),
            "inbound_number": inbound.inbound_number,
            "inbound_date": inbound.inbound_date.isoformat(),
            "received_quantity": _decimal_text(received_batch),
            "return_quantity": _decimal_text(returned_batch),
            "accepted_quantity": _decimal_text(qualified_batch),
            "unit": batch.unit,
        })
    known = bool(unit.strip() and ordered is not None and ordered > ZERO
                 and None not in (received, returned, accepted, available))
    return {
        "id": str(purchase.pk),
        "name": purchase.part_name_snapshot or purchase.material_snapshot,
        "specification": purchase.specification_snapshot,
        "color": snapshot_color(purchase.material_attributes_snapshot, purchase.material_selection_snapshot),
        "unit": unit,
        "order_quantity": _decimal_text(ordered),
        "received_quantity": _decimal_text(received),
        "return_quantity": _decimal_text(returned),
        "accepted_quantity": _decimal_text(accepted if known else None),
        "missing_quantity": _decimal_text(max(ordered - accepted, ZERO) if known else None),
        "batches": details,
    }, ordered if known else None, available, events


def _inbound_key(inbound):
    return inbound.inbound_date, inbound.created_at, inbound.pk


def _group_completion(order, latest_quality):
    """包材没有单张订单的“完成”，由跟单在采购单上手动完成采购。"""
    group = order.purchase_group
    if (group is None or not group.manual_completed_at or not group.manual_completed_by_employee_id
            or (latest_quality and group.manual_completed_at < latest_quality)):
        return None
    return {
        "order_number": order.order_number,
        "confirmed_by": group.manual_completed_by_employee.display_name,
        "confirmed_at": group.manual_completed_at.isoformat(),
        "remark": group.manual_completion_remark,
    }


def _completion(order, latest_quality):
    if (order.status != PurchaseOrderStatus.COMPLETED or not order.completed_at or not order.completed_by_employee_id
            or (latest_quality and order.completed_at < latest_quality)):
        return None
    return {
        "order_number": order.order_number,
        "confirmed_by": order.completed_by_employee.display_name,
        "confirmed_at": order.completed_at.isoformat(),
        "remark": order.completion_remark,
    }


@dataclass
class PackageReceipts:
    anchor: PurchaseOrderLine
    member_ids: list
    first_inbound: MaterialInbound
    full_inbound: MaterialInbound | None
    last_qualified_inbound: MaterialInbound | None
    data: dict


def purchase_package_receipts(order):
    return purchase_package_receipts_for_orders([order])


def purchase_package_receipts_for_orders(orders):
    if not orders:
        return []
    members_by_order = defaultdict(list)
    candidates = PurchaseOrderLine.objects.filter(purchase_order__in=orders).filter(
        Q(calculation_snapshot__has_key="set_pricing") | Q(calculation_snapshot__has_key="set_pricing_review"),
    ).select_related("supplier").order_by("line_number", "pk")
    for line in candidates:
        if package_purchase_line(line):
            members_by_order[line.purchase_order_id].append(line)
    by_member = defaultdict(list)
    receipts = MaterialInboundLine.objects.filter(
        purchase_order_line_id__in=[line.pk for members in members_by_order.values() for line in members],
        inbound__purchase_order_id=F("purchase_order_line__purchase_order_id"),
    ).select_related("inbound").order_by("inbound__inbound_date", "inbound__created_at", "inbound_id", "pk")
    for receipt in receipts:
        by_member[receipt.purchase_order_line_id].append(receipt)
    return [package for order in orders for package in _package_receipts(order, members_by_order[order.pk], by_member)]


def _package_receipts(order, members, by_member):
    grouped = defaultdict(list)
    suppliers = defaultdict(set)
    for member in members:
        pricing = line_set_pricing(member)
        key = pricing.get("anchor_id") if isinstance(pricing, dict) else None
        key = key if isinstance(key, str) and key else str(member.pk)
        grouped[(member.supplier_id, key)].append(member)
        suppliers[key].add(member.supplier_id)
    summaries = []
    for (_, key), group in grouped.items():
        sources = [source for member in group for source in by_member[member.pk]]
        if not sources:
            continue
        anchors = [member for member in group if str(member.purchase_group_line_id) == key]
        anchor = anchors[0] if anchors else group[0]
        pricing = line_set_pricing(anchor)
        count, price = _contract(pricing)
        details, required, forecasts, events = [], {}, {}, []
        for member in group:
            component, ordered, forecast, arrivals = _component(member, by_member[member.pk])
            details.append(component)
            required[member.pk] = ordered
            forecasts[member.pk] = forecast
            events.extend(arrivals)
        # 整单一口价只有这一样料，到齐的判断和套餐相同。
        whole_order = whole_order_pricing(pricing) and len(group) == 1
        verified = bool((len(group) >= 2 or whole_order) and len(anchors) == 1 and len(suppliers[key]) == 1
                        and count is not None and None not in required.values()
                        and all(line_set_pricing(member) == pricing for member in group))
        pending = any(source.inbound.status != MaterialInboundStatus.CONFIRMED for source in sources)
        events.sort(key=lambda event: _inbound_key(event[0]))
        complete = None
        cumulative = defaultdict(lambda: ZERO)
        if verified:
            for inbound, member_id, quantity in events:
                cumulative[member_id] += quantity
                if all(cumulative[pk] >= planned for pk, planned in required.items()):
                    complete = inbound
                    break
        last_qualified = events[-1][0] if events else None
        latest_quality = max((source.inbound.quality_confirmed_at for source in sources
                              if source.inbound.quality_confirmed_at), default=None)
        completion = None
        if verified and not pending and not complete and last_qualified:
            completion = _completion(order, latest_quality) or (_group_completion(order, latest_quality) if whole_order else None)
        state = NEEDS_REVIEW
        if verified:
            if complete and not pending:
                state = READY
            elif pending and all(forecasts[pk] is not None and forecasts[pk] >= planned for pk, planned in required.items()):
                state = WAITING_QUALITY
            else:
                state = WAITING_COMPONENTS
        summaries.append(PackageReceipts(anchor, list(required),
            min((source.inbound for source in sources), key=_inbound_key), complete if state == READY else None,
            last_qualified, {
                "state": state,
                **({"whole_order": True} if whole_order else {}),
                "order_quantity": _decimal_text(count),
                "reference_unit_price": _decimal_text(price),
                "purchase_completion": completion,
                "can_close_short": completion is not None,
                "has_difference": verified and any(
                    Decimal(row["received_quantity"]) != Decimal(row["order_quantity"])
                    or Decimal(row["return_quantity"]) > ZERO for row in details
                ),
                "components": details,
            }))
    return summaries
