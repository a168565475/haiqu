"""BOM 每次确认留底，再确认时列出改了什么。

只记会让建议采购量变的内容：物料、每件用量、要不要买、订单数量。备注、图片、行的顺序、分区改名、
裁剪明细和两次都不买的行都不算。同一种料只差写法（Φ 和 ∅）也不算。
"""
from decimal import Decimal, InvalidOperation

from apps.core.api.exceptions import Conflict
from apps.material_catalog.snapshots import renamed_catalogs
from apps.material_catalog.writing import compare_key

from .material_attributes import bom_attribute_fields
from .models import BomConfirmation, BomLine, BomStatus


class ChangeReasonRequired(Conflict):
    """确认过的 BOM 又改了。改动清单一起给页面，不用再问一次。"""
    api_error_code = "BOM_CHANGE_REASON_REQUIRED"

    def __init__(self, changes):
        order = next((item for item in changes if item["kind"] == "ORDER_QUANTITY"), None)
        self.error_meta = {
            "changes": changes,
            "suggested_reason": f"订单数量从 {order['before']} 改为 {order['after']}" if order else "",
        }
        super().__init__("这张 BOM 确认过又改了，请写明为什么改。")


def _number(value):
    try:
        number = Decimal(str(value).strip().replace(",", ""))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _plain(value):
    """去掉末尾的 0；不是数字的原样写。"""
    number = _number(value)
    return format(number.normalize(), "f") if number is not None else str(value or "").strip()


def _material(line):
    """物料的比较值和写给人看的文字。目录物料和采购用同一套身份，部位名不算物料。"""
    selected = line.material_selection_snapshot or {}
    fields = {item["key"]: str(item["value"] or "").strip() for item in bom_attribute_fields(line)}
    pipe = line.section.section_type == "PROFILE"
    name = selected.get("name") or ("" if pipe else line.part_name) or line.raw_material or line.part_name
    text = " ".join(dict.fromkeys(filter(None, [name, *(value for key, value in fields.items() if key != "part_name")])))
    if line.material_catalog_id:
        values = {**(selected.get("attributes") or {}),
                  **{key: selected.get(key) for key in ("color_card", "color_code", "color_name", "processing_state",
                                                       "processing_stage", "completed_craft", "semi_kind")}}
        identity = str(line.material_catalog_id)
    else:
        values = {key: value for key, value in fields.items() if key != "part_name" or not pipe}
        identity = ""
    key = [identity, *(f"{field}={compare_key(value, field)}" for field, value in sorted(values.items()) if value),
           str(line.unit or "").strip()]
    return key, text


def _pipe_usage(line):
    raw = line.raw_values or {}
    allowance = ""
    if raw.get("purchase_allowance_mode") == "MANUAL":
        allowance = f"{raw.get('purchase_allowance_rule')}:{raw.get('purchase_allowance_custom_bar_count', '')}"
    return {
        "usage": [
            ["切割长度", _plain(line.cutting_length_mm or line.length_value), "mm"],
            ["每件", _plain(line.pieces_per_product or line.unit_consumption), "支"],
            ["每根切", _plain(line.pieces_per_bar or raw.get("tube_cut_piece_count")), "支"],
            ["整根长", _plain(line.raw_bar_length_m), "米"],
            ["每根重", _plain(raw.get("long_material_unit_weight_kg")), "kg"],
        ],
        # 自动余量跟着订单和别的款走，不是人改的；只比手填的。
        "allowance": [allowance, _plain(raw.get("purchase_allowance_bar_count") or 0)],
    }


def _other_usage(line, bom):
    """采购量由单件用量乘出来的记单件用量，直接填总数的记总数。"""
    from apps.procurement.services import _source_quantity
    quantity, field, _, unit, _ = _source_quantity(line, bom)
    raw = line.raw_values or {}
    if field == "units_per_box":
        return {"usage": [["一份装", _plain(raw.get("units_per_box")), "件"]]}
    usage = []
    pieces = quantity
    if field == "hardware_weight_kg":
        weight = _number(raw.get("unit_material_weight_kg"))
        usage.append(["单个重", _plain(raw.get("unit_material_weight_kg")), "kg"])
        pieces = quantity / weight if quantity and weight and str(line.unit).strip().upper() not in {"KG", "公斤", "千克"} else quantity
        unit = line.unit
    source = line.purchase_consumption if field.startswith("purchase_consumption") else line.unit_consumption
    single = _number(source)
    order = Decimal(bom.order_quantity)
    if single is not None and (field.startswith(("unit_consumption", "purchase_consumption")) or pieces is None
                               or abs(single * order - pieces) <= Decimal("0.01")):
        usage.insert(0, ["每件", _plain(source), unit])
        return {"usage": usage}
    return {"usage": usage, "total": [_plain(pieces) if pieces is not None else "", unit]}


