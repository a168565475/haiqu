"""按原格核对解析产物。未知行保留原文，明确交给客户端核实。"""
from collections import Counter, defaultdict
import re

from openpyxl.utils import get_column_letter

ERRORS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!"}
META = {"产品名称", "产品规格", "产品备注", "产品编号", "产品数量", "订单编号", "合同编号", "生产单号", "订单数量"}


def _outside_reason(row, values, formulas, labels, first_header, lines, merges):
    if row in labels:
        return labels[row]
    first = "".join(values.get("A", "").split()).rstrip("：:")
    if row < first_header and (first in META or row == 1 and "公司" in first):
        return "表头及产品信息"
    if set(values) == {"C"} and values["C"].startswith("表面喷塑处理"):
        return "喷塑工艺说明"
    if set(values) <= {"A", "K"} and first.isdigit() and any(
            top < row <= bottom and left == 4 and top in lines for top, bottom, left, right in merges):
        return "合并明细续行，仅序号或单位，无独立用量"
    if set(values) <= {"H", "K", "N"} and "H" in values and "N" in values:
        ref = re.fullmatch(r"=\$?N\$?(\d+)", formulas.get("N", ""), re.I)
        if ref and int(ref[1]) < row and any(
                line["raw_values"].get("N") == values["N"] for _, line in lines.get(int(ref[1]), [])):
            return "已有物料总采购量的直接引用，避免重复计入"
    return ""


def cell_coverage(grid, sections, labels, warnings):
    lines = defaultdict(list)
    for section in sections:
        for line in section["lines"]:
            lines[line["source_row_number"]].append((section["title"], line))

    rows, reviews, counts = [], [], Counter()
    first_header = min(labels)
    hidden = getattr(grid, "hidden_rows", set())
    for r in range(1, grid.max_row + 1):
        values, formulas = {}, {}
        for col in range(1, grid.max_column + 1):
            letter = get_column_letter(col)
            value, formula = grid.value(r, col), grid.formula(r, col)
            if value:
                values[letter] = value
            if formula:
                formulas[letter] = formula
        keys = list(dict.fromkeys([*values, *formulas]))
        if not keys:
            continue
        refs = [f"{c}{r}" for c in keys]
        issues = []
        if r in warnings:
            issues.append(warnings[r])
        if r in hidden:
            issues.append("隐藏行，请确认是否采用。")
        error_cells = [f"{c}{r}" for c in keys if values.get(c) in ERRORS or c in formulas and c not in values]
        if error_cells:
            issues.append("公式错误或缺少缓存值：" + "、".join(error_cells))
        record = {"row": r, "cells": refs}
        if r in lines:
            for title, line in lines[r]:
                raw = line["raw_values"]
                kind = raw.get("workbook_review_kind")
                if title == "待核分类" and kind != "component_source":
                    issues.append("请按原格核定物料分类。")
                if title == "待核分类" or kind == "category_conflict":
                    issues.extend(raw.get("import_review_reasons", ()))
                if raw.get("workbook_invalid_amounts"):
                    issues.append("数量栏存在非数字，核对 " + "、".join(
                        sorted(set(raw["workbook_invalid_amounts"].values()))))
                if any(raw.get(k) != v for k, v in values.items()) or any(
                        line["source_formulas"].get(k) != v for k, v in formulas.items()):
                    issues.append("原格未完整保留，请核对原行。")
            record["status"] = "导入明细"
        else:
            reason = _outside_reason(r, values, formulas, labels, first_header, lines, grid.merges)
            if not reason or (r not in labels and formulas and set(formulas) - set(values)):
                issues.append("未能归类，核对是否为用料、续行或附表。")
            else:
                record.update(status="非物料", reason=reason)
        if issues:
            reason = " ".join(dict.fromkeys(issues))
            reviews.append({"row": r, "cells": refs, "reason": reason})
            record.update(status="待核", reason=reason)
            if r not in lines:
                # 即使未生成为物料，也必须在原始附件之外留下待核依据。
                record.update(values=values, formulas=formulas)
        counts[record["status"]] += len(refs)
        rows.append(record)
    return {"cell_coverage": rows, "cell_counts": dict(counts), "ai_review": reviews}
