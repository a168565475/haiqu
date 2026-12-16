"""目录检索只决定档案 ID。裁片、喷塑、颜色和单耗仍由导入计划逐项校验。"""

from .material_aliases import name_key

MIN_CONFIRMED_BOMS = 2
SPEC_RANK = {"exact": 0, "equivalent": 0, "ambiguous": 1, "unparsed": 2, "mismatch": 3}


def _units(row):
    return [u["unit_name"] for u in row["units"] if u.get("selectable", True)]


def _unit_matches(row, unit):
    allowed = _units(row)
    if unit in allowed:
        return allowed.count(unit) == 1
    key = name_key(unit)
    if key in {"pc", "pcs", "个"}:
        return sum(name_key(u) in {"pc", "pcs", "个"} for u in allowed) == 1
    if key == "m":
        return allowed.count("米") == 1
    return key == "支" and row["category_key"] == "TUBE" and allowed.count("根") == 1


def _candidate(row):
    match = row.get("spec_match", {})
    return {
        "id": row["id"], "name": row["name"], "category": row["category"], "units": _units(row),
        "confirmed_bom_count": row["confirmed_bom_count"], "confirmed_alias": row["confirmed_alias"],
        "spec_status": match.get("status"), "spec_reason": match.get("reason"), "options": match.get("options", []),
    }


def rank_candidates(results, *, query, category, unit, by_size, aliases):
    """在全部命中中判断唯一性，不能在截取前三或降权后把其他可能项排除。"""
    term = name_key(query)

    def related(row):
        return name_key(row["name"]) == term or row["confirmed_alias"]

    def priority(row):
        # 次数只能在同一品名关联级别、同一规格匹配程度内影响排序。
        fit = SPEC_RANK.get(row.get("spec_match", {}).get("status"), 0)
        return (not (by_size or related(row)), fit, -row["confirmed_bom_count"],
                name_key(row["name"]) != term, -aliases.get(row["id"], 0))

    results.sort(key=priority)
    matches = [r for r in results if related(r) and r.get("spec_match", {}).get("status") != "mismatch"]
    if not results:
        reason = "没有有效候选，请核实原名或补充检索词"
    elif not category or by_size or not unit or "spec_match" not in results[0]:
        reason = "需原品名、明确分区、原格规格和单位"
    elif len(matches) != 1:
        reason = "仍有多个可能档案" if matches else "没有同名或有效确认别名与规格同时匹配"
    else:
        row = matches[0]
        spec = row["spec_match"]
        if spec["status"] not in ("exact", "equivalent") or len(spec["options"]) != 1:
            reason = "规格未能唯一核实"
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
