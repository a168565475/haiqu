"""从完整的检查清单生成摘要，回读时保留保存当时的检查结论。"""
from ..import_plan.checks import FAIL, UNKNOWN


def _text(value):
    # 表名等业务文字不能另起一行冒充检查结论。
    return " ".join(str(value).split()).replace("全部核对通过", "〔原文省略〕")


def _location(item):
    if item.get("sheet") and item.get("cell"):
        return f'{item["sheet"]}!{item["cell"]} '
    if item.get("product_id"):
        return f'产品行 {item["product_id"]} '
    return ""


def review(plan, checks, blockers):
    """只保留定位、规则和提问，不复制原格、检查值或整份计划。"""
    notes = {FAIL: [], UNKNOWN: []}
    for item in checks["items"]:
        group = notes.get(item["status"])
        if group is not None and len(group) < 5:
            group.append(_text(f'{_location(item)}{item["rule"]} {item["reason"]}'))
    questions = [_text(_location(q) + q["message"]) for q in checks["questions"]]
    # 例如纯文本品名、产品资料冲突，仅在草稿校验环节才会产生。
    for field, message in blockers.items():
        if field != "questions":
            questions.append(_text(message))
    return {"task": plan["task"], "issues": notes, "questions": questions}


def _issues(review, counts, status):
    count = counts.get(status)
    if count is None:
        return "未核实"
    items = review.get("issues", {}).get(status, [])
    detail = " / ".join(items)
    if count > len(items):
        detail += f"（另有 {count - len(items)} 项，详见检查清单）"
    return f"{count} 项 {detail}".rstrip()


def render(review, code, counts, *, saved=None, diff=None, blocked=False, readback_error=False):
    """预览无写入。保存后始终以原回执列款，另标本次回读差异。"""
    if type(code) is not int or code not in (0, 1, 2):
        code = None
    if readback_error:
        numbers = versions = lines = "未核实"
    elif saved:
        numbers = " / ".join(_text(d["bom_number"]) for d in saved)
        versions = " / ".join(f'V{d["version_number"]}' for d in saved)
        sizes = [d["line_count"] for d in saved]
        parts = f'，逐款 {" / ".join(map(str, sizes))}' if len(sizes) > 1 else ""
        pending = sum(d.get("pending_new_count") or 0 for d in saved)
        if pending:
            parts += f"，待新建品名 {pending} 行"
        state = "回读相符" if diff["matched"] else "原回执，回读不符，请核对后续变化"
        lines = f"{sum(sizes)} 行（{state}{parts}）"
    else:
        numbers, versions = "未保存", "—"
        lines = "0 行（仅预览，暂不能保存）" if blocked else "0 行（本次未保存）"
    if code not in (0, 1):
        counts = {}
    questions = "未核实"
    if code in (0, 1) and "questions" in review:
        questions = " ".join(f"{i}. {q}" for i, q in enumerate(review["questions"], 1)) or "无"
    return "\n".join((
        f'任务号　{_text(review.get("task") or "未核实")}',
        f"BOM 号　{numbers}",
        f"版本　{versions}",
        f"已保存行数　{lines}",
        f'检查退出码　{code if code is not None else "未核实"}',
        f"违规项　{_issues(review, counts, FAIL)}",
        f"资料不足项　{_issues(review, counts, UNKNOWN)}",
        f"待经办人回答的问题　{questions}",
    ))
