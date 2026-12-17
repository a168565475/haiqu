"""比较同一组封存原行的两次 MCP 草稿回读。不读取 ERP，不按待测档案或数量配对。"""
from collections import Counter
from decimal import Decimal

from .draft_comparison import FIELDS, compare, group_verified


def identity(row):
    return row.get("product", 1), row["source_index"], row["source_cell"], row.get("component_kind") or ""


def score(answers, results):
    """answers 使用前次已人工核过的 mapping。映射位置由原草稿行的来源确定。"""
    gold, drafts, links, picked = {}, {}, {}, Counter()
    for task, records in answers["confirmed"].items():
        current = results[task]["lines"]
        indexed = {identity(row): row for row in current}
        prior = answers["drafts"][task]
        planned = [identity(row) for row in prior]
        if len(indexed) != len(current) or len(set(planned)) != len(prior) or set(planned) != set(indexed):
            raise ValueError("回读原行、款号或行类型发生变化，须重新核对对应关系")
        order = [indexed[key] for key in planned]
        targets = answers["mapping"][task]
        if len(targets) != len(records):
            raise ValueError("对照行数不符")
        seen = set()
        for i, (row, target) in enumerate(zip(records, targets)):
            key = task, i
            gold[key] = row
            if target is None:
                continue
            indexes = target if isinstance(target, list) else [target]
            for j in indexes:
                if type(j) is not int or not 0 <= j < len(order) or j in seen:
                    raise ValueError("原行重复或越界")
                seen.add(j)
                selected = order[j].get("material_catalog_id")
                answer = row.get("material_catalog_id")
                if selected:
                    picked["无答案" if not answer else "选对" if selected == answer else "选错"] += 1
            drafts[key] = order[indexes[0]] if len(indexes) == 1 else group_verified([order[j] for j in indexes])
            links[key] = key
        picked["无对应"] += sum(1 for j, row in enumerate(order) if j not in seen and row.get("material_catalog_id"))
    return {"选档": dict(picked), "确认行": compare(gold, drafts, links)["counts"]}


def changes(before, after):
    """同源回放按款和原行分别核对。字段缺失与零分开计。"""
    def index(run):
        found = {}
        for task, result in run.items():
            diff = result["readback"]
            if not diff["matched"] or diff["checked_lines"] != len(result["lines"]):
                raise ValueError("请先核实实际回读")
            for row in result["lines"]:
                key = (task, *identity(row))
                if key in found:
                    raise ValueError("回读行重复")
                found[key] = row
        return found

    def clean(row, field):
        value = row[field]
        return None if value in (None, "") else Decimal(str(value)) if field in FIELDS else value

    left, right = index(before), index(after)
    if left.keys() != right.keys():
        raise ValueError("原行范围不同，不可直接比较")
    return {field: sum(clean(left[i], field) != clean(right[i], field) for i in left)
            for field in (*FIELDS, "unit", "material_catalog_id", "purchase_required", "suggested_bar_count")}
