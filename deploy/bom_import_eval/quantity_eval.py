"""五份旧表的数量回归。输出转换只看预测，评分只按参考行决定应填字段。"""
import sys
from collections import Counter
from pathlib import Path

if __package__:
    from . import score_stage5 as scoring
else:
    import score_stage5 as scoring

# 直接复用 ERP 纯计算规则，不启动 Django 或访问业务库。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "backend"))
try:
    from apps.boms.import_quantity_policy import unit_only
finally:
    sys.path.pop(0)


LABELS = {"per_unit": "单耗", "net_total": "总耗", "purchase_per_unit": "单采购量", "purchase_total": "总采购量"}


def only_rate(row, fields):
    return unit_only({"role": row["role"], "category": scoring.canonical("category", fields.get("category"))})


def rate_fields(fields):
    q = fields.get("quantity")
    if not isinstance(q, dict):
        return fields
    return {**fields, "quantity": {"per_unit": q.get("per_unit")}}


def project(row):
    """模拟封存字段按新规则输出。保留单耗本身的待核，不让作废字段的待核污染单耗。"""
    if not only_rate(row, scoring.predicted_values(row)):
        return row
    excluded = {"quantity." + key for key in LABELS if key != "per_unit"}
    return {**rate_fields(row), "unknown_fields": [k for k in row.get("unknown_fields", []) if k not in excluded]}


def reference(row):
    if row and only_rate(row, row["fields"]):
        return {**row, "fields": rate_fields(row["fields"])}
    return row


def part(value, key):
    return value.get(key) if isinstance(value, dict) else value


def field_status(key, expected, candidate, actual, predicted):
    left, right = part(expected, key), part(candidate, key)
    if scoring.empty(left) and scoring.empty(right):
        return "双方为空"
    if not actual or not predicted:
        return "漏行" if not predicted else "额外行"
    if scoring.canonical(key, right) == "UNKNOWN":
        return "预测待核"
    return "正确" if scoring.canonical(key, left) == scoring.canonical(key, right) else "不符"


def detail(gold, predictions, *, new_rule):
    """不清理待评分的输出。新规则下多填的总耗、采购量（包括 0）仍扣分。"""
    for actual, predicted in scoring.match_rows(gold, predictions):
        expected = reference(actual) if new_rule else actual
        values = scoring.predicted_values(predicted) if predicted else {}
        status = scoring.field_status("quantity", expected, predicted, values, set())
        ref = expected["fields"].get("quantity") if expected else None
        guess = values.get("quantity")
        parts = {label: field_status(k, ref, guess, actual, predicted) for k, label in LABELS.items()
                 if status in scoring.SCORED}
        origin = actual or predicted
        yield {"表号": origin["case"], "原行": origin["source_row"], "角色": origin["role"],
               "款": actual["bom"] if actual else None, "标准分区": actual and actual["fields"].get("category"),
               "预测分区": values.get("category"), "标准": ref, "预测": guess, "整行": status, "分项": parts}


def summarize(rows, baseline):
    if len(rows) != len(baseline):
        raise ValueError("数量回归不能改变行数或分款。")
    old_scope = [(before, after) for before, after in zip(baseline, rows) if before["整行"] in scoring.SCORED]
    fixed = Counter()
    for before, after in old_scope:
        state = after["整行"]
        if state not in scoring.SCORED:
            state = before["整行"] if before["整行"] in ("漏行", "额外行") else "预测待核"
        fixed[state] += 1
    return {
        "原范围保守计分": scoring.metric(fixed),
        "整行": scoring.metric(Counter(r["整行"] for r in rows)),
        "各表": {case: scoring.metric(Counter(r["整行"] for r in rows if r["表号"] == case))
               for case in sorted({r["表号"] for r in rows})},
        "分项": {label: scoring.metric(Counter(r["分项"][label] for r in rows if r["分项"])) for label in LABELS.values()},
        "原范围无可比值": dict(Counter(before["整行"] for before, after in old_scope if after["整行"] not in scoring.SCORED)),
        "相对原判定": dict(Counter(a["整行"] + "→" + b["整行"] for a, b in zip(baseline, rows) if a["整行"] != b["整行"])),
    }


def compare(gold, predictions):
    projected = [project(row) for row in predictions]
    legacy = list(detail(gold, predictions, new_rule=False))
    return {
        "P1 原口径": summarize(legacy, legacy),
        "仅换评分口径": summarize(list(detail(gold, predictions, new_rule=True)), legacy),
        "三类只填单耗": summarize(list(detail(gold, projected, new_rule=True)), legacy),
    }
