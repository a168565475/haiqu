"""新导入按单耗计算，旧 BOM 没有版本标记，仍按原始依据办理。"""
from apps.material_catalog.definitions import packaging_box_colors

from .material_flow_calculations import MaterialFlowValueError, positive_integer


PER_UNIT_BASIS = "per_unit_v1"
PER_UNIT_SECTIONS = frozenset(("五金件", "塑料件类", "包材类"))


def per_unit_import(line):
    evidence = (line.raw_values or {}).get("workbook_quantity") or {}
    return (line.section.title.strip() in PER_UNIT_SECTIONS and isinstance(evidence, dict)
            and evidence.get("purchase_basis") == PER_UNIT_BASIS)


def carton(name, template=""):
    # 箱唛、纸箱贴等仍是按件用的普通包材。
    return template == "CARTON" or ("箱" in name and bool(packaging_box_colors(template or "PACKAGING_GENERAL", name)))


def applicable_count(line, order_quantity):
    """保留同款分包装的适用件数。产品数量变过时不得沿用旧范围。"""
    evidence = line.raw_values["workbook_quantity"]
    original = positive_integer(evidence.get("product_quantity"), "product_quantity")
    count = positive_integer(line.source_order_quantity, "source_order_quantity")
    if original != order_quantity or count > original or str(count) != evidence.get("source_order_quantity"):
        raise MaterialFlowValueError("source_order_quantity", "请核对本款订单量及该行的适用件数。")
    return count
