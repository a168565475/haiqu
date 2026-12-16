"""第五阶段的离线评分口径。输入为逐款标准行和独立识别行，输出仅含计数。"""
import re
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from itertools import zip_longest


FIELDS = {
    "category": "分区", "name": "品名", "specification": "规格", "color": "颜色",
    "width": "门幅", "unit": "单位", "quantity": "数量", "links": "裁片关联",
}
ROLES = ("MATERIAL", "SEWN_PART", "CUT_PIECE")
LINKS = {"parent_part_row": "SEWN_PART", "fabric_source_row": "MATERIAL"}
SUBFIELDS = {
    "quantity": ("per_unit", "net_total", "purchase_total", "purchase_per_unit"),
    "links": tuple(LINKS),
}
UNKNOWN = {"UNKNOWN", "[UNKNOWN]", "待核", "未知", "不确定", "待确认"}
UNITS = {
    "m": "米", "cm": "厘米", "mm": "毫米", "kg": "千克", "公斤": "千克",
    "g": "克", "pcs": "个", "pc": "个", "yd": "码", "yard": "码",
}
CATEGORIES = {
    "管材": "管材类", "型材": "管材类", "五金件类": "五金件", "五金": "五金件",
    "塑料件": "塑料件类", "面料": "面料类", "辅料": "辅料类", "包材": "包材类", "包装材料": "包材类",
}
REASONS = ("共用料未分款", "任务号不同", "角色或其他归属差异")
SCORED = ("正确", "漏行", "额外行", "预测待核", "不符")


