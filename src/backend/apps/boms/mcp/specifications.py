"""BOM 目录检索专用。仅比较受支持的完整规格，保留目录选项原文。"""

import re
from decimal import Decimal
from unicodedata import normalize

NUMBER = r"[0-9]{1,8}(?:\.[0-9]{1,6})?"
MARK = r"[φфø∅⌀]?"
DIMENSIONS = re.compile(
    rf"(?P<before>配|内径|外径|宽度|厚度|圆管|方管|矩形管|扁管)?\s*"
    rf"(?P<metric>m)?(?P<values>{MARK}\s*{NUMBER}(?:\s*([*×x✕/])\s*{MARK}\s*{NUMBER}){{0,3}})"
    rf"\s*(?P<unit>mm|毫米|cm|厘米|m|米|d)?\s*(?P<after>宽度?|厚度?|圆管|方管|矩形管|扁管)?"
)
SPEC_FIELDS = {"specification", "size", "tube_size", "thread", "fabric_spec", "width"}
FACTORS = {"mm": 1, "cm": 10, "m": 1000}
SHAPES = {"圆管", "方管", "矩形管", "扁管"}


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
    shape = spec["qualifier"] or ("圆管" if len(dims) == 2 else "")
    if shape not in SHAPES or len(dims) != (2 if shape == "圆管" else 3):
        return []
    sizes = parse_specification("*".join(dims[:-1]))
    wall = parse_specification(dims[-1])
    shapes = {v["id"] for v in values if v["field_key"] == "shape" and v["value"] == shape}
    sections = [v for v in values if v["field_key"] == "section_size" and v.get("parent_id") in shapes
                and _same(sizes, parse_specification(v["value"]), "mm")]
    thickness = [v for v in values if v["field_key"] == "thickness"
                 and _same(wall, parse_specification(v["value"]), "mm")]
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


def _same_size(query, option, category, field):
    if not query or not option:
        return False
    unit = "mm" if category in ("TUBE", "PLASTIC", "HARDWARE") else ""
    if field == "tube_size" and query["qualifier"] == "配" and not option["qualifier"]:
        query = {**query, "qualifier": ""}
    if field == "width" and query["qualifier"] == "宽度" and not option["qualifier"]:
        query = {**query, "qualifier": ""}
    return _same(query, option, unit)


def compare_specification(text, candidate):
    values = [v for v in candidate["values"] if v.get("selectable", True)]
    category = candidate["category_key"]
    fields = [v for v in values if v["field_key"] in SPEC_FIELDS]
    exact = [{v["field_key"]: v["value"]} for v in fields if _clean(v["value"]) == _clean(text)]
    part, extra = (text, {}) if exact else _separate(text, values)
    spec = parse_specification(part)
    options = exact
    if not options:
        if category == "TUBE":
            options = [{**valueset, **extra} for valueset in _tube_options(spec, values)]
        else:
            options = [{v["field_key"]: v["value"], **extra} for v in fields
                       if _clean(v["value"]) == _clean(part)
                       or _same_size(spec, parse_specification(v["value"]), category, v["field_key"])]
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
