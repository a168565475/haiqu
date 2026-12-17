"""将有权限的子凭证还原为当时的整单收发。独立批次绝不按日期推测归属。"""
from collections import defaultdict
from decimal import Decimal

from apps.core.delivery_reminders import matching_reminder
from apps.core.task_products import product_detail
from .plan_models import SewingGroupRecord


def combined_reminder(reminders, follow_up="ALL", owner=""):
    """同一催办日、动作和对象可加总。不同交期仍优先呈现最紧急的一组。"""
    selected = matching_reminder(reminders, follow_up, owner)
    if not selected:
        return None
    fields = ("action", "owner", "due", "unit", "status", "label")
    matches = [item for item in reminders if item and all(item[k] == selected[k] for k in fields)]
    if len(matches) == 1:
        return selected
    amount = None
    if all(item["quantity"] is not None for item in matches):
        amount = format(sum(Decimal(str(item["quantity"])) for item in matches), "f")
    return {**selected, "quantity": amount, "reference": "、".join(dict.fromkeys(item["reference"] for item in matches))}


def movement_source(plan, record, factory_id, snapshot, kind):
    # 管材沿用喷塑后的库存身份；车缝和丝印按部位/裁片合看，各款色数量仍来自实际凭证。
    if kind == "TUBE":
        identity = (snapshot.get("public_output_identity") or {}).get("identity_key")
        attributes = (identity or snapshot.get("component_identity") or plan.pk, snapshot.get("cutting_length_mm"),
                      snapshot.get("thickness"), snapshot.get("spray_color"), snapshot.get("material"))
    elif kind == "MATERIAL":
        attributes = (snapshot.get("material_key"), snapshot.get("color"), snapshot.get("material"))
    else:
        attributes = (snapshot.get("parent_name"), snapshot.get("fabric_material"),
                      snapshot.get("fabric_specification"), snapshot.get("material"))
    return {
        "_root": plan.sewing_group_id or plan.pk, "_plan": plan.pk, "_record": record.pk,
        "_product": plan.product_line, "_factory": factory_id, "order_number": plan.public_order_number,
        "_shape": (kind, snapshot.get("specification") or "未知", *attributes),
    }


def grouped_movements(rows, direction, *, powder=False):
    roots = {row["_root"] for row in rows if "_root" in row}
    records = SewingGroupRecord.objects.filter(
        order_id__in=roots, kind=direction.upper(), voided_at__isnull=True,
    ).only("order_id", "product_records", "record_number", "business_date", "created_at")
    links = {(rec.order_id, part["plan_id"], part["record_id"]): rec
             for rec in records for part in rec.product_records}
    groups = defaultdict(list)
    for row in rows:
        if "_root" not in row:
            groups[row["id"]].append(row)
            continue
        record = links.get((row["_root"], str(row["_plan"]), str(row["_record"])))
        if record:
            row["_child_voucher"] = row["voucher_number"]
            row.update(voucher_number=record.record_number, created_at=record.created_at)
        key = (row["_root"], record.pk if record else row["_record"], row["task_number"], row["business_date"],
               row["_factory"], row["_shape"], row.get("part_name") or row.get("item_name"), row["unit"],
               row.get("process"), row.get("direct_transfer"), row.get("_deadline"))
        groups[key].append(row)
    result = []
    for members in groups.values():
        if "_product" not in members[0]:
            result.extend(members)
            continue
        members.sort(key=lambda r: (r["_product"].line_number, r["id"]))
        row = dict(members[0])
        row["quantity"] = sum(r["quantity"] for r in members)
        if powder:
            reminders = {r["_responsibility"]: r["reminder"] for r in members}
            row["reminder"] = combined_reminder(list(reminders.values()))
            # 链接只指向已获授权的成员，优先使用总单。
            row["order_id"] = next((r["order_id"] for r in members if r["order_id"] == r["_root"]), row["order_id"])
        details = {}
        for item in members:
            product = item["_product"]
            detail = details.setdefault(product.pk, product_detail(product, 0, row["unit"]))
            detail["quantity"] = format(Decimal(detail["quantity"]) + item["quantity"], "f")
            if number := item.get("_child_voucher"):
                detail["voucher"] = "、".join(dict.fromkeys([*filter(None, detail["voucher"].split("、")), number]))
        row["products"] = list(details.values())
        result.append(row)
    return result
