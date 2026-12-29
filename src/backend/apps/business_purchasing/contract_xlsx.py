"""合同 Excel：和 PDF 同样的内容和顺序，发给供应商还能改。只读合同快照。"""
import math
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins

from .contract_images import fit, shrink
from .contract_pdf import _anchors, _batch_total, _columns
from .emphasis import RED_LABELS, cut, mark, plain, runs

LINE = Side(style="thin", color="000000")
BORDER = Border(left=LINE, right=LINE, top=LINE, bottom=LINE)
GRAY = PatternFill("solid", fgColor="D9D9D9")
CHARS = 150  # 整行大约能放多少个半角字符，用来估行高


MAX_HEIGHT = 400
BIG = 1.4  # 加大的字大约多占这么多


def _pieces(text, width):
    """一行最高 409 磅，放不下的切成几段，每段一行。"""
    marked, text = str(text or ""), plain(text)
    if any(big for _, _, big in runs(marked)):
        width = width / BIG
    limit = int((MAX_HEIGHT - 6) / (14 * BIG if marked != text else 14))
    pieces, current = [], []
    for part in text.split("\n"):
        step = max(int(width // 2) * limit, 1)
        for piece in [part[index:index + step] for index in range(0, len(part), step)] or [""]:
            if current and _lines("\n".join([*current, piece]), width) > limit:
                pieces.append("\n".join(current))
                current = []
            current.append(piece)
    pieces = [*pieces, "\n".join(current)]
    return cut(marked, pieces) if marked != text else pieces


def _height(text, width):
    """带加大字的行要更高。"""
    height, used, big_line = 6, 0, False
    for char, big in [(char, big) for part, _, big in runs(text) for char in part] + [("\n", False)]:
        if char == "\n":
            height += max(1, math.ceil(used / max(width, 1))) * 14 * (BIG if big_line else 1)
            used, big_line = 0, False
        else:
            used, big_line = used + _width(char) * (BIG if big else 1), big_line or big
    return height


def _rich(text, size, bold):
    """有标红、加大的才用富文本，其余还是普通文字。"""
    parts = runs(text)
    if not any(red or big for _, red, big in parts):
        return text
    return CellRichText([TextBlock(InlineFont(rFont="宋体", sz=round(size * 1.35) if big else size, b=bold or None,
                                              color="FFFF0000" if red else "FF000000"), part) for part, red, big in parts])


def _write(cell, value, *, bold=False, center=False, size=10, number=None):
    cell.value = _rich(value, size, bold) if isinstance(value, str) else value
    if isinstance(value, str):
        cell.data_type = "s"  # 以等号开头的也只当文字，不当公式
    cell.font = Font(name="宋体", size=size, bold=bold)
    cell.alignment = Alignment(horizontal="center" if center else "left", vertical="center", wrap_text=True)
    if number:
        cell.number_format = number


def _width(text):
    return sum(2 if ord(char) > 255 else 1 for char in str(text or ""))


def _lines(text, width):
    return sum(max(1, math.ceil(_width(part) / max(width, 1))) for part in str(text or "").split("\n"))


class _Sheet:
    def __init__(self, snapshot, images):
        self.snapshot, self.images = snapshot, images
        self.book = Workbook()
        self.sheet = self.book.active
        self.sheet.title = snapshot["title"]
        self.columns = _columns(snapshot)
        total = sum(width for _, _, width in self.columns)
        self.widths = [CHARS * width / total for _, _, width in self.columns]
        for index, width in enumerate(self.widths, 1):
            self.sheet.column_dimensions[get_column_letter(index)].width = width
        self.last, self.row = len(self.columns), 1

    def merge(self, top, left, bottom, right):
        for row in self.sheet.iter_rows(top, bottom, left, right):
            for cell in row:
                cell.border = BORDER
        if (top, left) != (bottom, right):
            self.sheet.merge_cells(start_row=top, start_column=left, end_row=bottom, end_column=right)

    def full(self, text, *, height=None, **style):
        pieces = _pieces(text, CHARS * 0.92)
        for piece in pieces[:-1]:
            self.full(piece, **style)
        text = pieces[-1]
        self.merge(self.row, 1, self.row, self.last)
        _write(self.sheet.cell(self.row, 1), text, **style)
        self.sheet.row_dimensions[self.row].height = min(height or _height(text, CHARS * 0.92), 409)
        self.row += 1

    def picture(self, pk, row, column, max_width, max_height, offset=0):
        found = shrink(self.images.get(pk))
        if not found:
            return
        stream, width, height = found
        image = Image(stream)
        image.width, image.height = fit(width, height, max_width, max_height)
        self.sheet.add_image(image, f"{get_column_letter(column)}{row + offset}")

    def head(self):
        self.full(self.snapshot["title"], height=34, bold=True, center=True, size=18)
        people = "    ".join(f"{person['label']}：{person['name']}" for person in self.snapshot["people"])
        self.full(f"合同编号：{self.snapshot['order_no']}    {people}    日期：{self.snapshot['signed_on']}", bold=True, center=True)
        self.full(f"购货单位：{self.snapshot['buyer']}（以下简称甲方）", bold=True)
        self.full(f"供货单位：{self.snapshot['supplier']}（以下简称乙方）", bold=True)

    def goods(self):
        position = {key: index for index, (key, _, _) in enumerate(self.columns, 1)}
        self.merge(self.row, position["label"], self.row, position["value"])
        for index, (_, title, _) in enumerate(self.columns, 1):
            cell = self.sheet.cell(self.row, index)
            cell.border, cell.fill = BORDER, GRAY
            if title:
                _write(cell, title, bold=True, center=True)
        self.sheet.row_dimensions[self.row].height = 30
        self.sheet.print_title_rows = f"{self.row}:{self.row}"
        self.row += 1
        for product in self.snapshot["products"]:
            self.product(product, position)
        totals = self.snapshot["totals"]
        self.merge(self.row, 1, self.row, position["quantity"] - 1)
        values = {"quantity": totals["quantity"], "cartons": float(totals["cartons"] or 0) or None, "amount": float(totals["amount"])}
        values |= {f"batch{index}": _batch_total(self.snapshot, index) for index in range(len(self.snapshot["batches"]))}
        for key, column in position.items():
            cell = self.sheet.cell(self.row, column)
            cell.border, cell.fill = BORDER, GRAY
            if key in values:
                _write(cell, values[key], bold=True, center=True, number='"¥"#,##0.00' if key == "amount" else None)
        _write(self.sheet.cell(self.row, 1), "含税工厂价总计" if self.snapshot["taxed"] else "不含税工厂价总计", bold=True, center=True)
        self.sheet.row_dimensions[self.row].height = 24
        self.row += 1

    def product(self, product, position):
        specs = product["specs"] + ([{"label": "备注", "value": product["note"]}] if product["note"] else [])
        specs = [{"label": spec["label"] if index == 0 else f"{spec['label']}（续）", "value": piece} for spec in specs
                 for index, piece in enumerate(_pieces(spec["value"], self.widths[position["value"] - 1] * 0.92))]
        count, top = max(len(specs), len(product["lines"]), 1), self.row
        heights = [20.0] * count
        for column, value in ((1, product["name"]), (2, "")):
            self.merge(top, column, top + count - 1, column)
            _write(self.sheet.cell(top, column), value, center=True)
        for spec, (start, end) in zip(specs, _anchors(len(specs), count)):
            for key, style in (("label", {"bold": True, "center": True}), ("value", {})):
                self.merge(top + start, position[key], top + end, position[key])
                _write(self.sheet.cell(top + start, position[key]), mark(spec[key], True, False) if spec[key] in RED_LABELS else spec[key], **style)
            heights[start] = max(heights[start], _height(spec["value"], self.widths[position["value"] - 1] * 0.92))
        for line, (start, end) in zip(product["lines"], _anchors(len(product["lines"]), count)):
            values = {"color": line["color"], "quantity": line["quantity"], "cartons": float(line["cartons"]) if line["cartons"] else None,
                      "unit_price": None if line["is_sample"] else float(line["unit_price"] or 0),
                      "amount": None if line["is_sample"] else float(line["amount"]),
                      **{f"batch{index}": value for index, value in enumerate(line["batches"])}}
            for column in range(position["color"], self.last + 1):
                self.merge(top + start, column, top + end, column)
            for key, value in values.items():
                if key in position:
                    number = {"unit_price": '"¥"#,##0.00##', "amount": '"¥"#,##0.00'}.get(key)
                    _write(self.sheet.cell(top + start, position[key]), value, center=True, number=number)
            needed = _lines(line["color"], self.widths[position["color"] - 1] * 0.92) * 14 + 6
            if "color_image" in position and line["color_image"]:
                needed = max(needed, 48)
                self.picture(line["color_image"], top + start, position["color_image"], self.widths[position["color_image"] - 1] * 7, 56)
            # 颜色占了几行就把缺的高度摊到几行上，不全压在第一行
            shortage = needed - sum(heights[start:end + 1])
            if shortage > 0:
                heights[start:end + 1] = [height + shortage / (end - start + 1) for height in heights[start:end + 1]]
        shown = product["images"][:4]
        if shown and sum(heights) < 90 * len(shown):
            heights = [height * 90 * len(shown) / sum(heights) for height in heights]
        for index, height in enumerate(heights):
            self.sheet.row_dimensions[top + index].height = min(height, 409)
        for index, pk in enumerate(shown):
            offset, passed = 0, 0.0
            while offset < count - 1 and passed + heights[offset] <= sum(heights) * index / len(shown) + 0.01:
                passed, offset = passed + heights[offset], offset + 1
            self.picture(pk, top, 2, self.widths[1] * 7, 110, offset)
        self.row = top + count

    def batches(self):
        self.full("分批明细", bold=True)
        for index, day in enumerate(self.snapshot["batches"]):
            parts = [f"{product['name']} {line['color']} {line['batches'][index]}" for product in self.snapshot["products"]
                     for line in product["lines"] if line["batches"][index]]
            note = self.snapshot["batch_notes"][index]
            self.full(f"第{index + 1}批（{day}）：{'；'.join(parts)}{f'。{note}' if note else ''}")

    def save(self):
        self.head()
        clauses = self.snapshot["clauses"]
        for row in clauses:
            if row["key"] == "goods":
                self.full(f"{row['title']}：{row['body']}", bold=True)
        self.goods()
        if len(self.snapshot["batches"]) > sum(key.startswith("batch") for key, _, _ in self.columns):
            self.batches()
        elif any(self.snapshot["batch_notes"]):
            self.full("；".join(f"第{index}批：{note}" for index, note in enumerate(self.snapshot["batch_notes"], 1) if note))
        for row in clauses:
            if row["key"] != "goods":
                self.full(f"{row['title']}：{row['body']}")
        if self.snapshot["footer"]:
            self.full(self.snapshot["footer"])
        half = self.last // 2
        self.merge(self.row, 1, self.row, half)
        self.merge(self.row, half + 1, self.row, self.last)
        for column, text in ((1, "购货单位/甲方："), (half + 1, "供货单位/乙方：")):
            _write(self.sheet.cell(self.row, column), text, bold=True)
            self.sheet.cell(self.row, column).alignment = Alignment(horizontal="left", vertical="top")
        self.sheet.row_dimensions[self.row].height = 80
        for index, pk in enumerate(self.snapshot["appendix"], 1):
            page = self.book.create_sheet(f"附图{index}")
            if found := shrink(self.images.get(pk)):
                image = Image(found[0])
                image.width, image.height = fit(found[1], found[2], 1000, 650)
                page.add_image(image, "A1")
        page = self.sheet.page_setup
        page.orientation, page.paperSize, page.fitToWidth, page.fitToHeight = "landscape", 9, 1, 0
        self.sheet.sheet_properties.pageSetUpPr.fitToPage = True
        self.sheet.page_margins = PageMargins(0.3, 0.3, 0.4, 0.4)
        self.sheet.print_options.horizontalCentered = True
        output = BytesIO()
        self.book.save(output)
        return output.getvalue()


def build_contract_xlsx(snapshot, images):
    return _Sheet(snapshot, images).save()
