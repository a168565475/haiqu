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
    from apps.boms.purchase_usage import non_purchase, usage_from_purchase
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


def purchase_candidates(rows):
    for i, row in enumerate(rows):
        quantities = row.get("quantity")
        if (row["role"] == "MATERIAL" and row.get("category") not in ("管材类", "五金件", "塑料件类", "包材类")
                and isinstance(quantities, dict) and scoring.empty(quantities.get("per_unit"))
                and scoring.empty(quantities.get("net_total")) and not scoring.empty(quantities.get("purchase_per_unit"))):
            yield i, row


def workbook_evidence(cases, predictions, read_bytes):
    """只取有封存单采购量的原格及同段列头。公式只读缓存，不执行宏、外链或重算。"""
    import io
    from collections import defaultdict

    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("第 3 步需要使用本机已有 openpyxl 的 Python。") from exc

    requested = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for i, row in purchase_candidates(predictions):
        requested[row["case"]][row["sheet"]][row["source_row"]].append(i)
    result = {}
    for label, sheets in requested.items():
        info = cases[label]
        data = read_bytes(Path(info["source"]).expanduser(), label + " 的原表", info["source_sha256"])
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            for name, numbers in sheets.items():
                header = ()
                note = ""
                for n, cells in enumerate(book[name].iter_rows(min_row=1, max_row=max(numbers), max_col=20, values_only=True), 1):
                    if n == 6:
                        note = str(cells[2] or "")
                    if cells[10] == "单位":
                        header = cells
                    for i in numbers.get(n, ()):
                        result[i] = header, cells, note
        finally:
            book.close()
    return result


def from_purchase(row, evidence, *, accept_c6):
    if not evidence:
        return row, "缺原格"
    header, cells, note = evidence
    if (header[10:13] != ("单位", "单采购量", "订单量") or header.count("总采购量") != 1
            or header.index("总采购量") not in (13, 14)):
        return row, "原表列头待核"
    fields = scoring.predicted_values(row)
    q = fields["quantity"]
    total = cells[header.index("总采购量")]
    if not isinstance(q, dict) or any(scoring.canonical(k, q.get(k)) != scoring.canonical(k, value)
                                      for k, value in (("purchase_per_unit", cells[11]), ("purchase_total", total))):
        return row, "采购原格与预测不一致或待核"
    if not scoring.empty(q.get("per_unit")) or not scoring.empty(q.get("net_total")):
        return row, "生产用量待核"
    if fields["category"] not in ("面料类", "辅料类"):
        return row, "分区待核"
    if not fields["unit"] or scoring.canonical("unit", fields["unit"]) != scoring.canonical("unit", cells[10]):
        return row, "单位待核"
    text = " ".join(str(v) for v in (*header, *cells, row.get("source_text")) if v)
    supply = row.get("supply") or ("自购" if accept_c6 and "所有材料按生产单要求采购" in note else "待核")
    if non_purchase(text):
        return row, "外供、客供或库存"
    rate, reason = usage_from_purchase(category=fields["category"], supply=supply, unit=fields["unit"],
                                      purchase_per_unit=q.get("purchase_per_unit"), purchase_total=total, source_text=text)
    if rate is None:
        return row, reason
    if (not row.get("variant") or set(row.get("unknown_fields", ())) & {"task", "scope", "variant", "适用性"}):
        return row, "任务或款色待核"
    notes = row.get("evidence")
    explicit = notes.get("applicable_products") if isinstance(notes, dict) else None
    units = {scoring.numeric(v) for v in (cells[12], row.get("variant_quantity"), explicit) if v is not None}
    if len(units) != 1 or None in units:
        return row, "款量待核"
    count = units.pop()
    if count <= 0 or count != int(count) or rate * count != scoring.numeric(total):
        return row, "款量与单、总采购量待核"
    return {**row, "quantity": {**row["quantity"], "per_unit": format(rate, "f"), "net_total": format(rate * count, "f")}}, "带出"


def fill_usage(predictions, evidence, *, accept_c6):
    result, notes = list(predictions), {}
    for i, row in purchase_candidates(predictions):
        result[i], notes[i] = from_purchase(row, evidence.get(i), accept_c6=accept_c6)
    return result, notes


def compare(gold, predictions, evidence=None):
    projected = [project(row) for row in predictions]
    legacy = list(detail(gold, predictions, new_rule=False))
    result = {
        "P1 原口径": summarize(legacy, legacy),
        "仅换评分口径": summarize(list(detail(gold, predictions, new_rule=True)), legacy),
        "三类只填单耗": summarize(list(detail(gold, projected, new_rule=True)), legacy),
    }
    if evidence is not None:
        for accept, name in [(False, "缺明确自购则待核"), (True, "假设 C6 表示自购")]:
            filled, notes = fill_usage(projected, evidence, accept_c6=accept)
            result[name] = summarize(list(detail(gold, filled, new_rule=True)), legacy)
            result[name]["带出与待核"] = dict(Counter(notes.values()))
    return result
