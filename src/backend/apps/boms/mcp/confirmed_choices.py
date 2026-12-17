"""从原格限定及当前有效选项核实选档。历史只提供用过的写法，不复制旧单数量和属性。"""
import re

from rest_framework.exceptions import ValidationError

from ..catalog_selection import SECTION_CATEGORIES, required_fields
from ..import_plan.quantities import hardware_weight
from .catalog_choices import _candidate, name_stem, similar_name
from .duplicate_names import duplicate_key
from .material_aliases import name_key
from .specifications import same_attribute_value, unit_key


def _unit(candidate, value):
    key = candidate["category_key"]
    allowed = [u for u in candidate["units"] if u.get("selectable", True)
               and unit_key(value, key) == unit_key(u["unit_name"], key)]
    exact = [u for u in allowed if name_key(u["unit_name"]) == name_key(value)]
    units = exact or allowed
    return units[0] if len(units) == 1 else None


def selection_for(row, src, candidate):
    """自动与成批手选均要求完整可落库属性。不能按排名默认补选材质、单位或颜色。"""
    category = candidate["category_key"]
    if (row["role"] != "MATERIAL" or not src["verified"] or not src["unit"]
            or src["category"] != row["category"] or SECTION_CATEGORIES.get(row["category"]) != category
            or unit_key(row["unit"], category) != unit_key(src["unit"], category)):
        return None
    unit = _unit(candidate, row["unit"])
    match = candidate.get("spec_match", {})
    if not unit or match.get("status") not in ("exact", "equivalent") or len(match["options"]) != 1:
        return None
    attrs, = match["options"]
    try:
        required = required_fields(candidate["template_key"], attrs, category=category, require_tube_length=False)
    except ValidationError:
        return None
    if not all(attrs.get(field) for field in required):
        return None
    selection = {"unit_id": unit["unit_id"], "attributes": attrs, "scope": "BASE", "processing_state": "RAW"}
    if attrs.get("color"):
        colors = [v for v in candidate["values"] if v["field_key"] == "color" and v.get("selectable", True)
                  and v["value"] == attrs["color"]]
        if len(colors) != 1:
            return None
        selection.update({k: colors[0][k] for k in ("color_card", "color_code", "product_color_id") if colors[0].get(k)})
    if category == "HARDWARE" and "name" in row:
        probe, questions = dict(row), []
        apply_selection(probe, candidate, selection)
        hardware_weight(probe, lambda code, message: questions.append(code))
        if questions:
            return None
    return selection


def apply_selection(row, candidate, selection):
    unit = next(u for u in candidate["units"] if u["unit_id"] == selection["unit_id"])
    row.update(pending_new=False, material_catalog_id=candidate["id"], material_selection=selection,
               unit=unit["unit_name"], name=candidate["name"])
    for field in ("material", "color", "specification", "width"):
        key = "fabric_spec" if field == "specification" and candidate["template_key"] == "FABRIC" else field
        if selection["attributes"].get(key):
            row[field] = selection["attributes"][key]


def source_specification(text, category):
    # 仅在对应分区拆除表格类型列。螺纹、左右、镀层、回收料等业务要求不得丢失。
    if category == "HARDWARE":
        text = text.removesuffix("/标准件").strip()
        text = re.sub(r"(?<=[0-9mM纹])\s*(?=(?:镀)?(?:蓝白锌|白锌|黑锌)$)", "/", text)
    if category == "PLASTIC":
        text = text.removesuffix("/塑料件")
    return text


def _supported(option, item, evidence):
    """每个显式条件都须在同一条确认记录中成立，不能拼接不同 BOM 的属性。"""
    category = item["category_key"]
    for name, spec, attrs in evidence:
        if name != item["name"]:
            continue
        if not all(isinstance(attrs.get(field), str)
                   and same_attribute_value(value, attrs[field], category, field) for field, value in option.items()):
            continue
        # 旧版管材的规格只存截面，厚度、材质、管形分开存。
        identity = next((k for k in ("specification", "section_size", "size", "tube_size", "thread",
                                     "fabric_spec", "model", "width") if k in option), None)
        if identity and spec and same_attribute_value(spec, option[identity], category, identity):
            return True
    return False


