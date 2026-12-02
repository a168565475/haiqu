"""按最终合同的可见单元格保存显示修改，保留原合同的其他 XLSX 部件。"""
import re
import unicodedata
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP, localcontext
from difflib import SequenceMatcher
from io import BytesIO
from itertools import groupby
from math import ceil
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.xml.functions import tostring

from .fabric_purchase_sheet_template import (
    DRAWING_PATH, MAIN, NS, SHEET_PATH, STYLES_PATH, FabricPurchaseSheetTemplateError,
    _decimal_text, _numeric_style, _set_value,
)


def sheet_dimensions(ws, edits=()):
    # 原版在打印区外有仅含样式的空列。编辑清空末列后仍保留原边界。
    last_column = max([c.column for c in ws._cells.values() if c.value is not None]
                      + [area.max_col for area in ws.merged_cells.ranges]
                      + [coordinate_to_tuple(address)[1] for address in edits] + [1])
    widths = []
    for index in range(1, last_column + 1):
        dim = next((dim for dim in ws.column_dimensions.values() if dim.min <= index <= dim.max), None)
        width = dim.width if dim else ws.sheet_format.defaultColWidth or 8.43
        widths.append(0 if dim and dim.hidden else int(width * 7 + 5))
    heights = [0 if ws.row_dimensions[i].hidden else float(ws.row_dimensions[i].height or ws.sheet_format.defaultRowHeight or 15) * 4 / 3
               for i in range(1, ws.max_row + 1)]
    return widths, heights


def _update_formula_caches(cells, changed):
    """本导出器生成的明细乘法在合计之前，只更新受影响或尚无显示值的公式。"""
    def operand(address, *, sum_term):
        cell = cells.get(address)
        if cell is None:
            return Decimal(0)
        kind = cell.get("t", "n")
        value = cell.findtext("m:v", namespaces=NS)
        if kind == "e":
            return value
        if kind != "n":
            if sum_term:
                return Decimal(0)
            text = "".join(node.text or "" for node in cell.findall(".//m:is//m:t", NS)).strip()
            if len(text) <= 64 and re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", text):
                return Decimal(text)
            return "#VALUE!"
        return Decimal(value) if value else Decimal(0)

    with localcontext() as ctx:
        ctx.prec = 160
        for address, cell in cells.items():
            formula = cell.findtext("m:f", namespaces=NS)
            if not formula:
                continue
            multiply = re.fullmatch(r"ROUND\(([A-Z]+\d+)\*([A-Z]+\d+),(\d+)\)", formula)
            total = re.fullmatch(r"SUM\(([A-Z]+)(\d+):\1(\d+)\)", formula)
            if multiply:
                sources = list(multiply.groups()[:2])
            elif total:
                col, start, end = total.groups()
                sources = [f"{col}{i}" for i in range(int(start), int(end) + 1)]
            else:
                continue
            cached = cell.find("m:v", NS)
            if cached is not None and cached.text and changed.isdisjoint(sources):
                continue
            values = [operand(ref, sum_term=bool(total)) for ref in sources]
            error = next((v for v in values if isinstance(v, str)), None)
            if cached is None:
                cached = ET.SubElement(cell, f"{{{MAIN}}}v")
            if error:
                cell.set("t", "e")
                cached.text = error
            else:
                cell.attrib.pop("t", None)
                result = sum(values)
                if multiply:
                    precision = Decimal(1).scaleb(-int(multiply[3]))
                    result = (values[0] * values[1]).quantize(precision, rounding=ROUND_HALF_UP)
                cached.text = _decimal_text(result)
            changed.add(address)


def _insert_ordered(parent, tag, key, position, **attributes):
    node = ET.Element(f"{{{MAIN}}}{tag}", attributes)
    index = next((i for i, child in enumerate(parent) if child.tag != node.tag or key(child) > position), len(parent))
    parent.insert(index, node)
    return node


def _set_display_text(target, original, text):
    _set_value(target, text)
    if not text or not isinstance(original, CellRichText):
        return
    # 原版标题和条款有多种字形。原样文字沿用各段格式，新输入沿用插入处的字形。
    fonts = [part.font if isinstance(part, TextBlock) else None for part in original for char in str(part)]
    if not fonts:
        return
    runs = CellRichText()
    for kind, i, j, start, end in SequenceMatcher(None, str(original), text).get_opcodes():
        if end == start:
            continue
        patch_fonts = fonts[i:j] if kind == "equal" else [fonts[min(i, len(fonts) - 1)]] * (end - start)
        for font, chars in groupby(zip(patch_fonts, text[start:end]), key=lambda item: item[0]):
            part = "".join(char for _, char in chars)
            runs.append(TextBlock(font, part) if font is not None else part)
    target.remove(target.find("m:is", NS))
    target.append(ET.fromstring(tostring(runs.to_tree())))


