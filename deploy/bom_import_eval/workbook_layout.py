"""用原表格址普查版式。期望行直接从原表枚举，不用解析器产出的行作分母。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from openpyxl.utils import column_index_from_string as index


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).lower()


def main_values(values, end=17):
    return {k: normalize(v) for k, v in values.items() if index(k) <= end and normalize(v)}


def header_type(values):
    names = set(main_values(values).values())
    if "序号" not in names and not names.intersection({"配件名称", "品名", "裁片名称", "物料名称"}):
        return ""
    if any(s.startswith(("单采购量", "总采购量", "裁片量", "单套用量")) for s in names):
        return "FABRIC"
    if "单耗" in names:
        return "PROFILE" if "总耗" in names or "材料硬度" in names else "ACCESSORY"
    return ""


def title_type(title):
    title = normalize(title)
    for kind, names in (("PROFILE", ("型材", "管材")), ("FABRIC", ("面料", "面辅料", "布料", "辅料")),
                        ("ACCESSORY", ("配件", "五金件"))):
        if any(word + "清单" in title for word in names):
            return kind
    return "其他标题" if title else "缺标题"


def signature(kind, title, header):
    # 主表 A:Q，右侧仅纳入继续的主表字段。型号称重附表、颜色和检验说明不定义新模板。
    labels = []
    for col, value in header.items():
        name = normalize(value)
        if index(col) > 17 and not name.startswith(
                ("备注", "采购支数", "订料支数", "支数", "长料", "配件面积", "单重kg", "单支重量",
                 "一套面积", "总面积", "箱数", "塑粉箱数", "总重量", "订单总重量", "重量kg")):
            continue
        if name:
            labels.append((col, name))
    return kind, title_type(title), tuple(labels)


def reference(cells):
    """独立标记物料候选、计算块和表头。序号不是必填，附表不算新物料。"""
    headers, candidates, calculations = {}, {}, set()
    kind, side = "", False
    for row, (values, formulas) in sorted(cells.items()):
        mode = header_type(values)
        if mode:
            kind, side = mode, False
            before = cells.get(row - 1, [{}])[0]
            headers[row] = signature(kind, before.get("A", ""), values)
            continue
        if not kind:
            continue
        main = main_values(values, 14)
        if not main:
            continue
        if ("型号" in main.values() and any("每公斤" in x or "单个重量" in x for x in main.values())):
            side = True
        if any(main.get(k) in {"总共", "共计", "合计", "总计", "小计"} for k in ("A", "B", "D", "E")):
            side = True
        serial = main.get("A", "").isdigit()
        named = main.get("D") or (kind == "FABRIC" and (main.get("E") or main.get("B")))
        quantity = any(k in main or k in formulas for k in ("L", "M", "N") if kind == "FABRIC")
        quantity |= kind != "FABRIC" and ("I" in main or "J" in main)
        if side and not (serial and named and quantity and main.get("K")):
            calculations.add(row)
            continue
        if ("D" in main or (named and (serial or quantity or "G" in main or "K" in main))
                or ("L" in main or "M" in main) and (serial or "G" in main) and quantity):
            candidates[row] = kind
    return headers, candidates, calculations


def evaluate(page):
    cells = {int(k): pair for k, pair in page["cells"].items()}
    headers, expected, aux = reference(cells)
    plan = page.get("plan", {})
    real = {line["source_row_number"] for s in plan.get("sections", []) for line in s["lines"]}
    original = plan.get("calculation_summary", {}).get("source_sections", [])
    found = {s["source_header_row"]: s.get("section_type", title_type(s["title"])) for s in original}
    missing_headers = sorted(headers.keys() - found.keys())
    mismatched = [i for i, (kind, _, _) in headers.items() if i in found and found[i] != kind]
    missing = sorted(expected.keys() - real)
    extra = sorted(aux & real)
    return dict(sheet=page["sheet"], layout=list(dict.fromkeys(headers.values())),
                headers=list(headers), missing_headers=missing_headers, wrong_headers=mismatched,
                expected=len(expected), rows=len(real), missing=missing, auxiliary_as_lines=extra,
                error=page.get("error", ""), complete=bool(headers and real) and not any(
                    (missing_headers, mismatched, missing, extra, page.get("error"))))


def census(books):
    variants, files = Counter(), []
    for book in books:
        pages = [evaluate(p) for p in book["pages"]]
        # 同一文件内相同分色、同构子页只算一次。多种版式并存时按有序组合单列。
        key = tuple(dict.fromkeys(tuple(p["layout"]) for p in pages))
        variants[key] += 1
        files.append(dict(file=book["file"], sha=book["sha"], pages=pages, signature=key,
                          complete=all(p["complete"] for p in pages)))
    labels = {key: f"L{i:02}" for i, (key, _) in enumerate(variants.most_common(), 1)}
    counts = Counter()
    for item in files:
        item["layout"] = labels[item.pop("signature")]
        counts[item["layout"]] += int(item["complete"])
    return dict(layouts=[dict(id=label, books=variants[key], complete=counts[label], signature=key)
                         for key, label in labels.items()], files=files)


def read_book(path, manifest):
    from apps.boms import workbook_import as parser

    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != manifest["sha"] or path.name != manifest["file"]:
        raise ValueError("原件与清单不符")
    pages = []
    grid = parser._open_grid(path, path.name)
    try:
        for tab in manifest["tabs"]:
            grid.select_sheet(grid.sheet_names.index(tab["sheet"]))
            cells = {}
            for r in range(1, grid.max_row + 1):
                pair = parser._raw_row(grid, r)
                if any(pair):
                    cells[r] = pair
            pages.append(dict(sheet=grid.sheet_name, cells=cells))
    finally:
        grid.close()
    for page in pages:
        try:
            page["plan"] = parser.parse_bom_workbook(path, path.name, sheet_name=page["sheet"],
                                                     catalog_categories={})
        except parser.BomWorkbookError as exc:
            page["error"] = str(exc)
    return dict(file=path.name, sha=digest, pages=pages)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("manifest", type=Path, help="原件哈希、文件名和可见用料工作表清单")
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    items = json.loads(args.manifest.read_bytes())["2025年BOM"]
    books = (read_book(args.folder / b["file"], b) for b in items if b.get("tabs"))
    result = census(books)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
