"""目录检索只决定档案 ID。裁片、喷塑、颜色和单耗仍由导入计划逐项校验。"""

import re

from .material_aliases import name_key
from .specifications import display_specification, unit_key

MIN_CONFIRMED_BOMS = 2
SPEC_RANK = {"exact": 0, "equivalent": 0, "ambiguous": 1, "unparsed": 2, "mismatch": 3}


def name_stem(value):
    """仅用于发现歧义；符号和品类后缀的差异不能作为选中依据。"""
    compact = re.sub(r"[\W_]+", "", name_key(value))
    return re.sub(r"(?<=..)(塑料件|塑胶件|塑件|五金件|辅料|裁片)$", "", compact)


def similar_name(stem, other):
    return min(len(stem), len(other)) >= 2 and (stem in other or other in stem)


def _units(row):
    return [u["unit_name"] for u in row["units"] if u.get("selectable", True)]


def _unit_matches(row, unit):
    allowed = _units(row)
    if unit in allowed:
        return allowed.count(unit) == 1
    return sum(unit_key(u, row["category_key"]) == unit_key(unit, row["category_key"]) for u in allowed) == 1


def _candidate(row):
    match = row.get("spec_match", {})
    return {
        "id": row["id"], "name": row["name"], "category": row["category"], "units": _units(row),
        **({"archived_replacement": True} if row.get("archived_replacement") else {}),
        "confirmed_bom_count": row["confirmed_bom_count"], "confirmed_alias": row["confirmed_alias"],
        "specification": display_specification(row), "has_duplicates": row.get("has_duplicates", False),
        "spec_status": match.get("status"), "spec_reason": match.get("reason"), "options": match.get("options", []),
    }


def rank_candidates(results, *, query, category, unit, by_size, aliases, cross_conflict=False, manual=None,
                    archived=False):
    """在全部命中中判断唯一性，不能在截取前三或降权后把其他可能项排除。"""
    term = name_key(query)
    stem = name_stem(query)
    manual = manual or {}

    def related(row):
        return name_key(row["name"]) == term or row["confirmed_alias"]

    def priority(row):
        # 同一原格写法的已确认人工选择排在前面，不作为自动选档的别名证据。
        fit = SPEC_RANK.get(row.get("spec_match", {}).get("status"), 0)
        confirmed = manual.get(row["id"], 0)
        return (not row.get("archived_replacement"), not confirmed, not (by_size or related(row)),
                fit, -confirmed, -row["confirmed_bom_count"],
                name_key(row["name"]) != term, -aliases.get(row["id"], 0))

    results.sort(key=priority)
    matches = [r for r in results if related(r) and r.get("spec_match", {}).get("status") != "mismatch"]
    if not results:
        reason = "没有有效候选，请核实原名或补充检索词"
    elif archived:
        reason = "档案已归档，请重新选档。请核对规格和单位后手动选择"
    elif not category or by_size or not unit or "spec_match" not in results[0]:
        reason = "需原品名、明确分区、原格规格和单位"
    elif len(manual) > 1:
        reason = "同一写法曾由经办人确认过多个不同档案，请核实用途"
    elif len(matches) != 1:
        reason = "仍有多个可能档案" if matches else "没有同名或有效确认别名与规格同时匹配"
    else:
        row = matches[0]
        spec = row["spec_match"]
        if cross_conflict:
            reason = "其他分区也有已确认 BOM 使用相近档案，请核对分区和用途"
        elif manual and row["id"] not in manual:
            reason = "匹配结果与经办人已确认的选档不同，请核对原格"
        elif name_key(row["name"]) != term and similar_name(stem, name_stem(row["name"])):
            reason = "原表品名与档案的限定不同，不能按泛名或历史别名自动选档"
        elif any(other is not row and similar_name(stem, name_stem(other["name"])) for other in results):
            reason = "存在泛名和更具体的相近档案，请核对品名和用途"
        elif spec["status"] not in ("exact", "equivalent") or len(spec["options"]) != 1:
            reason = spec.get("reason") or "规格未能唯一核实"
        elif not _unit_matches(row, unit):
            reason = "单位未能唯一核实"
        elif row["confirmed_bom_count"] < MIN_CONFIRMED_BOMS:
            reason = "当前可见的已确认使用记录不足两份 BOM"
        elif name_key(row["name"]) != term and aliases.get(row["id"], 0) < 2:
            reason = "该别名尚未由两张不同任务确认"
        else:
            return {"decision": "auto", "auto_selected_id": row["id"],
                    "reason": "分区、品名或确认别名、规格和单位唯一匹配，历史确认充分", "top3": []}
    return {"decision": "review" if results else "none", "auto_selected_id": None,
            "reason": reason, "top3": [_candidate(row) for row in results[:3]]}
