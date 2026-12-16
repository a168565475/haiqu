"""对比原格与 ERP 单款预览的数量。实际原格独立于解析器输出，数值零也参与核对。"""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation, localcontext
import gzip
import json
from pathlib import Path
import re
from types import SimpleNamespace

from openpyxl.utils import get_column_letter as letter, column_index_from_string as index

from .workbook_layout import evaluate, normalize, read_book

LABELS = {
    "unit_consumption": ("单耗", "单耗量"),
    "total_consumption": ("总耗", "总耗量"),
    "purchase_consumption": ("单采购量", "单套用量", "用量"),
    "total_purchase_quantity": ("总采购量",),
    "source_order_quantity": ("订单量", "订单数量"),
    "budget_quantity": ("预算量",),
    "cut_piece_quantity": ("裁片量",),
    "inventory_quantity": ("库存",),
    "weight_grams": ("重量/g", "重量(g)", "单重量/g"),
    "branch_count": ("支数", "采购支数", "采购根数", "订料支数"),
    "length_value": ("长度(", "切割长度(", "长度"),
    "original_material_length": ("原材料长度", "原料长度", "长料长度"),
}
PER_UNIT = {"五金件", "塑料件类", "包材类"}
CLEAR = {"total_consumption", "budget_quantity", "purchase_consumption", "total_purchase_quantity"}


