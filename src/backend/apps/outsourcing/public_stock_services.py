"""管材随单材料仍复用的公共库存额度与余额读取；旧外发公共库存发料流程已退役。"""
from collections import defaultdict
import json
from decimal import Decimal

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.inventory.models import MaterialStockBalance
from apps.inventory.public_stock_identity import build_pipe_stock_identity, validate_public_identity
from apps.material_issues.models import MaterialIssue, MaterialIssueLine, OrderMaterialRequirement
from apps.material_issues.material_flow import pipe_specs
from apps.material_issues.pipe_requirements import sync_pipe_requirement
from apps.material_issues.requirements import build_requirement_specs, sync_order_requirements


PUBLIC_MODE = "PUBLIC_V2"


def json_snapshot(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def _requirements(order, items, *, lock=False):
    task_id = order.schedule.production_task_id
    by_line = {}
    ordinary_items = [item for item in items if item.conversion_snapshot["kind"] != "PIPE"]
    if ordinary_items:
        if lock:
            _, rows, blockers, _ = sync_order_requirements(task_id)
            targets = {str(item.bom_material_line_id) for item in ordinary_items}
            products = {str(item.allocation.processing_item.order_product.schedule_product.product_line_id) for item in ordinary_items}
            relevant = [b for b in blockers if b.get("bom_line_id") in targets
                        or (not b.get("bom_line_id") and b.get("product_line_id") in products)]
            if relevant:
                raise ValidationError({"materials": "订单原料来源尚未就绪。", "blockers": relevant})
            for row in rows:
                for contribution in row.contributions.filter(is_current=True):
                    by_line[contribution.bom_line_id] = row
        else:
            _, specs, _, _ = build_requirement_specs(task_id)
            existing = {r.pk: r for r in OrderMaterialRequirement.objects.filter(pk__in=[s["id"] for s in specs])}
            for spec in specs:
                row = existing.get(spec["id"]) or OrderMaterialRequirement(id=spec["id"],
                    production_task_id=task_id, raw_material=spec["raw_material"], unit=spec["unit"])
                row.required_quantity = spec["required_quantity"]
                for contribution in spec["contributions"]:
                    by_line[contribution["bom_line"].pk] = row
    pipe_items = [item for item in items if item.conversion_snapshot["kind"] == "PIPE"]
    if lock:
        for line_id in sorted({item.bom_material_line_id for item in pipe_items}, key=str):
            by_line[line_id] = sync_pipe_requirement(line_id)
    else:
        product_ids = {item.allocation.processing_item.order_product.schedule_product.product_line_id for item in pipe_items}
        for product_id in product_ids:
            specs, _ = pipe_specs(task_id, product_id)
            existing = {r.pk: r for r in OrderMaterialRequirement.objects.filter(pk__in=[s["id"] for s in specs])}
            for spec in specs:
                row = existing.get(spec["id"]) or OrderMaterialRequirement(id=spec["id"],
                    production_task_id=task_id, product_line_id=product_id,
                    raw_material=spec["raw_material"], unit=spec["unit"])
                row.required_quantity = Decimal(spec["snapshot"]["allowance_pieces"])
                by_line[spec["line"].pk] = row
    return by_line


def _lines(order, items, requirements, raws):
    issue = MaterialIssue(production_task_id=order.schedule.production_task_id, stock_mode=PUBLIC_MODE)
    result = {}
    for item in items:
        requirement = requirements.get(item.bom_material_line_id)
        if requirement is None:
            raise Conflict("当前材料没有有效订单额度，请先核对已确认 BOM。")
        raw = raws[item.conversion_snapshot["raw_material_id"]]
        snapshot = dict(item.conversion_snapshot)
        if snapshot["kind"] == "PIPE":
            frozen = snapshot.get("public_identity")
            identity = validate_public_identity(frozen) if frozen else build_pipe_stock_identity(
                raw_material=raw, raw_bar_length_m=Decimal(snapshot["raw_bar_length_m"]), unit=raw.unit)
            if (str(identity["raw_material_id"]) != str(raw.pk) or str(identity["unit_id"]) != str(raw.unit_id)
                    or identity["raw_bar_length_m"] != Decimal(snapshot["raw_bar_length_m"])):
                raise Conflict("冻结的公共管材身份与发料换算不一致。")
            snapshot["public_identity"] = json_snapshot(identity)
        result[item.pk] = MaterialIssueLine(issue=issue, requirement=requirement, raw_material=raw,
            unit=requirement.unit, requested_quantity=Decimal(item.planned_piece_count if snapshot["kind"] == "PIPE"
                else item.planned_issue_quantity), conversion_snapshot=snapshot)
    return issue, result


def _pool(line):
    identity = line.conversion_snapshot.get("public_identity")
    return (identity["stock_kind"], identity["identity_key"], str(identity["unit_id"])) if identity else (
        "OTHER", str(line.raw_material_id), str(line.raw_material.unit_id))


def _ordinary_balances(lines):
    filters = Q(pk__in=[])
    for line in lines:
        if _pool(line)[0] == "OTHER":
            filters |= Q(raw_material_id=line.raw_material_id, unit_id=line.raw_material.unit_id)
    return MaterialStockBalance.objects.filter(filters, measurement_kind="OTHER", quality="AVAILABLE",
        zone__status="ACTIVE", zone__warehouse__status="ACTIVE", zone__warehouse__warehouse_type="MATERIAL"
    ).select_related("zone__warehouse", "unit").order_by("raw_material_id", "unit_id", "zone_id", "id")


def _stock_rows(context, lines):
    result = defaultdict(list)
    for pool, balances in context["balances"].items():
        result[pool].extend(balances)
    for balance in _ordinary_balances(lines):
        result[("OTHER", str(balance.raw_material_id), str(balance.unit_id))].append(balance)
    return result
