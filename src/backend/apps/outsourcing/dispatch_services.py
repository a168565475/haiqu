"""旧领料仍复用的确认入库批次候选；外发发料流程已退役。"""
from decimal import Decimal

from apps.inventory.models import MaterialInboundLine
from apps.inventory.stock_services import inbound_batch_available_quantities, inbound_line_material


def confirmed_batches():
    return MaterialInboundLine.objects.filter(inbound__status="CONFIRMED", accepted_quantity__gt=0).select_related(
        "inbound", "zone__warehouse", "location", "raw_material_information__unit", "purchase_order_line__bom_line"
    ).order_by("inbound__inbound_date", "created_at", "id")


def batch_candidates(snapshot, batches=None, available=None):
    batches = list(confirmed_batches()) if batches is None else batches
    available = inbound_batch_available_quantities(batches) if available is None else available
    candidates = []
    for line in batches:
        raw = inbound_line_material(line)
        if raw is None or str(raw.pk) != snapshot["raw_material_id"] or available[line.pk] <= 0:
            continue
        is_pipe = snapshot["kind"] == "PIPE"
        if is_pipe and (line.measurement_kind != "PIPE" or line.raw_bar_length_m != Decimal(snapshot["raw_bar_length_m"])):
            continue
        if not is_pipe and (line.measurement_kind != "OTHER" or line.source_unit_text_snapshot not in {raw.unit.unit_name, raw.unit.unit_code}):
            continue
        if (line.zone.status != "ACTIVE" or line.zone.warehouse.status != "ACTIVE" or line.zone.warehouse.warehouse_type != "MATERIAL"
                or (line.location_id and line.location.status != "ACTIVE")):
            continue
        candidates.append({"inbound_line_id": str(line.pk), "inbound_number": line.inbound.inbound_number,
            "inbound_date": line.inbound.inbound_date, "zone_id": str(line.zone_id),
            "warehouse_name": line.zone.warehouse.warehouse_name, "zone_name": line.zone.zone_name,
            "location_name": line.location.location_number if line.location else "—",
            "source_unit": "支" if is_pipe else raw.unit.unit_name, "material_unit": raw.unit.unit_name,
            "same_unit": True, "accepted_quantity": str(line.accepted_quantity),
            "available_quantity": str(available[line.pk]),
            "available_input_quantity": str(available[line.pk] * snapshot["pieces_per_bar"] if is_pipe else available[line.pk]),
            "available_meters": str(available[line.pk] * line.raw_bar_length_m) if is_pipe else None,
            "raw_bar_length_m": str(line.raw_bar_length_m) if is_pipe else None})
    return candidates
