"""从原表明确标注的长料长度、支数及其公式取得采购输入。"""
import re
import unicodedata
from decimal import Decimal, ROUND_CEILING

from openpyxl.utils.cell import column_index_from_string, get_column_letter

NUMBER = re.compile(r"\d+(?:\.\d+)?\Z")


def _header(text):
    return unicodedata.normalize("NFKC", str(text)).replace(" ", "").lower()


def _issue(raw, text):
    reasons = raw.setdefault("import_review_reasons", [])
    if text not in reasons:
        reasons.append(text)
    raw["import_material_matching_deferred"] = True


def apply_workbook_pipe_inputs(line, headers):
    raw = line["raw_values"]
    row = line["source_row_number"]
    headers = {col: _header(title) for col, title in headers.items()}
    lengths = set()
    for col, name in headers.items():
        value = str(raw.get(col, "")).strip()
        if not NUMBER.fullmatch(value) or not re.fullmatch(r"(?:原材料|长料|原料)长度\((?:m|米|mm|毫米)\)", name):
            continue
        length = Decimal(value) / (1000 if name.endswith(("(mm)", "(毫米)")) else 1)
        if length > 0:
            lengths.add(length)
    if len(lengths) == 1:
        length = lengths.pop()
        cut, count = str(line.get("length_value", "")), str(raw.get("tube_cut_piece_count", ""))
        if length.as_tuple().exponent >= -3 and not (NUMBER.fullmatch(cut) and NUMBER.fullmatch(count)
                                                       and length * 1000 < Decimal(cut) * Decimal(count)):
            raw["source_raw_bar_length_m"] = format(length.normalize(), "f")
        else:
            _issue(raw, "请核对原表长料长度、每根切割支数及切割长度。")
    elif lengths:
        _issue(raw, "原表有不同的长料长度，请确认实际使用的长度。")

    total_col = next((col for col, name in headers.items() if name in ("总耗", "总耗量", "总支数")), "")
    cut_col = next((col for col, name in headers.items() if name in ("每根切割支数", "切割支数")), "")
    branches = [col for col, name in headers.items() if name in ("采购根数", "支数", "支数(含损耗)")]
    for col, value in raw.items():
        if value != "切" or not re.fullmatch(r"[A-Z]{1,3}", col):
            continue
        index = column_index_from_string(col)
        if raw.get(get_column_letter(index + 2)) == "支":
            cut_col = get_column_letter(index + 1)
            branches.append(get_column_letter(index + 3))
            break
    if not (branches and total_col and cut_col):
        return
    for col in dict.fromkeys(branches):
        formula = line.get("source_formulas", {}).get(col, "")
        text = str(raw.get(col, "")).strip()
        if not formula and not NUMBER.fullmatch(text):
            continue
        base = f"={total_col}{row}/{cut_col}{row}"
        expression = formula.upper().replace("$", "").replace(" ", "")
        suffix = expression.removeprefix(base)
        if expression.startswith(base) and not suffix:
            raw.update(source_purchase_allowance_percent="0", pipe_plan_version=3)
        elif expression.startswith(base) and re.fullmatch(r"\*\d+(?:\.\d+)?", suffix) and 1 <= Decimal(suffix[1:]) <= 2:
            raw.update(source_purchase_allowance_percent=format(((Decimal(suffix[1:]) - 1) * 100).normalize(), "f"), pipe_plan_version=3)
        elif expression.startswith(base) and re.fullmatch(r"\+\d+", suffix):
            raw.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM",
                       purchase_allowance_custom_bar_count=int(suffix[1:]))
            demand, cuts = str(raw.get(total_col, "")), str(raw.get(cut_col, ""))
            if all(NUMBER.fullmatch(v) and Decimal(v) > 0 for v in (demand, cuts)):
                raw["workbook_pipe_fixed_quantity"] = {"demand_pieces": demand, "pieces_per_bar": cuts,
                                                        "source_bar_count": text, "formula": formula}
        elif NUMBER.fullmatch(text) and Decimal(text) > 0:
            demand, cuts = str(raw.get(total_col, "")), str(raw.get(cut_col, ""))
            if all(NUMBER.fullmatch(v) and Decimal(v) > 0 for v in (demand, cuts)):
                bars = Decimal(text).to_integral_value(rounding=ROUND_CEILING)
                extra = bars - (Decimal(demand) / Decimal(cuts)).to_integral_value(rounding=ROUND_CEILING)
                raw["workbook_pipe_fixed_quantity"] = {"demand_pieces": demand, "pieces_per_bar": cuts, "source_bar_count": text}
                if extra >= 0:
                    raw.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM",
                               purchase_allowance_custom_bar_count=int(extra))
                else:
                    _issue(raw, "原表采购支数不足以覆盖本行制造量，请核对库存或外供量。")
        elif formula:
            _issue(raw, "原表管材采购公式未识别且没有已计算的结果，请核对采购支数。")
        break
