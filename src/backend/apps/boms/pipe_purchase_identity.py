"""同一任务的原管判别，同时供 ERP 和便携导入客户端使用。"""
import re
from decimal import Decimal


def _number(value):
    text = str(value or "").strip()
    if not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)", text) or Decimal(text) <= 0:
        return ""
    whole, _, fraction = text.partition(".")
    return ((whole.lstrip("0") or "0") + "." + fraction.rstrip("0")).rstrip(".")


def _dimension(value):
    text = re.sub(r"\s+", "", str(value or "").lower()).removesuffix("毫米").removesuffix("mm").lstrip("φфø∅⌀")
    numbers = [_number(part) for part in re.split("[×x*]", text)]
    return "×".join(numbers) if all(numbers) else ""


def default_raw_bar_length_m(cut, count):
    # 切割总长加50毫米，再向上取整到厘米。
    return Decimal((int(cut) * int(count) + 59) // 10).scaleb(-2)


def pipe_purchase_identity(row):
    if row.get("purchase_required") is False:
        return None
    length = _number(row.get("source_raw_bar_length_m"))
    if not length:
        cut, count = (_number(row.get(key)) for key in ("length_value", "tube_cut_piece_count"))
        if cut.isdigit() and count.isdigit():
            length = _number(default_raw_bar_length_m(cut, count))
        else:
            length = _number(row.get("raw_bar_length_m"))
    if not length:
        return None
    selected = row.get("material_selection") or row.get("material_selection_snapshot") or {}
    if row.get("material_catalog_id"):
        if selected.get("processing_state") != "RAW" or selected.get("scope", "BASE") != "BASE":
            return None
        attrs = selected.get("attributes") or {}
        geometry = (attrs.get("material"), attrs.get("shape"), _dimension(attrs.get("section_size")), _dimension(attrs.get("thickness")))
        if not all(value and value not in {"/", "-", "—"} for value in geometry):
            return None
        key = ("tube", *geometry, length, attrs.get("color") or "", str(selected.get("product_color_id") or ""),
               selected.get("color_card") or "", selected.get("color_code") or "")
        catalog_length = str(attrs.get("length") or "").strip()
        if catalog_length and _number(catalog_length) != length:
            key += ("catalog_length", _number(catalog_length) or catalog_length)
        grade = str(row.get("hardness") or "").strip()
        return key + ("hardness", grade) if grade and grade not in {"/", "-", "—"} else key
    source = row.get("source_inventory_material_id")
    return ("stock", str(source), length) if source else None
