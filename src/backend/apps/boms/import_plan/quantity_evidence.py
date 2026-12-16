"""检查计划中的显式零、采购归属、换算展示和管材单重。"""
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from rest_framework.exceptions import ValidationError

from apps.reference_data.tube_formulas import calculate_tube_metrics, get_tube_formula_group

from ..import_quantity_policy import unit_only
from .checks import number
from .service import purchase_key


def yards(unit):
    return unit.lower() in {"码", "碼", "yard", "yards", "yd"}


def conversion(row, line):
    original = {k: v for k, v in row["quantity"].items() if v is not None}
    context = {"source": {"unit": "码", "nonempty_quantities": original}, "draft": {"unit": line["unit"]},
               "_actual": {"formulas": line["conversions"]}}
    receipt = row.get("conversion_receipt")
    if not receipt or not original:
        return dict(context, _unknown="缺少向经办人展示原码数和换算米数的凭据")
    quote, shown = receipt["quote"], receipt["presented_quantities"]
    context["_actual"]["displayed"] = shown
    amounts = defaultdict(set)
    for value, unit in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(码|碼|yd|yards?|米|m)(?![a-z])", quote, re.I):
        amounts["码" if yards(unit) else "米"].add(number(value))
    if (receipt["sheet"] != row["sheet"] or receipt["cell"] != row["cell"]
            or not original.keys() <= shown.keys() or not set(original.values()) <= amounts["码"]
            or not {number(n) for n in shown.values()} <= amounts["米"]
            or receipt["factor"] not in {number(n) for n in re.findall(r"\d+(?:\.\d+)?", quote)}):
        return dict(context, _unknown="换算凭据与此原格、原值或展示值不对应")
    context["conversion"] = {"factor": receipt["factor"], "prompt_shown": True, "presented_quantities": shown}
    return context


def quantities(row, line, purchases):
    for field, value in row["quantity"].items():
        if unit_only(row) and field != "per_unit":
            continue
        if value != 0:
            continue
        purchase = field.startswith("purchase_")
        cell = row.get("purchase_cell", row["cell"]) if field == "purchase_total" else row["cell"]
        target = purchases[0] if purchase and len(purchases) == 1 else line
        draft = {"quantity_scope": field}
        if field in target:
            draft["quantity"] = target[field]
        yield "R07", dict(line, field=field, cell=cell), {
            "source": {"value_origin": "explicit", "quantity_scope": field, "quantity": 0},
            "draft": draft, "_unknown": "计划中缺少同口径的数量" if field not in target else None,
        }, "原格明确写零，须在同一用量字段保留零"
    if yards(row["unit"]) and line["unit"] == "米":
        yield "R09", dict(line, field="conversion_receipt"), conversion(row, line), "按 0.9144 逐项核对回执"


def fabric_purchases(rows, plan):
    # 先按实际采购格分组。款色展开行、部位、裁片不增加采购所有者。
    refs = defaultdict(set)
    groups, owners, children = defaultdict(list), defaultdict(list), defaultdict(set)
    for p in plan["purchases"]:
        owners[purchase_key(rows[p["source_indices"][0]])].append(p)
    for line in plan["lines"]:
        if line["role"] == "MATERIAL":
            continue
        i = line["source_index"]
        row = rows[i]
        target = row.get("links", {}).get("fabric_source_row")
        linked = refs[line["product_id"], line["sheet"], target]
        if line["purchase_required"] or any(row["quantity"][k] for k in ("purchase_per_unit", "purchase_total")):
            linked.add(i)
            children[purchase_key(row)].add(i)
    for line in plan["lines"]:
        if line["role"] != "MATERIAL":
            continue
        row = rows[line["source_index"]]
        key = purchase_key(row)
        location = line["product_id"], line["sheet"], line["source_row"]
        if (line["category"] == "面料类" or location in refs) and line["purchase_required"] is not False:
            groups[key].append(line)
            children[key].update(refs.get(location, ()))
    for key, lines in groups.items():
        first = lines[0]
        row = rows[first["source_index"]]
        source = row["quantity"]["purchase_total"]
        purchase = owners[key]
        actual = purchase[0] if len(purchase) == 1 else {}
        unknown = None
        if not row.get("purchase_cell") or source is None:
            unknown = "缺少可核对的面料采购原格或采购总量"
        elif not purchase or first["purchase_required"] is None:
            unknown = "采购归属或供料方式尚未确定"
        elif actual and set(actual["product_quantities"]) != {line["product_id"] for line in lines}:
            unknown = "共用面料的款色范围不完整"
        elif yards(row["unit"]) and actual.get("unit") == "米":
            source *= Decimal("0.9144")
        elif actual and actual["unit"] != row["unit"]:
            unknown = "原采购量和计划单位未对齐"
        point = dict(first, field="purchase_total", cell=key[1])
        if len({line["product_id"] for line in lines}) > 1:
            point["product_id"] = None
        yield "R08", point, {
            "group": {"role": "面料采购", "purchase_owner_count": len(purchase),
                      "child_purchase_count": len(children[key]), "source_purchase": source,
                      "saved_purchase": actual.get("purchase_total")}, "_unknown": unknown,
        }, "共用面料按整批原格采购一次，裁片和部位不另记采购"