def confirmation_content(bom):
    from apps.procurement.purchase_scope import is_packaging_bom_line
    from apps.procurement.services import _is_purchasable_bom_section
    rows = []
    lines = BomLine.objects.filter(section__bom=bom).select_related("section").order_by("section__line_number", "line_number")
    for line in lines:
        if not _is_purchasable_bom_section(line.section):
            continue
        key, text = _material(line)
        pipe = line.section.section_type == "PROFILE"
        selected = line.material_selection_snapshot or {}
        rows.append({
            "component": str(line.component_identity), "bom_line_id": str(line.pk), "section": line.section.title.strip(),
            "name": (line.part_name if pipe else selected.get("name") or line.part_name) or "未命名物料",
            "material_key": key, "material": text, "purchase": line.purchase_required,
            "packaging": is_packaging_bom_line(line), **(_pipe_usage(line) if pipe else _other_usage(line, bom)),
        })
    return {"order_quantity": _plain(bom.order_quantity), "lines": rows}


def _usage_text(items):
    return "，".join(f"{label} {value} {unit}".strip() for label, value, unit in items if value)


def _full_usage(line):
    items = list(line["usage"])
    if line.get("total"):
        items.append(["共", *line["total"]])
    return _usage_text(items)


def _usage_change(before, after, order_before, order_after):
    old, new = ({item[0]: item for item in line["usage"]} for line in (before, after))
    changed = [label for label in dict.fromkeys([*old, *new]) if (old.get(label) or ["", ""])[1] != (new.get(label) or ["", ""])[1]]
    if len(changed) > 1 and "每根重" in changed:
        changed.remove("每根重")  # 规格或长度改了，重量是跟着算的
    left, right = [old[label] for label in changed if label in old], [new[label] for label in changed if label in new]
    if before.get("allowance") and after.get("allowance"):
        (rule_before, bars_before), (rule_after, bars_after) = before["allowance"], after["allowance"]
        if rule_before != rule_after and bars_before != bars_after:
            left.append(["余量", bars_before, "根"])
            right.append(["余量", bars_after, "根"])
    total_before, total_after = before.get("total"), after.get("total")
    if total_before and total_after:
        was, now = _number(total_before[0]), _number(total_after[0])
        if was != now:
            # 总数只是跟着订单数量一起变的，已经由“订单数量”那一句说了。
            expected = was * order_after / order_before if was is not None and order_before else None
            if expected is None or now is None or abs(expected - now) > Decimal("0.01"):
                left.append(["共", *total_before])
                right.append(["共", *total_after])
    elif total_before or total_after:
        left += [["共", *total_before]] if total_before else []
        right += [["共", *total_after]] if total_after else []
    return (_usage_text(left) or "—", _usage_text(right) or "—") if left or right else None


def _entry(kind, line, before, after):
    # 同一个品名常有几种规格，物料没变的写全，才分得出是哪一行；换料、新增、删除的全称已经在改前改后里。
    full = " ".join(dict.fromkeys((line["name"], line["material"]))) if not line["material"].startswith(line["name"]) else line["material"]
    return {"kind": kind, "material": full if kind in ("USAGE", "PURCHASE") else line["name"], "component": line["component"], "bom_line_id": line["bom_line_id"], "section": line["section"],
            "name": line["name"], "packaging": line["packaging"], "before": before, "after": after}


def _pairs(before, after):
    """先按部件编号配对；删了重加同一种料的配成同一行，不算一删一增。"""
    new_by_component = {line["component"]: line for line in after}
    pairs = [(line, new_by_component.pop(line["component"], None)) for line in before]
    spare = list(new_by_component.values())
    for index, (old, new) in enumerate(pairs):
        if new is not None:
            continue
        same = next((line for line in spare if line["section"] == old["section"] and line["material_key"] == old["material_key"]
                     and line["name"] == old["name"]), None)
        if same:
            spare.remove(same)
            pairs[index] = (old, same)
    return pairs + [(None, line) for line in spare]


def _with_current_writing(content):
    """写法规则后来又统一过的，留底里的比较值按现在的规则再算一遍，只差写法的不算换料。"""
    def current(part):
        field, equals, value = part.partition("=")
        return f"{field}={compare_key(value, field)}" if equals else part
    return {**content, "lines": [
        {**line, "material_key": [line["material_key"][0], *map(current, line["material_key"][1:-1]), *line["material_key"][1:][-1:]]}
        for line in content["lines"]]}


