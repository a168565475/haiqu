"""按人工核过的同款同行关系比较确认 BOM 与回读草稿。此模块不查询数据库。"""
from collections import Counter
from decimal import Decimal, InvalidOperation

FIELDS = ("unit_consumption", "total_consumption", "purchase_consumption", "total_purchase_quantity")
SINGLE = {"五金件", "塑料件类", "包材类"}


def unit_name(value):
    name = (value or "").strip().casefold()
    return {"pcs": "个", "pc": "个", "m": "米", "支": "根"}.get(name, name)


def measure(expected, actual, same_unit):
    if expected in (None, ""):
        return "双方空" if actual in (None, "") else "仅草稿有值"
    if actual in (None, ""):
        return "草稿缺值"
    if not same_unit:
        return "单位待核"
    try:
        a, b = Decimal(str(expected)), Decimal(str(actual))
    except InvalidOperation:
        return "格式待核"
    if not a.is_finite() or not b.is_finite():
        return "格式待核"
    return "相同" if a == b else "数值不同"


def group_verified(rows):
    """仅用于人工已按同单、同规格和原格用途核定的拆行。保留独立原行另作追溯。"""
    if len(rows) < 2:
        raise ValueError("至少需要两条拆行")
    for key in ("section__bom__production_task__task_number", "section__title", "part_name",
                "material_catalog_id", "purchase_required", "material"):
        if len({r[key] for r in rows}) != 1:
            raise ValueError(f"拆行字段不同，不能直接相加 {key}")
    units = {unit_name(r["unit"]) for r in rows}
    if len(units) != 1 or not all(units):
        raise ValueError("拆行单位不明确或不同")
    cells = [r["source_cell"] for r in rows]
    if not all(cells) or len(set(cells)) != len(cells):
        raise ValueError("拆行原格缺失或重复")
    result = {"source_cell": "+".join(cells), "unit": rows[0]["unit"],
              "material_catalog_id": rows[0]["material_catalog_id"]}
    for key in FIELDS:
        data = [Decimal(str(r[key])) for r in rows if r[key] not in (None, "")]
        if data and (len(data) != len(rows) or not all(v.is_finite() for v in data)):
            raise ValueError(f"拆行数值不完整 {key}")
        result[key] = format(sum(data), "f") if data else ""
    return result


def compare(gold, drafts, links):
    """键为 (任务号, 行键)。links 仅含可一对一核定的对应，不按待测 ID 或数量找配对。"""
    if len(set(links.values())) != len(links):
        raise ValueError("同一草稿行不可重复评分")
    if links.keys() - gold.keys() or set(links.values()) - drafts.keys():
        raise ValueError("关联行不存在")
    if any(left[0] != right[0] for left, right in links.items()):
        raise ValueError("不可跨单对应")
    counts = {k: Counter() for k in ("catalog", *FIELDS)}
    rows = []
    for key, answer in gold.items():
        target = links.get(key)
        draft = drafts.get(target, {})
        ref, found = answer.get("material_catalog_id"), draft.get("material_catalog_id")
        if not ref:
            status = "确认行无档案"
        elif target is None:
            status = "未对齐"
        elif not found:
            status = "未选"
        else:
            status = "选对" if ref == found else "选错"
        counts["catalog"][status] += 1
        same = bool(unit_name(answer.get("unit"))) and unit_name(answer.get("unit")) == unit_name(draft.get("unit"))
        results = {}
        for field in FIELDS:
            if field != "unit_consumption" and answer["section__title"] in SINGLE:
                result = "按单耗口径不评分"
            elif target is None:
                result = "未对齐"
            else:
                result = measure(answer.get(field), draft.get(field), same)
            results[field] = result
            counts[field][result] += 1
        rows.append({"gold": key, "draft": target, "catalog": status, "quantities": results})
    return {"counts": counts, "rows": rows, "extra": sorted(drafts.keys() - set(links.values()))}
