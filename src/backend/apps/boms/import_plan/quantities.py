"""只使用原表明确的单耗、适用件数和单位关系。"""
import re
from decimal import Decimal
from types import SimpleNamespace

from rest_framework.exceptions import ValidationError

from ..batch_quantities import _allocate_batches, compare_batches
from ..hardware_weight import calculate_hardware_weight


def text(value):
    if value is None:
        return None
    return format(value.normalize(), "f") if isinstance(value, Decimal) else str(value)


def product_context(data, questions):
    products = {p["id"]: p for p in data["products"]}
    batches = data["delivery_batches"]
    if not batches:
        return products
    items = [SimpleNamespace(pk=p["id"], quantity=p["quantity"], color_name_snapshot=p["variant"],
                             customer_color_snapshot=p["customer_color"],
                             sales_order_delivery_batch_line_id=p.get("sales_order_delivery_batch_line_id"))
             for p in products.values()]
    breakdown = {key: [] for key in products}
    batch_ids = {key: [] for key in products}
    source = data.get("sales_order_delivery_batch_id") if len(batches) == 1 else None
    for batch in batches:
        if "product_id" in batch:
            parts = {batch["product_id"]: [batch["quantity"]]}
        else:
            # 分别保留原批号。销售交付批只有一个时，按任务产品行的实际份额归属。
            parts = _allocate_batches(items, [SimpleNamespace(**batch)], source)
        if not parts.keys() <= products.keys() or None in parts.values():
            breakdown = dict.fromkeys(products)
            break
        for key, numbers in parts.items():
            if numbers:
                batch_ids[key].append(batch["id"])
                breakdown[key].extend(numbers)
    for key, product in products.items():
        comparison = compare_batches(breakdown, key, product["quantity"], None)
        product["batch_ids"] = batch_ids[key] if comparison.breakdown is not None else None
        product["batch_quantity_breakdown"] = comparison.snapshot()
        product["batch_quantity"] = text(comparison.total)
        if comparison.breakdown is None or comparison.difference:
            questions.append({"code": "BATCH_UNALLOCATED" if comparison.breakdown is None else "BATCH_MISMATCH",
                              "product_id": key, "message": "请核对交货批次的款色归属及合计，暂按本款订单数列用量。"})
    return products


def applicable_products(row, products):
    if row.get("scope") == "UNKNOWN":
        return {}
    if row.get("scope") == "ALL" or ("applies_to" not in row and len(products) == 1):
        ids = products.keys()
    else:
        ids = row.get("applies_to", [])
    subset = row.get("product_quantities")
    if not set(ids) <= products.keys() or (subset and set(subset) != set(ids)):
        return {}
    if subset and any(n > products[key]["quantity"] for key, n in subset.items()):
        return {}
    return {key: subset[key] if subset else p["quantity"] for key, p in products.items() if key in ids}


def convert(row, ask):
    """整根换米由管材模块完成，其单耗/总耗仍是切段数。"""
    original = row["quantity"]
    unit = row["unit"]
    yard = unit.lower() in {"码", "碼", "yd", "yard", "yards"}
    target = row.get("target_unit", "米" if yard else unit)
    if not unit:
        ask("UNIT_MISSING", "请确认计量单位。")
        return None
    if unit == target:
        return unit, original, {}
    if yard and target == "米":
        factor, operation = Decimal("0.9144"), "×"
    elif (unit, target) in (("件", "套"), ("套", "件")) and row.get("pieces_per_set"):
        factor = Decimal(row["pieces_per_set"])
        operation = "÷" if unit == "件" else "×"
    else:
        ask("UNIT_CONVERSION", "请补齐单位换算关系及每套件数。")
        return None
    values, formulas = {}, {}
    for field, amount in original.items():
        if amount is None:
            values[field] = None
            continue
        result = amount * factor if operation == "×" else amount / factor
        if operation == "÷" and result != result.to_integral_value():
            ask("INCOMPLETE_SET", "件数不能组成整套，请确认每套件数和剩余件数。")
            return None
        values[field] = result
        formulas[field] = f"{text(amount)} {unit} {operation} {factor} = {text(result)} {target}"
    return target, values, formulas


def usage_totals(quantity, scope, ask):
    per, total = quantity["per_unit"], quantity["net_total"]
    if per is not None:
        if total is None or per * sum(scope.values()) == total:
            return {key: per * count for key, count in scope.items()}
        ask("USAGE_CONFLICT", "原表总耗与单耗乘适用数量不符，请核对原格及适用范围。")
    elif total is not None and (len(scope) == 1 or total == 0):
        return dict.fromkeys(scope, total)
    elif total is not None:
        ask("USAGE_SCOPE", "仅有整批总耗，请提供单耗或各款用量，不能平均分摊。")
    else:
        ask("USAGE_MISSING", "请核对原表制造用量。")
    return dict.fromkeys(scope)


_NONMETAL = re.compile(
    r"塑料|塑胶|尼龙|橡胶|硅胶|聚乙烯|聚丙烯|聚甲醛|聚氯乙烯|"
    r"(?<![A-Z0-9])(?:PE|HDPE|LDPE|PP|POM|PVC|ABS|PA|PA6|PA66|NYLON|PTFE)(?![A-Z0-9])", re.I,
)


def uses_hardware_weight(row):
    """原表可能将材质与尺寸写在同一格，分区或材质不适用时不推算五金单重。"""
    if row["category"] not in ("五金件", "HARDWARE"):
        return False
    selected = row.get("material_selection", {}).get("attributes", {}).get("material", "")
    material = row.get("material", "") or selected
    if not material:
        material = f"{row['name']} {row.get('specification', '')}"
    return not (_NONMETAL.search(material) or _NONMETAL.search(selected))


def hardware_weight(row, ask):
    params = row.get("hardware_weight_input")
    if not uses_hardware_weight(row):
        if params is not None:
            ask("WEIGHT_INPUT", "五金单重参数与用料分区或材质不符，请核对。")
        return None
    name = row["name"]
    if params is None:
        if "铆钉" in name and re.search(r"GB/?T?\s*873(?!\d)", name + " " + row["specification"], re.I):
            params = {"kind": "RIVET_GB873_STEEL"}
        elif name in ("平垫", "平垫片", "普通平垫圈"):
            params = {"kind": "PLAIN_WASHER"}
        elif "铆钉" in name or "垫片" in name:
            ask("WEIGHT_KIND", "请确认五金件标准、材质和尺寸，不能猜单重。")
            return None
        else:
            return None
    if any(row[k] and params.get(k, row[k]) != row[k] for k in ("material", "specification")):
        ask("WEIGHT_INPUT", "单重参数与用料材质或规格不符，请核对。")
        return None
    try:
        return calculate_hardware_weight({"material": row["material"], "specification": row["specification"],
                                          **params})
    except ValidationError as exc:
        ask("WEIGHT_INPUT", "请核对单重参数，" + "、".join(map(str, exc.detail.values())))
        return None
