"""BOM 目录检索专用。仅比较受支持的完整规格，保留目录选项原文。"""

import re
from decimal import Decimal
from unicodedata import normalize

from ..tube_dimensions import SHAPES, tube_shape

NUMBER = r"[0-9]{1,8}(?:\.[0-9]{1,6})?"
MARK = r"[φфø∅⌀]?"
DIMENSIONS = re.compile(
    rf"(?P<before>配|内径|外径|宽度?|厚度?|椭圆管|扁圆管|圆管|方管|矩形管|扁管|d形管)?\s*"
    rf"(?P<metric>m)?(?P<values>{MARK}\s*{NUMBER}(?:\s*([*×x✕/])\s*{MARK}\s*{NUMBER}){{0,3}})"
    rf"\s*(?P<unit>mm|毫米|cm|厘米|m|米|d)?\s*(?P<after>宽度?|厚度?|椭圆管|扁圆管|圆管|方管|矩形管|扁管|d形管)?"
)
SPEC_FIELDS = {"specification", "size", "tube_size", "thread", "fabric_spec", "width"}
FACTORS = {"mm": 1, "cm": 10, "m": 1000}


def _clean(value):
    return normalize("NFKC", value).strip().casefold()


def unit_key(value, category):
    key = _clean(value)
    if key in {"pc", "pcs", "个"}:
        return "个"
    if key == "m":
        return "米"
    if key == "支" and category in {"TUBE", "管材类"}:
        return "根"
    return key


def _number(value):
    return format(Decimal(value).normalize(), "f")


def parse_specification(text):
    """无单位和有单位分开记录。斜杠保留段界，不能把分数当乘号。"""
    text = _clean(text)
    text = re.sub(r"^(?:材料)?厚(?:度)?\s*[:：]\s*", "厚", text)
    match = DIMENSIONS.fullmatch(text)
    if not match:
        return None
    raw = match["values"]
    sizes = [_number(n) for n in re.findall(NUMBER, raw)]
    if "0" in sizes:
        return None
    before, after = match["before"] or "", match["after"] or ""
    if before and after and not (before == "配" and after in SHAPES):
        return None
    qualifier = after or before
    qualifier = {"宽": "宽度", "厚": "厚度"}.get(qualifier, qualifier)
    unit = match["unit"] or ""
    unit = {"毫米": "mm", "厘米": "cm", "米": "m"}.get(unit, unit)
    if match["metric"] and (unit not in ("", "mm") or qualifier or re.search(r"[φфø∅⌀]", raw)):
        return None
    if "/" in raw and (len(sizes) != 3 or raw.count("/") != 1 or not re.fullmatch(
            rf"{MARK}\s*{NUMBER}\s*/\s*{MARK}\s*{NUMBER}\s*[*×x✕]\s*{MARK}\s*{NUMBER}", raw)):
        return None
    if unit == "d" and (qualifier or re.search(r"[φфø∅⌀/]", raw)):
        return None
    kind = "thread" if match["metric"] else "denier" if unit == "d" else "dimension"
    return {"kind": kind, "dimensions": sizes, "unit": unit, "qualifier": qualifier,
            "split": "/" in raw}


def _same(a, b, default_unit=""):
    if not a or not b or any(a[key] != b[key] for key in ("kind", "split", "qualifier")):
        return False
    left, right = a["unit"] or default_unit, b["unit"] or default_unit
    if left == right:
        return a["dimensions"] == b["dimensions"]
    if left not in FACTORS or right not in FACTORS:
        return False
    return ([Decimal(n) * FACTORS[left] for n in a["dimensions"]] ==
            [Decimal(n) * FACTORS[right] for n in b["dimensions"]])


def _tube_options(spec, values):
    """圆管的直径与壁厚分项维护，截面尺寸只能取自对应形状的子选项。"""
    if not spec or spec["kind"] != "dimension" or spec["split"] or spec["unit"] not in ("", "mm"):
        return []
    dims = spec["dimensions"]
    shape = tube_shape(dims[:-1], dims[-1], spec["qualifier"].replace("d形管", "D形管"))
    if shape not in SHAPES:
        return []
    sizes = "*".join(dims[:-1])
    shapes = {v["id"] for v in values if v["field_key"] == "shape" and v["value"] == shape}
    sections = [v for v in values if v["field_key"] == "section_size" and v.get("parent_id") in shapes
                and same_attribute_value(sizes, v["value"], "TUBE", "section_size")]
    thickness = [v for v in values if v["field_key"] == "thickness"
                 and same_attribute_value(dims[-1], v["value"], "TUBE", "thickness")]
    return [{"shape": shape, "section_size": s["value"], "thickness": t["value"]}
            for s in sections for t in thickness]