def numeric(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def clean(value):
    return unicodedata.normalize("NFKC", str(value)).strip()


def empty(value):
    if isinstance(value, dict):
        return all(empty(v) for v in value.values())
    if isinstance(value, list):
        return all(empty(v) for v in value)
    return value is None or value == ""


def canonical(field, value):
    """沿用知识库的等价写法。明确的零始终与空值分开。"""
    if empty(value):
        return None
    if isinstance(value, dict):
        return tuple(sorted((k, canonical(k, v)) for k, v in value.items() if not empty(v)))
    if isinstance(value, list):
        return tuple(canonical(field, v) for v in value)
    text = clean(value)
    if text.upper() in UNKNOWN:
        return "UNKNOWN"
    if field == "category":
        return CATEGORIES.get(text, text)
    if field == "unit":
        return UNITS.get(text.lower(), text)
    if field == "width":
        if numeric(text) is not None:
            return ("长度米", numeric(text))
        match = re.fullmatch(r"([0-9]+(?:[.][0-9]+)?)\s*(米|m|cm|厘米|mm|毫米)", text, re.I)
        if match:
            unit = canonical("unit", match[2])
            factor = {"米": 1, "厘米": Decimal(".01"), "毫米": Decimal(".001")}[unit]
            return ("长度米", numeric(match[1]) * factor)
    if field == "specification":
        text = re.sub(r"(?<=\d)\s*[xX×*]\s*(?=\d)", "×", text)
        text = re.sub(r"[ФφØ](?=\s*\d)", "Φ", text)
        return re.sub(r"(?<=\d)\s+(?=mm|cm|m|毫米|厘米|米)", "", text, flags=re.I)
    number = numeric(text)
    return text if number is None else number


def variant(value):
    text = clean(value or "").casefold().translate(str.maketrans("⻩⻘", "黄青"))
    return re.sub(r"\s+", "", text)


def refers_to_variant(guess, saved):
    if re.fullmatch(r"[a-z]+", guess):
        return guess in re.findall(r"(?<![a-z])[a-z]+(?![a-z])", clean(saved or "").casefold())
    if not re.fullmatch(r"[\u4e00-\u9fff]+", guess):
        return False
    label = re.sub(r"^黄秀#\d+号?", "", variant(saved))
    return guess.removesuffix("色") == label.removesuffix("色")


def resolve_bom(row, scope):
    guess = variant(row.get("variant"))
    if len(scope) == 1 and (not guess or not next(iter(scope.values()))):
        return next(iter(scope))
    possible = [key for key, value in scope.items() if variant(value) == guess]
    if guess and not possible:
        possible = [key for key, value in scope.items() if refers_to_variant(guess, value)]
    return possible[0] if len(possible) == 1 else None


def location(row):
    return row["case"], row["sheet"], row["source_row"], row["role"]


def match_rows(gold, predictions):
    """同原行同角色有多条时按原顺序一一配对，不能用预测值反挑答案。"""
    scopes = defaultdict(dict)
    expected, observed = defaultdict(list), defaultdict(list)
    unassigned = []
    for row in gold:
        case, sheet, number, role = location(row)
        scopes[case, row["task"], sheet][row["bom"]] = row["variant"]
        expected[case, row["bom"], number, role].append(row)
    for row in predictions:
        case, sheet, number, role = location(row)
        bom = resolve_bom(row, scopes.get((case, clean(row["task"]).upper(), sheet), {}))
        if bom is None:
            unassigned.append((None, row))
        else:
            observed[case, bom, number, role].append(row)
    pairs = []
    for key in sorted(expected.keys() | observed.keys()):
        pairs.extend(zip_longest(expected[key], observed[key]))
    return pairs + unassigned


def missing_reason(actual, candidates):
    if any(r["task"] == actual["task"] and not r.get("variant") for r in candidates):
        return REASONS[0]
    if candidates and all(r["task"] != actual["task"] for r in candidates):
        return REASONS[1]
    return REASONS[2]


def predicted_values(row):
    values = {k: row.get(k, "UNKNOWN") for k in FIELDS}
    if "links" not in row and row["role"] != "CUT_PIECE":
        values["links"] = None
    for key in row.get("unknown_fields") or []:
        field, _, sub = key.partition(".")
        if field not in values:
            continue
        if sub and field in SUBFIELDS:
            obj = values[field] if isinstance(values[field], dict) else {}
            values[field] = {**obj, sub: "UNKNOWN"}
        else:
            values[field] = "UNKNOWN"
    return values


def dangling_links(row, links, targets):
    if row["role"] != "CUT_PIECE" or not isinstance(links, dict):
        return False
    for field, role in LINKS.items():
        value = links.get(field)
        if not empty(value) and (row["case"], row["bom"], role, numeric(value)) not in targets:
            return True
    return False


def field_status(field, actual, guess, values, targets):
    # fields 中缺键表示标准值已遗失。明确的空白才可以与空预测比较。
    if actual and field not in actual["fields"]:
        return "标准缺失"
    ref = actual["fields"][field] if actual else None
    value = values.get(field)
    role = (actual or guess)["role"]
    if field == "links" and role != "CUT_PIECE" and empty(ref) and empty(value):
        return "不适用"
    if not actual or not guess:
        required = field in ("category", "name") or (field == "links" and role == "CUT_PIECE")
        if not required and empty(ref) and (not guess or field not in guess or empty(value)):
            return "不适用"
        return "额外行" if not actual else "漏行"
    parts = value.values() if isinstance(value, dict) else [value]
    if any(str(v).strip().upper() in UNKNOWN for v in parts):
        return "预测待核"
    if empty(ref) and empty(value):
        return "双方为空"
    if field == "links" and dangling_links(actual, value, targets):
        return "不符"
    return "正确" if canonical(field, ref) == canonical(field, value) else "不符"


def metric(counts):
    total = sum(counts[status] for status in SCORED)
    correct = counts["正确"]
    return {**counts, "分子": correct, "分母": total,
            "准确率": round(100 * correct / total, 2) if total else None}


def score(gold, predictions):
    pairs = match_rows(gold, predictions)
    targets = {(g["case"], g["bom"], g["role"], g["source_row"]) for g, p in pairs if g and p}
    candidates = defaultdict(list)
    for row in predictions:
        candidates[location(row)].append(row)
    reasons = Counter(dict.fromkeys(REASONS, 0))
    rows = {key: Counter(匹配=0, 漏行=0, 额外行=0) for key in sorted({r["case"] for r in gold})}
    fields = {key: Counter() for key in FIELDS}
    for actual, guess in pairs:
        state = "额外行" if not actual else "漏行" if not guess else "匹配"
        rows[(actual or guess)["case"]][state] += 1
        if state == "漏行":
            reasons[missing_reason(actual, candidates[location(actual)])] += 1
        values = predicted_values(guess) if guess else {}
        for field in FIELDS:
            fields[field][field_status(field, actual, guess, values, targets)] += 1
    return {
        "各表": rows, "漏行分类": reasons,
        "行数": {k: sum(c[k] for c in rows.values()) for k in ("匹配", "漏行", "额外行")},
        "字段": {FIELDS[k]: metric(v) for k, v in fields.items()},
        "八项合计": metric(sum(fields.values(), Counter())),
    }
