"""临时库中复算目录决策。只传可见的原料目录和原有搜索函数，不读取任何评测答案。"""

import re
from collections import defaultdict
from decimal import Decimal
from unicodedata import normalize

from apps.boms.mcp.catalog_choices import _candidate, _unit_matches
from apps.boms.mcp.material_aliases import name_key
from apps.boms.mcp.specifications import compare_specification, parse_specification
from apps.boms.mcp.catalog_choices import rank_candidates

# 每个实验由调用方明确启用。保留单位、属性、试选排除、分区和唯一性校验。
WIDTH = re.compile(r"(\d+(?:\.\d+)?(?:cm|mm|厘米|毫米))宽(?:度)?((?:/[^/\s]+){0,2})", re.I)
WALL = re.compile(r"([0-9]{1,6}(?:\.[0-9]{1,4})?)(?:mm|毫米)厚(?:度)?", re.I)
SIMPLE = re.compile(r"[0-9]+(?:\.[0-9]+)?")
TRIM = re.compile(r"[\s_—\-·]+")
SUFFIX = re.compile(r"(?<=..)(塑料件|塑胶件|塑件|五金件|辅料|裁片)$")
ROUND = re.compile(r"[φфø∅⌀]?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:mm|毫米)?", re.I)
MODES = {"tape", "hook", "tube", "cotton", "direct", "literal", "collision"}


def normalized_name(value):
    return TRIM.sub("", name_key(value)).replace("坐", "座").replace("型", "形")


def family(name):
    return SUFFIX.sub("", normalized_name(name))


def _rounded_option(result, row):
    """同一圆管形状、同一厚度，仅允许直径符号不同。要求唯一不带符号的真实目录值。"""
    parsed = result.get("parsed")
    options = result["options"]
    if not parsed or parsed["kind"] != "dimension" or len(parsed["dimensions"]) != 2 or parsed["split"]:
        return None
    if len(options) < 2 or any(
        set(v) != {"shape", "section_size", "thickness"} or v["shape"] != "圆管" for v in options
    ):
        return None
    if len({v["thickness"] for v in options}) != 1:
        return None
    diameter = parsed["dimensions"][0]
    original = [v for v in options if v["section_size"] == diameter]
    if len(original) != 1 or any(
        name_key(v["section_size"]) != diameter and
        not re.fullmatch(r"[φфø∅⌀]\s*" + re.escape(diameter), name_key(v["section_size"])) for v in options
    ):
        return None
    shape_ids = {v["id"] for v in row["values"]
                 if v.get("selectable", True) and v["field_key"] == "shape" and v["value"] == "圆管"}
    if len(shape_ids) != 1:
        return None
    return {**result, "status": "equivalent", "options": original, "reason": "圆管同一直径仅符号不同，采用目录的纯数字原值"}


def _width_option(text, row, enabled):
    """宽度限定只用于带类或可核实勾毛属性的档案，不能丢掉材质、颜色或方向。"""
    match = WIDTH.fullmatch(text)
    if not match:
        return None
    tails = match[2].lstrip("/").split("/") if match[2] else []
    sides = set(tails) & {"勾面", "毛面"}
    if sides:
        if "hook" not in enabled or len(sides) != 1 or row["template_key"] not in ("TAPE", "AUXILIARY_GENERAL"):
            return None
    elif "tape" not in enabled or row["template_key"] != "TAPE":
        return None
    if not parse_specification(match[1]):
        return None
    check = compare_specification(match[1] + match[2], row)
    if check["status"] not in ("exact", "equivalent") or len(check["options"]) != 1:
        return None
    attrs = check["options"][0]
    base = attrs.get("specification") or attrs.get("width")
    if not base or not parse_specification(base) or len(parse_specification(base)["dimensions"]) != 1:
        return None
    if not {name_key(v) for v in tails}.issubset({name_key(v) for v in attrs.values()}):
        return None
    if sides and attrs.get("material") not in sides:
        return None
    return {**check, "status": "equivalent", "reason": "带类宽度、单位与全部附加要求逐项相符"}


def _cotton_option(text, row):
    match = WALL.fullmatch(text)
    if not match or Decimal(match[1]) <= 0:
        return None
    hits = [v["value"] for v in row["values"] if v.get("selectable", True) and v["field_key"] == "thickness"
            and SIMPLE.fullmatch(v["value"]) and Decimal(v["value"]) == Decimal(match[1])]
    if len(hits) != 1:
        return None
    return {"status": "equivalent", "parsed": parse_specification(text),
            "options": [{"thickness": hits[0]}], "reason": "明确毫米厚度只查厚度选项"}