def _separate(text, values):
    """仅拆出在本档案中唯一、完整且独立出现的材质或颜色，未识别文字留在规格里。"""
    attrs = {}
    while True:
        found = re.fullmatch(r"(.+?)(?:\s*/\s*|\s+)([^/\s]+)", text)
        if not found:
            break
        tokens = [v for v in values if v["field_key"] in ("material", "color", "surface_finish")
                  and _clean(v["value"]) == _clean(found[2])]
        if len(tokens) != 1 or tokens[0]["field_key"] in attrs:
            break
        token = tokens[0]
        attrs[token["field_key"]] = token["value"]
        text = found[1].strip()
    return text, attrs


def same_attribute_value(left, right, category, field):
    """比较同一字段内的写法。保留目录值，不能把门幅、直径、壁厚或螺纹相互替代。"""
    if _clean(left) == _clean(right):
        return True
    if field not in SPEC_FIELDS | {"thickness", "section_size", "length"}:
        return False
    query, option = parse_specification(left), parse_specification(right)
    if not query or not option:
        return False
    if (category == "HARDWARE" and field == "specification"
            and "厚度" in (query["qualifier"], option["qualifier"])):
        # 五金常把“厚1.5”维护成规格栏的“1.5mm”。另一侧若仅有裸数字，不能排除型号。
        if any(not item["qualifier"] and not item["unit"] for item in (query, option)):
            return False
        field = "thickness"
    if field in ("thickness", "width"):
        label = "厚度" if field == "thickness" else "宽度"
        for item, text in [(query, left), (option, right)]:
            if (item["kind"] != "dimension" or len(item["dimensions"]) != 1
                    or item["qualifier"] not in ("", label) or re.search(r"[φфø∅⌀]", _clean(text))):
                return False
            item["qualifier"] = ""
    elif field == "tube_size":
        for item in (query, option):
            if item["qualifier"] == "配":
                item["qualifier"] = ""
    unit = "mm" if field == "thickness" or (category in ("TUBE", "PLASTIC", "HARDWARE")
                                             and field != "length") else ""
    return _same(query, option, unit)


def _tube_parts(part):
    # 规格和厚度可分两格，必须都带齐；不得把“16/22”猜成外径和厚度。
    pair = re.fullmatch(r"(.+?)\s*[/×*x✕]\s*(厚度?\s*" + NUMBER + r"\s*(?:mm|毫米)?)", _clean(part))
    if pair:
        size = parse_specification(pair[1])
        if size and size["kind"] == "dimension" and not size["split"] and size["unit"] in ("", "mm"):
            wall = parse_specification(pair[2])
            if wall:
                return {**size, "dimensions": size["dimensions"] + wall["dimensions"], "unit": "mm"}
    return parse_specification(part)


def compare_specification(text, candidate):
    values = [v for v in candidate["values"] if v.get("selectable", True)]
    category = candidate["category_key"]
    fields = [v for v in values if v["field_key"] in SPEC_FIELDS]
    exact = [{v["field_key"]: v["value"]} for v in fields if _clean(v["value"]) == _clean(text)]
    part, extra = (text, {}) if exact else _separate(text, values)
    spec = _tube_parts(part) if category == "TUBE" else parse_specification(part)
    options = exact
    if not options:
        if category == "TUBE":
            options = [{**valueset, **extra} for valueset in _tube_options(spec, values)]
        else:
            if spec and spec["qualifier"] == "厚度" and (spec["unit"] or _clean(part).startswith("厚")):
                fields = [v for v in values if v["field_key"] == "thickness"
                          or (category == "HARDWARE" and v["field_key"] == "specification")]
            options = [{v["field_key"]: v["value"], **extra} for v in fields
                       if same_attribute_value(part, v["value"], category, v["field_key"])]
    if len(options) == 1:
        status, reason = ("exact", "规格原文相符") if exact else ("equivalent", "规格拆分或尺寸换算后相符")
    elif options:
        status, reason = "ambiguous", "多个规格选项相符，需核对具体选项"
    elif not spec:
        status, reason = "unparsed", "未能完整拆分规格，请核实原文和附加要求"
    elif category == "TUBE":
        status, reason = "mismatch", "截面形状、所属规格或壁厚未同时匹配"
    elif not fields:
        status, reason = "mismatch", "该目录没有可用规格选项"
    else:
        status, reason = "mismatch", "尺寸、单位、方向或规格类型不符"
    return {"status": status, "reason": reason, "parsed": spec, "options": options}