MEASURE = re.compile("实测|称重|秤重|实称|过磅|手填")
OBJECTS = {"切段": "切段|切后|切管|成品管", "整根": "整根|原管|长料|原长管"}


def measurement(text, label):
    """只接受原文明确写明单支称重对象、数值和单位的记录。"""
    values = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(kg|千克|公斤|克|g)(?![a-z])", text, re.I)
    objects = [name for name, pattern in OBJECTS.items() if re.search(pattern, text)]
    if (not MEASURE.search(text) or objects != [label] or len(values) != 1
            or not re.search(r"单重|单根|单支|每根|每支|每段|每件|[／/]\s*[支根段件]", text)
            or re.search(r"合计|总重|多支|[2-9]\s*支|反推|理论|估计|待核|公式|手填|[非未无](?:实测|称重)", text)):
        return None
    value, unit = values[0]
    kg = number(value) / (1000 if unit.lower() in {"克", "g"} else 1)
    return kg.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def formula_weight(row, length, snapshots):
    attrs = row.get("material_selection", {}).get("attributes", {})
    material = attrs.get("material") or row["material"]
    if (not length or not re.search("铁|钢", material) or "铝" in material + row.get("source_material", row["source_text"])
            or not all(attrs.get(k) for k in ("shape", "section_size", "thickness"))):
        return None
    try:
        group = get_tube_formula_group(attrs["shape"])
        result = calculate_tube_metrics(shape=attrs["shape"], specification=attrs["section_size"],
                                        thickness=attrs["thickness"], length_mm=length, formula=snapshots.get(group))
    except ValidationError:
        return None
    # 同一次核对的切段、整根及其他款必须使用相同版本。
    snapshots[group] = result["formula_snapshot"]
    return result["purchase_unit_weight_kg"]


def tube_weights(row, line, purchases, snapshots):
    text = row["source_text"]
    other = re.search("氧化|电镀|镀锌|镀铬|不喷塑|免喷塑|本色无处理|无表面处理", text)
    spray = re.search(r"(?<!不)(?<!免)喷塑|喷粉|喷涂|粉末涂装", text)
    if spray or not other:
        color = row.get("tube_coating_color")
        unknown = None
        if not spray or other:
            unknown = "管材表面处理待核，无法确定是否适用喷塑色"
        elif "tube_coating_color" not in row:
            unknown = "未提供喷塑色字段"
        yield "R19", dict(line, field="tube_coating_color"), {
            "draft": {"filled": color not in (None, "", "/", "-", "—")},
            "_actual": color, "_expected": "填写适用的喷塑色", "_unknown": unknown,
        }, "核对管材喷塑色"
    pipe = row.get("pipe", {})
    bar = number(purchases[0].get("raw_bar_length_m")) if len(purchases) == 1 else None
    bar = bar or pipe.get("source_raw_bar_length_m")
    for key, label, length in (("cut", "切段", pipe.get("cutting_length_mm")), ("bar", "整根", bar and bar * 1000)):
        weight = row.get("tube_weights", {}).get(key, {})
        point = dict(line, field=f"tube_weights.{key}.unit_weight_kg", cell=weight.get("cell", row["cell"]))
        draft = {"edit_partition": "管材类"}
        if "unit_weight_kg" in weight:
            draft["unit_weight"] = weight["unit_weight_kg"]
        sources = [weight["measurement_text"]] if weight.get("measurement_text") else []
        for note in re.split("[，,;；。\n]", text):
            objects = [name for name, pattern in OBJECTS.items() if re.search(pattern, note)]
            if MEASURE.search(note) and (not objects or label in objects):
                sources.append(note)
        if sources:
            readings = {measurement(source, label) for source in sources}
            if len(readings) != 1 or not all(readings):
                for code in ("R13", "R14"):
                    yield code, point, {"draft": draft, "_unknown": f"{label}称重对象、数值或单位不明确"}, "核对实测依据"
                continue
            yield "R13", point, {"draft": draft, "measure": {"status": "可靠", "same_object_value": readings.pop()}}, (
                f"按同一{label}实测单重核对千克数")
            continue
        base = {"draft": draft, "measure": {"status": "无可靠实测"}}
        yield "R13", point, base, f"没有{label}实测记录"
        expected = formula_weight(row, length, snapshots)
        if expected is None:
            base = dict(base, _unknown=f"{label}的材质、几何参数、长度或适用 ERP 公式缺少依据")
        else:
            base = dict(base, formula={"applicable": True, "erp_result": expected})
        yield "R14", point, base, f"按当前 ERP 公式复算{label}单重（千克）"