class CatalogTrial:
    def __init__(self, enabled, records):
        self.enabled = frozenset(enabled)
        if not self.enabled <= MODES:
            raise ValueError("未知对照项")
        self.variants = defaultdict(set)
        self.other_sizes = defaultdict(set)
        for catalog_id, category, name, numeric_sizes in records:
            self.variants[normalized_name(name)].add(catalog_id)
            for value in numeric_sizes:
                hit = ROUND.fullmatch(name_key(value))
                if hit:
                    self.other_sizes[family(name), Decimal(hit[1])].add(category)

    def compare(self, text, row):
        result = compare_specification(text, row)
        if result["status"] == "ambiguous" and "tube" in self.enabled and row["template_key"] == "TUBE":
            return _rounded_option(result, row) or result
        if result["status"] not in ("mismatch", "unparsed"):
            return result
        clean = normalize("NFKC", text).strip()
        if row["category_key"] == "AUXILIARY" and self.enabled & {"tape", "hook"}:
            return _width_option(clean, row, self.enabled) or result
        if "cotton" in self.enabled and row["template_key"] == "COTTON" and row["category_key"] == "FABRIC":
            return _cotton_option(clean, row) or result
        return result

    def _direct(self, results, query, category, unit, by_size):
        if by_size or not category or not unit or not self.enabled & {"literal", "direct"}:
            return None
        plausible = [r for r in results if (name_key(r["name"]) == name_key(query) or r["confirmed_alias"])
                     and r.get("spec_match", {}).get("status") != "mismatch"]
        if len(plausible) != 1:
            return None
        r = plausible[0]
        spec = r.get("spec_match", {})
        if (name_key(r["name"]) != name_key(query) or r["category_key"] != category or r["confirmed_bom_count"] >= 2
                or self.variants[normalized_name(query)] != {r["id"]} or not _unit_matches(r, unit)
                or len(spec.get("options", [])) != 1):
            return None
        if spec["status"] == "exact":
            return r
        if "direct" not in self.enabled or spec["status"] != "equivalent":
            return None
        parsed = spec.get("parsed")
        attr = spec["options"][0]
        if not parsed or parsed["kind"] != "dimension" or parsed["split"]:
            return None
        # 只有一个数字时，还需要材质和颜色共同给出限定。
        if len(parsed["dimensions"]) < 2 and not {"material", "color"} <= attr.keys():
            return None
        return r

    def rank(self, results, *, query, category, unit, by_size, aliases):
        current = rank_candidates(results, query=query, category=category, unit=unit, by_size=by_size, aliases=aliases)
        if not current["auto_selected_id"]:
            picked = self._direct(results, query, category, unit, by_size)
            if picked:
                current = {"decision": "auto", "auto_selected_id": picked["id"],
                           "reason": "原名、分区、单位和具体规格唯一，未发现同名或规范化重名", "top3": []}
        if "collision" in self.enabled and current["auto_selected_id"]:
            chosen = next(r for r in results if r["id"] == current["auto_selected_id"])
            size = chosen["spec_match"].get("parsed") or {}
            if (size.get("kind") == "dimension" and len(size["dimensions"]) == 1
                    and size.get("unit") in ("", "mm") and not size.get("qualifier")):
                others = self.other_sizes[family(chosen["name"]), Decimal(size["dimensions"][0])] - {category}
                if others:
                    return {"decision": "review", "auto_selected_id": None,
                            "reason": "其他分区有同名或只差品类后缀的同尺寸档案，请核用途", "top3": [_candidate(v) for v in results[:3]]}
        return current


class AttributeTrial(CatalogTrial):
    """更窄的直接证据，仅在尺寸及互相独立的属性都可验证时试用。"""

    def _direct(self, results, query, category, unit, by_size):
        candidate = super()._direct(results, query, category, unit, by_size)
        if not candidate:
            return None
        match = candidate["spec_match"]
        parsed = match.get("parsed") or {}
        if parsed.get("kind") != "dimension" or parsed.get("split") or not parsed.get("dimensions"):
            return None
        attrs = match["options"][0]
        if category == "TUBE" and len(parsed["dimensions"]) == 2:
            if attrs.get("shape") == "圆管" and attrs.get("section_size") and attrs.get("thickness"):
                return candidate
        if category == "PLASTIC" and all(attrs.get(k) for k in ("specification", "material", "color")):
            return candidate
        return None
