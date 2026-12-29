from decimal import Decimal

from rest_framework.exceptions import ValidationError


def line_set_pricing(line):
    return (line.calculation_snapshot or {}).get("set_pricing")


def whole_order_pricing(pricing):
    """这一样料整单一口价：借用套价的存法，自己就是一套、数量固定为 1，单价就是总价。数量只用来收货。"""
    return isinstance(pricing, dict) and pricing.get("whole_order") is True


def material_calculation_snapshot(snapshot):
    return {key: value for key, value in snapshot.items()
            if key not in ("set_pricing", "set_pricing_review", "group_source_contributions")}


def apply_set_pricing(line, submitted):
    """物料数量仍走收货单位。套价只计在组内指定行，物料本身没有散买价。"""
    from .services import _money

    pricing = submitted.get("set_pricing", line_set_pricing(line))
    if (pricing or line.unit_price is not None) and "set_pricing_review" in (line.calculation_snapshot or {}):
        line.calculation_snapshot = dict(line.calculation_snapshot)
        del line.calculation_snapshot["set_pricing_review"]
    if not pricing:
        if line_set_pricing(line):
            line.calculation_snapshot = dict(line.calculation_snapshot)
            del line.calculation_snapshot["set_pricing"]
        return
    if not line.purchase_group_line_id:
        raise ValidationError({"lines": "只有从采购单创建的材料批次可以按套采购。"})
    if line.unit_price is not None:
        label = "按整单计价" if whole_order_pricing(pricing) else "按套计价"
        raise ValidationError({"lines": f"第 {line.line_number} 行已{label}，请清空单件价格。"})
    if not line.actual_purchase_quantity:
        label = "按整单计价的材料" if whole_order_pricing(pricing) else "套餐材料"
        raise ValidationError({"lines": f"第 {line.line_number} 行{label}须填写实际采购数量。"})
    if whole_order_pricing(pricing):
        _check_whole_order(line, pricing)
    whole = {"whole_order": True} if whole_order_pricing(pricing) else {}
    pricing = {**whole, "anchor_id": str(pricing["anchor_id"]), "quantity": pricing["quantity"],
               "unit_price": format(Decimal(pricing["unit_price"]), ".4f")}
    line.calculation_snapshot = {**(line.calculation_snapshot or {}), "set_pricing": pricing}
    line.amount = (_money(pricing["quantity"] * Decimal(pricing["unit_price"]))
                   if str(line.purchase_group_line_id) == pricing["anchor_id"] else Decimal("0"))


def _check_whole_order(line, pricing):
    from .purchase_scope import is_packaging_material

    if not is_packaging_material(line.material_selection_snapshot, line.section_type_snapshot,
                                 line.section_title_snapshot, line.category_snapshot):
        raise ValidationError({"lines": f"第 {line.line_number} 行不是包材，不能按整单计价。"})
    price = Decimal(pricing["unit_price"])
    if str(pricing["anchor_id"]) != str(line.purchase_group_line_id) or pricing["quantity"] != 1:
        raise ValidationError({"lines": f"第 {line.line_number} 行整单计价只能填这一样包材自己的总价。"})
    if price != price.quantize(Decimal("0.01")):
        raise ValidationError({"lines": f"第 {line.line_number} 行整单价最多两位小数。"})


def validate_set_members(lines):
    groups = {}
    for line in lines:
        pricing = line_set_pricing(line)
        if pricing:
            groups.setdefault(pricing["anchor_id"], []).append(line)
    for anchor_id, members in groups.items():
        if whole_order_pricing(line_set_pricing(members[0])) and len(members) == 1:
            continue
        if len(members) < 2 or not any(str(line.purchase_group_line_id) == anchor_id for line in members):
            raise ValidationError({"lines": "每套须包含发起行和至少一个其他部件，请重新选择套餐材料。"})
        first = members[0]
        for line in members[1:]:
            if (line_set_pricing(line) != line_set_pricing(first) or line.supplier_id != first.supplier_id
                    or line.delivery_date != first.delivery_date):
                raise ValidationError({"lines": "同一套餐的套数、套价、供应商和交期必须一致。"})


def set_sheet_fields(line, anchors):
    pricing = line_set_pricing(line)
    if not pricing:
        return {}
    anchor = anchors[pricing["anchor_id"]]
    is_anchor = anchor.pk == line.pk
    quantity = format(line.actual_purchase_quantity, "f")
    if whole_order_pricing(pricing):
        return {"set_pricing": pricing, "is_set_anchor": True, "set_line_number": line.line_number,
                "physical_quantity": quantity, "physical_unit": line.source_unit_text,
                "quantity": quantity, "unit": line.source_unit_text, "price_unit": "整单", "unit_price": ""}
    return {
        "set_pricing": pricing, "is_set_anchor": is_anchor,
        "set_line_number": anchor.line_number,
        "physical_quantity": quantity, "physical_unit": line.source_unit_text,
        "quantity": str(pricing["quantity"]) if is_anchor else quantity,
        "unit": "套" if is_anchor else line.source_unit_text,
        "price_unit": "元/套" if is_anchor else "已含套价",
        "unit_price": pricing["unit_price"] if is_anchor else "",
    }


def sheet_whole_order(line):
    """采购单上这一行按整单计价：数量照写，单价那格写“整单”，金额就是总价。"""
    return whole_order_pricing(line.get("set_pricing"))


def sheet_set_description(line):
    if not line.get("set_pricing") or sheet_whole_order(line):
        return ""
    label = f"套餐 {line['set_line_number']}"
    quantity = format(Decimal(line["physical_quantity"]), "f")
    if "." in quantity:
        quantity = quantity.rstrip("0").rstrip(".")
    return f"{label} · 实物 {quantity} {line['physical_unit']}" if line["is_set_anchor"] else f"{label} · 已含套价"