def display_specification(candidate):
    """没有唯一匹配时仅展示目录的原选项，不拼装成一个虚构的规格。"""
    options = candidate.get("spec_match", {}).get("options", [])
    if len(options) == 1:
        return " / ".join(options[0].values())
    fields = SPEC_FIELDS | {"section_size", "model", "thickness"}
    specs = list(dict.fromkeys(
        value["value"] for value in candidate.get("values", [])
        if value["field_key"] in fields and value.get("selectable", True) and value["value"]
    ))
    return "、".join(specs[:3]) + ("…" if len(specs) > 3 else "")


def plausible_attribute_alias(source, value):
    """新写法只解释一个词。已知尺寸、数字、方向或组合条件不能被一个手工对照盖掉。"""
    left, right = _clean(source), _clean(value)
    if (not left or left in ("-", "—") or re.search(r"[/,、;|\s]", left)
            or parse_specification(left)):
        return False
    if re.findall(NUMBER, left) != re.findall(NUMBER, right):
        return False
    for marker in ("内径", "外径", "厚", "宽", "勾面", "毛面", "加厚", "加密", "mm", "cm", "毫米", "厘米"):
        if marker in left and marker not in right:
            return False
    return True


def _by_template(text, candidate):
    """部分带类把宽度维护在规格栏。只在模板和方向可验证时用这条对照。"""
    result = compare_specification(text, candidate)
    if result["options"] or candidate.get("category_key") != "AUXILIARY":
        return result
    spec = result["parsed"]
    if not spec or spec["qualifier"] != "宽度" or not spec["unit"]:
        return result
    values = [v for v in candidate["values"] if v.get("selectable", True)]
    part, extra = _separate(text, values)
    tape = candidate.get("template_key") == "TAPE"
    strip = candidate.get("template_key") == "AUXILIARY_GENERAL" and extra.get("material") in ("勾面", "毛面")
    if not tape and not strip:
        return result
    options = [{"specification": v["value"], **extra} for v in values if v["field_key"] == "specification"
               and same_attribute_value(part, v["value"], "AUXILIARY", "width")]
    if not options:
        return result
    if len(options) > 1:
        return {**result, "options": options, "status": "ambiguous", "reason": "多个带宽规格相符，请核对"}
    return {**result, "options": options, "status": "equivalent", "reason": "带宽、单位与附加要求相符"}


def compare_catalog_attributes(text, candidate, aliases):
    """一项写法仅替换一个完整属性词，随后仍要按完整规格核实所有附加条件。"""
    result = _by_template(text, candidate)
    if not aliases or result["options"]:
        return result
    values = [v for v in candidate["values"] if v.get("selectable", True)]
    parts, mapped = [], {}
    for original in text.split("/"):
        option_id = aliases.get(_clean(original))
        if not option_id:
            parts.append(original)
            continue
        option = next((v for v in values if v["id"] == option_id), None)
        if not option or not plausible_attribute_alias(original, option["value"]):
            return result
        if any(same_attribute_value(original, v["value"], candidate["category_key"], v["field_key"])
               for v in values):
            return result
        field, value = option["field_key"], option["value"]
        if field in mapped:
            return result
        mapped[field] = value
        if field == "thickness" and not _clean(value).startswith("厚"):
            value = "厚" + value
        parts.append(value)
    if not mapped:
        return result
    converted = _by_template("/".join(parts), candidate)
    if len(converted["options"]) != 1 or not mapped.items() <= converted["options"][0].items():
        return result
    return {**converted, "status": "equivalent", "attribute_aliases": mapped,
            "reason": "应用本品名下经办人确认过的属性写法，完整规格相符"}