def _with_current_names(before, after):
    """旧品名归档后换成新品名，属性都一样的，不算换料。"""
    before = _with_current_writing(before)
    lines = [*before["lines"], *after["lines"]]
    renamed = renamed_catalogs({line["material_key"][0] for line in lines})
    if not renamed:
        return before, after
    return tuple({**content, "lines": [
        {**line, "material_key": [renamed.get(line["material_key"][0], line["material_key"][0]), *line["material_key"][1:]]}
        for line in content["lines"]]} for content in (before, after))


def compare_contents(before, after):
    changes = []
    if before["order_quantity"] != after["order_quantity"]:
        changes.append({"kind": "ORDER_QUANTITY", "component": "", "bom_line_id": "", "section": "", "name": "订单数量", "material": "订单数量",
                        "packaging": False, "before": before["order_quantity"], "after": after["order_quantity"]})
    orders = Decimal(before["order_quantity"]), Decimal(after["order_quantity"])
    for old, new in _pairs(before["lines"], after["lines"]):
        bought_before, bought_after = bool(old and old["purchase"]), bool(new and new["purchase"])
        if not bought_before and not bought_after:
            continue
        if new is None:
            changes.append(_entry("REMOVED", old, " · ".join(filter(None, (old["material"], _full_usage(old)))), "—"))
        elif old is None:
            changes.append(_entry("ADDED", new, "—", " · ".join(filter(None, (new["material"], _full_usage(new))))))
        elif old["material_key"] != new["material_key"]:
            usage = _usage_change(old, new, *orders) or ("", "")
            changes.append(_entry("REPLACED", new, *(" · ".join(filter(None, pair)) for pair in (
                (old["material"], usage[0]), (new["material"], usage[1])))))
        elif bought_before != bought_after:
            changes.append(_entry("PURCHASE", new, *("要买" if bought else "不买" for bought in (bought_before, bought_after))))
        elif usage := _usage_change(old, new, *orders):
            changes.append(_entry("USAGE", new, *usage))
    return changes


def keep_confirmed_content(bom):
    """上线前就确认的 BOM 没有留底：第一次要改它之前，先把现在的内容存成起点。"""
    if bom.status == BomStatus.VERIFIED and not bom.confirmations.exists():
        BomConfirmation.objects.create(
            bom=bom, confirmed_by_employee_id=bom.confirmed_by_employee_id,
            confirmed_at=bom.confirmed_at or bom.updated_at, content=confirmation_content(bom))


def _previous_confirmation(bom):
    """同一款产品上一次确认的内容。订单改数量会复制出新版本，所以跨版本找。"""
    from .models import Bom
    older = Bom.objects.filter(product_line_id=bom.product_line_id, status=BomStatus.VERIFIED).exclude(pk=bom.pk)
    if latest := older.order_by("-version_number", "-id").first():
        keep_confirmed_content(latest)
    return BomConfirmation.objects.filter(bom__product_line_id=bom.product_line_id).order_by("-created_at", "-id").first()


def record_confirmation(bom, *, reason, actor_employee, confirmed_at):
    """和上一次确认比。有改动就必须有原因；没改动只更新底稿，不算一次修改。"""
    content = confirmation_content(bom)
    previous = _previous_confirmation(bom)
    changes = compare_contents(*_with_current_names(previous.content, content)) if previous else []
    reason = (reason or "").strip()
    if changes and not reason:
        raise ChangeReasonRequired(changes)
    return BomConfirmation.objects.create(
        bom=bom, confirmed_by_employee=actor_employee, confirmed_at=confirmed_at, content=content, changes=changes,
        reason=reason if changes else "")


def change_records(**filters):
    """带改动的确认记录，新的在前。"""
    return BomConfirmation.objects.filter(**filters).exclude(changes=[]).select_related(
        "bom__product_line", "confirmed_by_employee").defer("content").order_by("-created_at", "-id")


def present_change_record(record):
    product = record.bom.product_line
    return {
        "id": record.pk, "bom_id": record.bom_id, "product_line_id": product.pk,
        "product_name": " ".join(filter(None, (product.product_name_snapshot, product.color_name_snapshot))),
        "confirmed_at": record.confirmed_at, "recorded_at": record.created_at,
        "employee_name": record.confirmed_by_employee.display_name if record.confirmed_by_employee_id else "",
        "reason": record.reason, "changes": record.changes,
    }