def _matching_option(item, history):
    options = [opt for opt in item["spec_match"]["options"] if _supported(opt, item, history)]
    if len(options) == 1:
        return options[0]
    # 同一档案并存 Φ4*35、4*35 等选项时只取唯一被确认过的原样选项。
    literal = [opt for opt in options if any(opt.items() <= attrs.items() for _, _, attrs in history)]
    return literal[0] if len(literal) == 1 else None


def _alternatives(group, items, category):
    for other in items:
        if other in group:
            continue
        if category == "HARDWARE" and any(fastener_family(other["name"]) == fastener_family(row["name"]) for row in group):
            return True
        for row in group:
            stem, alt = name_stem(row["name"]), name_stem(other["name"])
            if not similar_name(stem, alt):
                continue
            # 原格和已确认的完整品名、规格吻合时，未被用过的更长品名不单独否决。
            if other["spec_match"]["options"] and other["confirmed_bom_count"]:
                return True
            # 有相同管径、不同管形的塑件时，不能推断原单要通用件。
            if category == "PLASTIC" and stem in alt and re.search(r"[圆扁方]管", alt):
                return True
    return False


def fastener_family(name):
    """相近紧固件只能提示，不能把疑似错字当同义词。"""
    return name_stem(name).replace("放松", "防松").replace("螺母", "螺帽")


def review_history(items, query, category, unit, evidence, manual, previous, *, cross_conflict=False):
    """先核同名、同规格及单位，再在同档重复写法中比较可见确认份数，不看截断后的前三。"""
    key = duplicate_key(query, category)
    group = [r for r in items if duplicate_key(r["name"], category) == key]
    if not group:
        return previous
    repeated = len(group) > 1
    flag = "有重复档案，" if repeated else ""
    for item in group:
        item["has_duplicates"] = repeated
    group.sort(key=lambda r: -r["confirmed_bom_count"])
    top = group[0]
    used = top["confirmed_bom_count"]
    reason = ""
    if cross_conflict:
        reason = "其他分区有已确认的相近档案，先核实用途"
    elif repeated and (not used or group[1]["confirmed_bom_count"] == used):
        reason = "确认使用次数并列或没有使用记录，请核对档案"
    elif manual and set(manual) != {top["id"]}:
        reason = "与同一写法的经办人选择不一致，请核对"
    elif _alternatives(group, items, category):
        reason = "另有可能匹配的相近档案，请核对名称、规格和用途"
    elif not _unit(top, unit):
        reason = "单位未能唯一核实"
    else:
        option = _matching_option(top, evidence.get(top["id"], []))
        if repeated and not option and len(top["spec_match"]["options"]) == 1:
            option, = top["spec_match"]["options"]
        if option:
            src = {"category": top["category"], "unit": unit, "verified": True}
            match = {**top["spec_match"], "options": [option], "status": "equivalent",
                     "reason": "同名档案的完整规格与原格一致或换算相符"}
            if selection_for({**src, "role": "MATERIAL"}, src, {**top, "spec_match": match}):
                top["spec_match"] = match
                items.remove(top)
                items.insert(0, top)
                return {"decision": "auto", "auto_selected_id": top["id"], "has_duplicates": repeated,
                        "reason": flag + ("采用同名档案中确认使用最多且规格相符的一项" if repeated
                                         else "与已确认 BOM 的品名、规格和单位一致或换算相符"),
                        "history_match": True, "top3": []}
        if not repeated:
            return previous
        reason = "最常用档案的规格或属性未唯一匹配"
    if not repeated and previous["decision"] != "auto":
        return previous
    return {"decision": "review", "auto_selected_id": None, "has_duplicates": repeated,
            "reason": flag + reason, "top3": [_candidate(r) for r in items[:3]]}
