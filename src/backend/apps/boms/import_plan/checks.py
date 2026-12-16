"""BOM 硬规则。取证由调用端适配器完成，规则不查库、不执行外部表达式。"""
import re
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import NamedTuple


PASS, FAIL, UNKNOWN, SKIP = "通过", "违规", "资料不足", "不适用"
MISSING = object()  # 未取得字段，与已经读到空值不同。
SIZE = re.compile(r"\s*(\d+(?:\.\d+)?)\s*[*×xX]\s*(\d+(?:\.\d+)?)\s*(cm|mm|厘米|毫米|m|米)?\s*", re.I)
LOCATION = re.compile(r"Sheet\s*\d+\s*第\s*\d+\s*行", re.I)


class Decision(NamedTuple):
    applies: object
    valid: object
    expected: object
    actual: object


def read(ctx, path):
    section, field = path.split(".")
    return ctx.get(section, {}).get(field, MISSING)


def number(value):
    if isinstance(value, bool) or value is None or value is MISSING:
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def same(actual, expected):
    if actual is MISSING or expected is MISSING:
        return MISSING
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if isinstance(actual, (int, float, Decimal)) or isinstance(expected, (int, float, Decimal)):
        return number(actual) is not None and number(actual) == number(expected)
    return actual == expected


def equal_quantity(actual, expected):
    if actual is MISSING or number(expected) is None:
        return MISSING
    return number(actual) == number(expected)


def together(*values):
    if any(v is False for v in values):
        return False
    return MISSING if any(v is MISSING for v in values) else True


def matches(value, pattern):
    return MISSING if value is MISSING else bool(re.search(pattern, str(value or "")))


def category(ctx, term, expected, use=None, field="name"):
    applies = together(same(read(ctx, "source.role"), "MATERIAL"),
                       matches(read(ctx, "source." + field), term),
                       same(read(ctx, "source.use"), use) if use else True)
    actual = read(ctx, "draft.edit_partition")
    return Decision(applies, same(actual, expected), expected, actual)


def r01(ctx):
    return category(ctx, "塑粉", "辅料类", "粉料")


def r02(ctx):
    return category(ctx, "喷胶棉", "辅料类")


def r03(ctx):
    return category(ctx, "珍珠棉|网布", "面料类", "面料来源", "material_text")


def r04(ctx):
    return category(ctx, "珍珠棉", "包材类", "成品包装防护", "material_text")


def r05(ctx):
    applies = together(same(read(ctx, "draft.role"), "MATERIAL"), same(read(ctx, "draft.edit_partition"), "面料类"))
    spec, tokens = read(ctx, "draft.specification"), read(ctx, "source.explicit_roll_width")
    valid = MISSING
    if spec is not MISSING:
        text = str(spec or "").replace(" ", "").casefold()
        if re.search("门幅|幅宽|布幅", text):
            valid = False
        elif tokens is not MISSING:
            valid = not any(str(t).replace(" ", "").casefold() in text for t in (tokens or []) if t)
    return Decision(applies, valid, "规格与门幅分栏", spec)


def r06(ctx):
    note = read(ctx, "draft.remark")
    applies = MISSING if note is MISSING else note not in (None, "")
    return Decision(applies, not bool(LOCATION.search(str(note))), "备注不含表格行号", note)


def r07(ctx):
    applies = together(same(read(ctx, "source.value_origin"), "explicit"),
                       same(read(ctx, "source.quantity"), 0),
                       same(read(ctx, "source.quantity_scope"), read(ctx, "draft.quantity_scope")))
    actual = read(ctx, "draft.quantity")
    return Decision(applies, same(actual, 0), 0, actual)


def r08(ctx):
    owners, children = read(ctx, "group.purchase_owner_count"), read(ctx, "group.child_purchase_count")
    source, saved = read(ctx, "group.source_purchase"), read(ctx, "group.saved_purchase")
    valid = together(same(owners, 1), same(children, 0), equal_quantity(saved, source))
    return Decision(same(read(ctx, "group.role"), "面料采购"), valid,
                    {"owners": 1, "children": 0, "quantity": source},
                    {"owners": owners, "children": children, "quantity": saved})


def converted_values(source, displayed):
    if not isinstance(source, dict) or not source or not isinstance(displayed, dict):
        return MISSING
    for key, value in source.items():
        original, shown = number(value), number(displayed.get(key))
        if original is None or shown is None:
            return MISSING
        precision = Decimal(1).scaleb(min(shown.as_tuple().exponent, 0))
        with localcontext() as context:
            context.prec = 64
            if (original * Decimal("0.9144")).quantize(precision, rounding=ROUND_HALF_UP) != shown:
                return False
    return True


def r09(ctx):
    source, draft = read(ctx, "source.unit"), read(ctx, "draft.unit")
    applies = together(MISSING if source is MISSING else source in ("码", "yd", "yard"),
                       MISSING if draft is MISSING else draft in ("米", "m", "M"))
    valid = together(same(read(ctx, "conversion.factor"), Decimal("0.9144")),
                     same(read(ctx, "conversion.prompt_shown"), True),
                     converted_values(read(ctx, "source.nonempty_quantities"), read(ctx, "conversion.presented_quantities")))
    return Decision(applies, valid, "按 0.9144 换算并展示原值和米数", ctx.get("conversion"))


def pe_source(ctx):
    return together(same(read(ctx, "source.use"), "面料来源"), same(read(ctx, "source.coating"), "PE"))