def number(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() and n >= 0 else None
    except InvalidOperation:
        return None


def lookup(cells, ref):
    match = re.fullmatch(r"([A-Z]+)(\d+)", ref or "")
    if match:
        return cells.get(int(match[2]), [{}])[0].get(match[1], "")


def product_cell(cells):
    for r, (values, _) in sorted(cells.items()):
        if r > 8:
            break
        for c, v in values.items():
            if normalize(v).strip(":") in {"产品数量", "订单数量"}:
                for i in range(index(c) + 1, index(c) + 5):
                    if letter(i) in values:
                        return f"{letter(i)}{r}"
    return ""


def quantities(page):
    """复算明确记录的换算。先独立找字段列，再核对解析器记录，防止错列同值通过。"""
    cells = {int(r): pair for r, pair in page["cells"].items()}
    plan = page["plan"]
    base = product_cell(cells)
    for section in plan["sections"]:
        for line in section["lines"]:
            raw = line["raw_values"]
            row = line["source_row_number"]
            values = cells[row][0]
            headers = cells[raw["workbook_source_header_row"]][0]
            info = raw.get("workbook_quantity", {})
            evidence = raw.get("workbook_quantity_cells", {})
            powder = line["part_name"] in {"塑粉", "喷塑粉"}
            label = section["title"]

            def entry(field, observed, refs, expected, rule, *, valid=True):
                ok = valid and expected is not None and expected == number(observed)
                return dict(row=row, section=label, name=line["part_name"], field=field, actual=str(observed),
                            refs=refs, original=[lookup(cells, ref) for ref in refs], rule=rule,
                            expected=str(expected) if expected is not None else None, match=ok)

            def source(field):
                col = next((c for c, name in headers.items() if normalize(name).startswith(LABELS[field])), "")
                return f"{col}{row}" if col else ""

            for field in LABELS:
                observed = line.get(field)
                if observed in ("", None):
                    continue
                recorded = evidence.get(field)
                ref, rule, valid = source(field), "原格", True
                if field in CLEAR and label in PER_UNIT:
                    valid = False
                if field == "source_order_quantity" and not recorded:
                    ref, rule = base, "适用件数取产品数量"
                    valid = not lookup(cells, source(field)) and str(observed) == str(plan["source_quantity"])
                elif field == "total_consumption" and info.get("usage_basis") == "purchase_per_unit":
                    a, b = source("purchase_consumption"), source("source_order_quantity")
                    if not lookup(cells, b):
                        b = base
                    rate, count = (number(lookup(cells, cell)) for cell in (a, b))
                    with localcontext() as ctx:
                        ctx.prec = 64
                        computed = rate * count if rate is not None and count is not None else None
                    yield entry(field, observed, [a, b], computed, "单采购量×适用件数",
                                valid=valid and info.get("usage_formula") == "purchase_consumption * source_order_quantity")
                    continue
                elif powder and field == "total_consumption":
                    ref, rule = raw.get("workbook_powder_net_cell", ""), "塑粉净箱数"
                    valid = recorded == ref and normalize(headers.get(re.sub(r"\d+", "", ref), "")) in {"箱数", "塑粉箱数"}
                elif powder and field in {"budget_quantity", "total_purchase_quantity"}:
                    ref, rule = recorded, "塑粉单位邻格"
                    units = [index(c) for c, text in values.items() if text in {"箱", "公斤", "千克", "kg", "KG"}]
                    valid = bool(ref and any(ref == f"{letter(i + off)}{row}" for i in units
                                             for off in (1, -1, -2) if i + off > 0))
                elif field == "unit_consumption" and recorded and recorded == source("purchase_consumption"):
                    ref, rule = source("purchase_consumption"), "单采购量带出单耗"
                    valid = label not in {"面料类", "辅料类"} or info.get("usage_basis") == "purchase_per_unit"
                elif field == "unit_consumption" and not recorded and raw.get("units_per_box"):
                    with localcontext() as ctx:
                        ctx.prec = 18
                        rate = Decimal(1) / int(raw["units_per_box"])
                    size = re.escape(raw["units_per_box"])
                    refs = [f"{c}{row}" for c, text in values.items()
                            if re.search(rf"(?:每箱装?|一箱装)\s*{size}\s*(?:件|张|把|个|套)"
                                         rf"|(?<![\d.]){size}\s*(?:件|张|把|个|套)\s*[/／]\s*箱", text)]
                    yield entry(field, observed, refs, rate, "每箱件数取倒数", valid=bool(refs))
                    continue
                else:
                    valid = valid and recorded == ref
                yield entry(field, observed, [ref], number(lookup(cells, ref)), rule, valid=valid)

            if raw.get("workbook_pieces_per_product") is not None:
                ref = source("cut_piece_quantity")
                yield entry("pieces_per_product", raw["workbook_pieces_per_product"], [ref],
                            number(lookup(cells, ref)), "裁片量", valid=evidence.get("cut_piece_quantity") == ref)
            if raw.get("unit_material_weight_kg"):
                ref = source("weight_grams")
                grams = number(lookup(cells, ref))
                yield entry("unit_material_weight_kg", raw["unit_material_weight_kg"], [ref],
                            None if grams is None else grams / 1000, "克÷1000")
            if raw.get("tube_cut_piece_count"):
                ref = next((f"{letter(index(c) + 1)}{row}" for c, val in values.items()
                            if val == "切" and values.get(letter(index(c) + 2)) == "支"), None)
                if not ref:
                    ref = next((f"{c}{row}" for c, name in headers.items() if "切割支数" in name), "")
                yield entry("tube_cut_piece_count", raw["tube_cut_piece_count"], [ref],
                            number(lookup(cells, ref)), "每根切割支数")
            if raw.get("source_raw_bar_length_m"):
                ref = source("original_material_length")
                length = number(lookup(cells, ref))
                mm = any(token in normalize(headers.get(re.sub(r"\d+", "", ref), "")) for token in ("mm", "毫米"))
                yield entry("source_raw_bar_length_m", raw["source_raw_bar_length_m"], [ref],
                            length / 1000 if mm and length is not None else length, "毫米÷1000" if mm else "长料米数")


def check_page(page):
    from apps.boms.import_quantity_policy import apply_workbook_policy

    status = evaluate(page)
    if "plan" not in page:
        return {**status, "unverified": "解析失败"}
    plan = page["plan"]
    qty = number(plan["source_quantity"])
    if not qty or qty != int(qty):
        return {**status, "unverified": "无法独立确定产品数量"}
    cells = {int(r): pair for r, pair in page["cells"].items()}
    if number(lookup(cells, product_cell(cells))) != qty:
        return {**status, "unverified": "产品数量与表头不符"}
    apply_workbook_policy(plan, SimpleNamespace(quantity=int(qty), packaging_method=""))
    summary = plan["calculation_summary"]
    original = Counter(f"{c}{r}" for r, (v, f) in cells.items() for c in v.keys() | f.keys())
    assigned = Counter(ref for item in summary["cell_coverage"] for ref in item["cells"])
    if assigned != original or any(item["status"] != "导入明细" and not item.get("reason")
                                   for item in summary["cell_coverage"]):
        raise ValueError(f"{page['sheet']} 存在重复、漏记或未解释的原格")
    checked = list(quantities(page))
    return {**status, "coverage": summary["cell_coverage"], "counts": summary["cell_counts"],
            "ai_review": summary["ai_review"], "quantities": checked,
            "mismatches": [item for item in checked if not item["match"]],
            "review": summary["import_review"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    items = json.loads(args.manifest.read_bytes())["2025年BOM"]
    with gzip.open(args.output, "xt", encoding="utf-8") as out:
        for b in items:
            if b.get("tabs"):
                book = read_book(args.folder / b["file"], b)
                for page in book["pages"]:
                    report = dict(file=b["file"], sha=b["sha"], **check_page(page))
                    print(json.dumps(report, ensure_ascii=False, default=str), file=out)


if __name__ == "__main__":
    main()
