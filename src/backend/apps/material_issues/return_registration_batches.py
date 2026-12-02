"""旧整管按真实采购入库批次登记；同一批次可收进不同库区。"""
from django.db.models import F
from rest_framework.exceptions import ValidationError

from apps.inventory.models import MaterialStockBalance, MaterialStockMovement


def matching_pipe_batches(line):
    length = line.conversion_snapshot.get("raw_bar_length_m")
    if not length or not line.raw_material_id:
        return {}
    movements = MaterialStockMovement.objects.filter(
        source_type="MATERIAL_INBOUND", direction="IN", quantity__gt=0,
        source_line_id=F("balance__inbound_line_id"), source_id=F("balance__inbound_line__inbound_id"),
        balance__measurement_kind="PIPE", balance__raw_material_id=line.raw_material_id,
        balance__unit_id=line.raw_material.unit_id, balance__unit__unit_name="根",
        balance__raw_bar_length_m=length, balance__inbound_line__raw_bar_length_m=length,
        balance__inbound_line__inbound__stock_mode="LEGACY", balance__quality="AVAILABLE",
    ).select_related("balance__inbound_line__inbound").order_by("occurred_at", "id")
    return {str(m.source_line_id): m for m in movements}


def legacy_batch_options(zones, batches):
    weighted = {(str(batch), str(zone)) for batch, zone in MaterialStockBalance.objects.filter(inbound_line_id__in=batches,
        measurement_kind="PIPE", quality="AVAILABLE", weight_quantity__isnull=False, quantity__gt=0).values_list("inbound_line_id", "zone_id")}
    options = []
    for option in zones:
        for batch_id, receipt in batches.items():
            inbound = receipt.balance.inbound_line.inbound
            options.append({**option, "batch_id": batch_id, "batch_label": f"{inbound.inbound_number} / {batch_id[:8]}",
                "requires_weight": (receipt.weight_quantity is not None or
                                    (batch_id, option["id"]) in weighted)})
    return options


def receive_legacy_batch(*, receipt, zone, quantity, weight, data):
    from .return_services import _credit_legacy_pipe
    original = receipt.balance
    balance, _ = MaterialStockBalance.objects.select_for_update().get_or_create(
        measurement_kind="PIPE", inbound_line_id=receipt.source_line_id, zone=zone, quality="AVAILABLE",
        defaults={"raw_material_id": original.raw_material_id, "unit_id": original.unit_id,
                  "raw_bar_length_m": original.raw_bar_length_m,
                  "bar_weight_kg": original.inbound_line.bar_weight_kg if receipt.weight_quantity is not None else None,
                  "quantity": 0, "meter_quantity": 0})
    if (balance.raw_material_id != original.raw_material_id or balance.unit_id != original.unit_id
            or balance.raw_bar_length_m != original.raw_bar_length_m):
        raise ValidationError({"batch_id": "收货库区的批次规格与采购入库明细不一致。"})
    if weight is None and (receipt.weight_quantity is not None or (balance.quantity > 0 and balance.weight_quantity is not None)):
        raise ValidationError({"weight_quantity": "请填写该批次本次实收重量（公斤）。"})
    return _credit_legacy_pipe(balance.pk, quantity, weight, data, preserve_unknown=True)