def r10(ctx):
    finish = read(ctx, "draft.finish")
    return Decision(pe_source(ctx), matches(finish, r"(?i)(?<![a-z])PE(?![a-z])"), "PE", finish)


def r11(ctx):
    applies = together(pe_source(ctx), same(read(ctx, "source.base_status"), "未写"))
    material = read(ctx, "draft.material")
    blank = MISSING if material is MISSING else material is None or not str(material).strip()
    return Decision(applies, blank, "基础材质留空", material)


def r12(ctx):
    source, size = ctx.get("source", {}), read(ctx, "draft.size")
    widths = [number(v) for v in source.get("widths") or []]
    valid, expected = MISSING, "取同片最大宽并保留原文"
    if widths and None not in widths and number(source.get("length")) is not None and "unit" in source:
        maximum = max(widths)
        expected = f"{source['length']}×{maximum} {source['unit'] or ''}".strip()
        if size is not MISSING:
            match = SIZE.fullmatch(str(size or ""))
            aliases = {"毫米": "mm", "米": "m", "厘米": "cm"}
            unit = str(source["unit"] or "").lower()
            actual_unit = str(match[3] or "").lower() if match else ""
            valid = bool(match and number(match[1]) == number(source["length"]) and number(match[2]) == maximum
                         and (not unit or aliases.get(actual_unit, actual_unit) == aliases.get(unit, unit)))
    preserved = same(read(ctx, "evidence.original_size_text"), read(ctx, "source.original_size_text"))
    return Decision(same(read(ctx, "source.size_form"), "单片明确两端宽"), together(valid, preserved),
                    expected, {"size": size, "original_size_text": read(ctx, "evidence.original_size_text")})


def r13(ctx):
    applies = together(same(read(ctx, "draft.edit_partition"), "管材类"), same(read(ctx, "measure.status"), "可靠"))
    actual, expected = read(ctx, "draft.unit_weight"), read(ctx, "measure.same_object_value")
    return Decision(applies, equal_quantity(actual, expected), expected, actual)


def r14(ctx):
    applies = together(same(read(ctx, "draft.edit_partition"), "管材类"), same(read(ctx, "measure.status"), "无可靠实测"))
    actual, expected = read(ctx, "draft.unit_weight"), read(ctx, "formula.erp_result")
    valid = together(same(read(ctx, "formula.applicable"), True), equal_quantity(actual, expected))
    return Decision(applies, valid, expected, actual)


def r15(ctx):
    supply, actual = read(ctx, "draft.supply"), read(ctx, "draft.purchase_required")
    applies = MISSING if supply is MISSING else supply in ("客供", "外供", "客户供料", "客户提供")
    return Decision(applies, same(actual, False), False, actual)


def required_flags(ctx, *fields):
    actual = {k: read(ctx, "draft." + k) for k in fields}
    return Decision(True, together(*(same(v, True) for v in actual.values())), dict.fromkeys(fields, True), actual)


def r16(ctx):
    return required_flags(ctx, "filled")


def r17(ctx):
    return required_flags(ctx, "filled", "matches_task")


def r18(ctx):
    return required_flags(ctx, "same_catalog", "contains_material")


def r19(ctx):
    return required_flags(ctx, "filled")


def r20(ctx):
    return required_flags(ctx, "bound", "unit_selected", "attributes_ok")


def r21(ctx):
    return required_flags(ctx, "fabric", "parent")


def r22(ctx):
    actual, expected = read(ctx, "draft.bom"), read(ctx, "draft.task")
    valid = together(same(read(ctx, "draft.same_product"), True), equal_quantity(actual, expected))
    return Decision(True, valid, expected, actual)


RULES = {fn.__name__.upper(): fn for fn in (
    r01, r02, r03, r04, r05, r06, r07, r08, r09, r10, r11,
    r12, r13, r14, r15, r16, r17, r18, r19, r20, r21, r22,
)}


def public_value(value):
    if value is MISSING:
        return None
    if isinstance(value, dict):
        return {k: public_value(v) for k, v in value.items()}
    if isinstance(value, Decimal):
        return format(value, "f")
    return value


def check_one(rule, point, context, reason=""):
    result = RULES[rule](context)
    if result.applies is False:
        status = SKIP
    elif context.get("_unknown") or result.applies is MISSING or result.valid is MISSING:
        status = UNKNOWN
    else:
        status = PASS if result.valid else FAIL
    return {
        "rule": rule, "status": status, "reason": context.get("_unknown") or reason,
        **{k: point.get(k) for k in ("product_id", "source_index", "sheet", "cell", "field", "line_id")},
        "expected": public_value(context.get("_expected", result.expected)),
        "actual": public_value(context.get("_actual", result.actual)),
    }


def check_observations(observations, questions=()):
    """只收内部取证结果。计划的未决问题也会阻止通过，单独列出，不重复计算规则项。"""
    details = []
    counts = Counter(dict.fromkeys((PASS, FAIL, UNKNOWN, SKIP), 0))
    try:
        for rule, point, context, reason in observations:
            item = check_one(rule, point, context, reason)
            counts[item["status"]] += 1
            details.append(item)
    except (ArithmeticError, KeyError, TypeError, ValueError, AttributeError) as exc:
        return {"exit_code": 2, "counts": {}, "items": [], "questions": [],
                "error": f"检查未完成，请核对取证字段和格式（{type(exc).__name__}）。"}
    incomplete = bool(questions or counts[FAIL] or counts[UNKNOWN] or not counts[PASS])
    return {"exit_code": int(incomplete), "counts": dict(counts), "items": details, "questions": list(questions)}
