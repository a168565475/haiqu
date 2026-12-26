"""采购提醒按实物汇总。消息定位仍接受原行标识，办理入口沿用各来源路径。"""
from collections import defaultdict
from decimal import Decimal, localcontext

from rest_framework.exceptions import ValidationError

from apps.core.task_products import product_breakdown
from apps.production_tasks.models import ProductionTaskProduct
from .multi_bom_sources import purchase_merge_key
from .tracking_rules import decimal_value, quantity_text


ARRIVAL_FIELDS = (
    "ordered_quantity", "amount", "received_quantity", "accepted_quantity", "pending_quality_quantity",
    "unreceived_quantity", "return_quantity", "ordered_weight_kg", "received_weight_kg", "accepted_weight_kg",
    "pending_quality_weight_kg", "unreceived_weight_kg", "return_weight_kg",
    "ordered_root_count", "received_root_count", "unreceived_root_count",
)
COVERAGE_FIELDS = (
    "required_quantity", "purchased_quantity", "remaining_quantity",
    "required_root_count", "purchased_root_count", "remaining_root_count",
)


def _group_key(row, arrival):
    source = row.get("_source")
    if not source or not row["source_reliable"] or not row["unit"]:
        return row["row_key"]
    try:
        material = purchase_merge_key(source)
    except ValidationError:
        # 历史来源没有完整的收货物料身份时，保留原行。
        return row["row_key"]
    scope = (row["purchase_scope"], row["production_task_id"], material, row["unit"], row["is_history"])
    if arrival:
        return (*scope, row["purchase_order_id"], row["_supplier_id"], row["supplier_name"], row["delivery_date"],
                decimal_value(row.get("unit_price")), (row.get("set_pricing") or {}).get("key"))
    return scope


def _product_sources(row, products):
    snapshot = row.get("_source") or {}
    calculation = snapshot.get("calculation_snapshot") or {}
    items = snapshot.get("source_contributions") or calculation.get("group_source_contributions") or []
    unit = snapshot.get("source_unit_text") or row["unit"] or ""
    shared = snapshot.get("packaging_product_ids") or calculation.get("packaging_product_ids")
    if items:
        sources = [(p["product_line_id"], decimal_value(p.get("required_quantity")), p.get("source_unit_text") or unit)
                   for p in items if (p.get("source_snapshot") or {}).get("purchase_required") is not False]
    elif shared and not row["product_line_id"]:
        # 手填共用包材只有整单数量，不能平均分摊给产品。
        sources = [(pk, None, "") for pk in shared]
    else:
        sources = [(row["product_line_id"], decimal_value(row.get("required_quantity", snapshot.get("required_quantity"))), unit)]
    return [(product, qty, u) for pk, qty, u in sources
            if (product := products.get((row["production_task_id"], str(pk))))]


def _sum(rows, field):
    values = [decimal_value(r.get(field)) for r in rows]
    return quantity_text(sum(values, Decimal(0))) if None not in values else None


def _combine(rows, arrival, products):
    row = dict(rows[0])
    row["_member_keys"] = [r["row_key"] for r in rows]
    entries, actions = [], {}
    for member in rows:
        sources = _product_sources(member, products)
        entries.extend(sources)
        label = "、".join(dict.fromkeys(
            f"{p.line_number} · {p.product_name_snapshot} {p.color_name_snapshot}".strip()
            for p, _, _ in sources))
        for action in member["actions"]:
            key = action["kind"], action["path"]
            actions.setdefault(key, {**action, "source_label": label or member["product_name"]})
    row["actions"] = list(actions.values())
    if entries:
        by_product = {p.pk: p for p, _, _ in entries}
        if any(not unit for _, _, unit in entries):
            entries = [(p, p.quantity, p.unit_name) for p in by_product.values()]
            row["quantity_label"] = "订单量"
        else:
            row["quantity_label"] = "需求数量"
        row["products"] = product_breakdown(entries)
        row["product_name"] = "、".join(dict.fromkeys(p["name"] for p in row["products"]))
        row["product_line_id"] = str(next(iter(by_product))) if len(by_product) == 1 else None
    if len(rows) == 1:
        return row
    for field in ARRIVAL_FIELDS if arrival else COVERAGE_FIELDS:
        row[field] = _sum(rows, field)
    row["material_name"] = "、".join(dict.fromkeys(r["material_name"] for r in rows))
    row["source_bom_line_id"] = None
    if len({r["purchase_group_id"] for r in rows}) > 1:
        row["purchase_group_id"] = None
    risks = {risk["code"]: risk for r in rows for risk in r["risks"] if risk["code"] not in {"ARRIVED", "COVERED"}}
    if risks:
        row["risks"] = sorted(risks.values(), key=lambda item: -item["rank"])
    if arrival:
        row["return_pending"] = any(r["return_pending"] for r in rows)
        return row
    if len({r["group_status"] for r in rows}) > 1:
        row["group_status"] = "部分已建"
    pending = [r for r in rows if decimal_value(r["remaining_quantity"])] or rows
    scheduled = [r for r in pending if r["scheduled"]]
    row["scheduled"] = bool(scheduled)
    for field in ("material_inbound_date", "latest_purchase_date", "purchase_days_remaining"):
        dates = [r[field] for r in scheduled]
        row[field] = min(dates) if dates and None not in dates else None
    for field in ("bom_created_at", "bom_confirmed_at", "bom_purchase_due_at"):
        row[field] = min((r[field] for r in pending if r[field]), default=None)
    return row


def task_tracking_rows(rows, *, arrival):
    groups = defaultdict(list)
    for row in rows:
        groups[_group_key(row, arrival)].append(row)
    # 只向当前已经授权的任务取产品；来源中的产品 ID 不能跨任务拼接。
    products = {(str(p.production_task_id), str(p.pk)): p for p in ProductionTaskProduct.objects.filter(
        production_task_id__in={r["production_task_id"] for r in rows},
    ).select_related("unit")}
    with localcontext() as context:
        context.prec = 64
        return [_combine(members, arrival, products) for members in groups.values()]