def _fit_text(text, cell, widths, heights, ws, row, target, styles, wrap_styles):
    if not text:
        return
    area = next((area for area in ws.merged_cells.ranges if area.min_row == cell.row and area.min_col == cell.column), None)
    width = sum(widths[cell.column - 1:area.max_col if area else cell.column])
    font = float(cell.font.sz or 11)
    capacity = max(1, int((width - 5) / (font * 2 / 3)))
    lines = sum(max(1, ceil(sum(2 if unicodedata.east_asian_width(c) in {"W", "F"} else 1 for c in line) / capacity))
                for line in text.split("\n"))
    if lines <= 1:
        return
    if not cell.alignment.wrap_text:
        old = int(target.get("s", "0"))
        if old not in wrap_styles:
            xfs = styles.find("m:cellXfs", NS)
            style = deepcopy(xfs[old])
            alignment = style.find("m:alignment", NS)
            if alignment is None:
                alignment = ET.SubElement(style, f"{{{MAIN}}}alignment")
            alignment.set("wrapText", "1")
            alignment.attrib.pop("shrinkToFit", None)
            style.set("applyAlignment", "1")
            wrap_styles[old] = str(len(xfs))
            xfs.append(style)
            xfs.set("count", str(len(xfs)))
        target.set("s", wrap_styles[old])
    other_height = sum(heights[cell.row:area.max_row]) * .75 if area else 0
    needed = min(409, lines * font * 1.4 + 6 - other_height)
    existing = float(row.get("ht", heights[cell.row - 1] * .75))
    if needed > existing:
        row.set("ht", str(needed))
        row.set("customHeight", "1")


def _apply_edits(workbook, root, cells, edits, styles):
    ws = workbook.active
    widths, heights = sheet_dimensions(ws)
    rows = {int(row.get("r")): row for row in root.findall("m:sheetData/m:row", NS)}
    wrap_styles = {}
    for address, text in edits.items():
        row_num, col = coordinate_to_tuple(address)
        if row_num > len(heights) or col > len(widths) or not heights[row_num - 1] or not widths[col - 1]:
            raise FabricPurchaseSheetTemplateError(f"{address} 超出合同可见范围。")
        cell = ws[address]
        if isinstance(cell, MergedCell):
            raise FabricPurchaseSheetTemplateError(f"{address} 是合并区域内部，请编辑该区域左上角。")
        if row_num not in rows:
            rows[row_num] = _insert_ordered(root.find("m:sheetData", NS), "row", lambda n: int(n.get("r")), row_num, r=str(row_num))
        if address not in cells:
            cells[address] = _insert_ordered(rows[row_num], "c", lambda n: coordinate_to_tuple(n.get("r"))[1], col, r=address)
        target = cells[address]
        # 只在原本是数字或公式的格内还原数值。系统号、前导零和公式样文本按原文保留。
        numeric = (cell.value is not None and cell.data_type in {"n", "f"} and len(text) <= 64
                   and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", text)
                   and len(text.replace(".", "").lstrip("-0")) <= 15)
        if numeric:
            _set_value(target, Decimal(text))
        else:
            _set_display_text(target, cell.value, text)
            _fit_text(text, cell, widths, heights, ws, rows[row_num], target, styles, wrap_styles)
    changes = {i: float(row.get("ht")) - heights[i - 1] * .75 for i, row in rows.items()
               if i <= len(heights) and row.get("ht") and heights[i - 1] and abs(float(row.get("ht")) - heights[i - 1] * .75) > .01}
    return changes, wrap_styles


def _extend_number_formats(ws, cells, styles, changed):
    cache = {}
    for address in changed:
        target = cells[address]
        if target.get("t", "n") != "n" or not (text := target.findtext("m:v", namespaces=NS)):
            continue
        value = Decimal(text)
        decimals = _decimal_text(value).partition(".")[2]
        fmt = re.fullmatch(r'0(?:\.([#0]+))?(?:" (.*)")?', ws[address].number_format)
        if fmt and len(decimals) > len(fmt[1] or ""):
            _numeric_style(styles, target, value, cache, suffix=fmt[2] or "")
    return bool(cache)


def apply_display_cells(data, edits, *, fill_formula_caches=False):
    if not edits and not fill_formula_caches:
        return data
    with ZipFile(BytesIO(data)) as source:
        root = ET.fromstring(source.read(SHEET_PATH))
        cells = {c.get("r"): c for c in root.findall("m:sheetData/m:row/m:c", NS)}
        changed = set(edits)
        updates = {SHEET_PATH: root}
        if edits:
            workbook = load_workbook(BytesIO(data), rich_text=True)
            try:
                styles = ET.fromstring(source.read(STYLES_PATH))
                row_changes, wrap_styles = _apply_edits(workbook, root, cells, edits, styles)
                _update_formula_caches(cells, changed)
                if _extend_number_formats(workbook.active, cells, styles, changed) or wrap_styles:
                    updates[STYLES_PATH] = styles
                if row_changes and DRAWING_PATH in source.namelist():
                    drawing = ET.fromstring(source.read(DRAWING_PATH))
                    for anchor in drawing:
                        start = anchor.findtext("xdr:from/xdr:row", namespaces=NS)
                        if start is not None:
                            shift = sum(delta for i, delta in row_changes.items() if i <= int(start))
                            for offset in anchor.findall(".//a:off", NS):
                                if "y" in offset.attrib:
                                    offset.set("y", str(int(offset.get("y")) + round(shift * 12700)))
                    updates[DRAWING_PATH] = drawing
            finally:
                workbook.close()
        else:
            _update_formula_caches(cells, changed)
        output = BytesIO()
        with ZipFile(output, "w") as target:
            for item in source.infolist():
                part = updates.get(item.filename)
                target.writestr(item, ET.tostring(part, encoding="utf-8", xml_declaration=True) if part is not None else source.read(item))
        return output.getvalue()
