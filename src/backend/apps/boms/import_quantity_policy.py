"""新导入按单耗计算，旧 BOM 没有版本标记，仍按原始依据办理。"""
import re
from decimal import Decimal, localcontext

from apps.material_catalog.definitions import packaging_box_colors

from .material_flow_calculations import MaterialFlowValueError, decimal_quantity, positive_integer


PER_UNIT_BASIS = "per_unit_v1"
PER_UNIT_SECTIONS = frozenset(("五金件", "塑料件类", "包材类"))
EMPTY_AMOUNTS = ("total_consumption", "budget_quantity", "purchase_consumption", "total_purchase_quantity")


def unit_only(row):
    return row["role"] == "MATERIAL" and row["category"] in PER_UNIT_SECTIONS


def packing_size(text, supplied=None):
    """只认明确的每箱件数，尺寸、近似单耗及整单预算都不能代替装箱依据。"""
    sizes = {int(v) for v in re.findall(
        r"(?i)(?<![\d.])(\d{1,14})\s*(?:件|张|把|个|pcs?|套)\s*(?:/|／|每)\s*(?:箱|ctn|carton)", text)}
    sizes.update(int(v) for v in re.findall(
        r"(?i)(?:每箱(?:装|入)?|一箱装|装箱数\s*[:：]?)\s*(\d{1,14})\s*(?:件|张|把|个|pcs?|套)", text))
    if supplied is not None:
        sizes.add(supplied)
    return sizes.pop() if len(sizes) == 1 and 0 not in sizes else None


def carton_rate(size):
    with localcontext() as context:
        context.prec = 18
        return Decimal(1) / size


def unit_evidence(unit, rate, applicable, product_quantity):
    return {"purchase_basis": PER_UNIT_BASIS, "unit": unit, "unit_consumption": rate,
            "source_order_quantity": str(applicable), "product_quantity": str(product_quantity)}


def original_text(row):
    raw = row["raw_values"]
    return " ".join(str(v or "") for v in [row.get("part_name"), row.get("specification"), row.get("notes"),
                    *(v for key, v in raw.items() if re.fullmatch("[A-Z]+", key))])


def non_purchase(text):
    text = re.sub(r"(?:非|不|不是|不属|无需)(?:外供|客供|客户供料|客户提供|(?:使用|用|消耗|领用)库存)", "", text)
    return bool(re.search(r"(?:客供|外供|客户供料|客户提供)(?!(?:的)?(?:样品|图纸|样图|色卡|色样|设计稿))|"
                          r"(?:使用|用|消耗|领用)库存|库存供料", text))


def review(plan, row, reason):
    row["raw_values"].setdefault("import_review_reasons", []).append(reason)
    plan.setdefault("calculation_summary", {}).setdefault("import_review", []).append(
        {"row": row["source_row_number"], "name": row["part_name"], "reason": reason})


def apply_workbook_policy(plan, product):
    """直接上传的单款 Excel 在预览和新建时使用同一份数量口径。"""
    for section in plan["sections"]:
        if section["title"] not in PER_UNIT_SECTIONS:
            continue
        for row in section["lines"]:
            raw = row["raw_values"]
            if row.get("component_kind"):
                continue
            text = original_text(row)
            mixed = non_purchase(text) and re.search("部分|不足|自购|余量另购|剩余采购", text)
            if mixed:
                raw.pop("purchase_required", None)
                review(plan, row, "同一行包含多种供料方式，请分开核实单耗及适用件数。")
            elif non_purchase(text):
                raw["purchase_required"] = False
            required = raw.get("purchase_required") is not False
            if section["title"] == "包材类" and carton(row["part_name"]):
                size = packing_size((getattr(product, "packaging_method", "") or "") + " " + text)
                if size:
                    raw["units_per_box"] = str(size)
                    if not row.get("unit_consumption"):
                        row["unit_consumption"] = str(carton_rate(size))
                elif required:
                    review(plan, row, "纸箱缺少唯一的每箱件数，请核实装箱依据。")
            if required and any(re.fullmatch(r"0+(?:\.0+)?", str(row.get(k, "")).strip())
                                for k in ("budget_quantity", "purchase_consumption", "total_purchase_quantity")):
                # 明确零与自购矛盾。须经办人补回单耗或明确不采购，不能清掉零后直接下单。
                row["unit_consumption"] = ""
                review(plan, row, "原表预算或采购为零，请核实供料方式和单耗。")
            if mixed:
                row["unit_consumption"] = ""
            for field in EMPTY_AMOUNTS:
                row[field] = ""
            count = row.get("source_order_quantity") or product.quantity
            row["source_order_quantity"] = str(count)
            raw["workbook_quantity"] = unit_evidence(row["unit"], row["unit_consumption"], count, product.quantity)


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
    stamped = positive_integer(evidence.get("source_order_quantity"), "source_order_quantity")
    if original != order_quantity or count > original or count != stamped:
        raise MaterialFlowValueError("source_order_quantity", "请核对本款订单量及该行的适用件数。")
    return count


def apply_unit_line(line, order_quantity, *, require_complete):
    for field in EMPTY_AMOUNTS:
        setattr(line, field, "")
    if require_complete:
        decimal_quantity(line.unit_consumption, "unit_consumption", places=18, max_digits=32,
                         allow_zero=not line.purchase_required)
        applicable_count(line, order_quantity)
        selection = line.material_selection_snapshot or {}
        if line.purchase_required and line.section.title.strip() == "包材类" and carton(
                selection.get("name") or line.part_name, selection.get("template_key")):
            positive_integer(line.raw_values.get("units_per_box"), "units_per_box")
