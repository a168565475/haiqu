"""样品生产任务单：给工厂打样用，照业务部现在的版式，一张样品一页，PDF 和 Excel 一样。"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.drawing.image import Image as SheetImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.page import PageMargins
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table

from .contract_images import fit, shrink
from .contract_pdf import BODY, CENTER, HEAD, MARGIN, STRONG, TITLE, _fonts, _grid, _p, _picture
from .contract_xlsx import BORDER, _lines, _write
from .files import file_path
from .models import StaffAlias
from .order_text import chinese_date

HEADERS = ("产品型号", "名称", "数量", "喷塑颜色", "包装", "备注")
SHARES = (1.2, 1.5, 0.7, 1.4, 1.4, 1.4)
WIDTH = A4[0] - 2 * MARGIN


def _content(sample):
    person = sample.salesperson or sample.created_by
    alias = person and StaffAlias.objects.filter(employee=person).values_list("alias", flat=True).first()
    return {
        "dates": (f"下单日期：{chinese_date(sample.ordered_on) if sample.ordered_on else ''}", f"完货日期：{chinese_date(sample.due_on) if sample.due_on else ''}"),
        "row": (sample.model_no, sample.name, str(sample.quantity or ""), sample.coating, sample.packing, sample.print_note),
        "specification": sample.specification,
        "ending": (f"订单号：{sample.sample_no}", f"制单：{alias or (person.display_name if person else '')}"),
        "images": [path for file in sample.images.all() if (path := file_path(file))][:4],
    }


def sample_filename(sample, extension):
    return f"样品单-{sample.sample_no}-{sample.name}".replace("/", "").replace("\\", "") + f".{extension}"


def build_sample_pdf(sample):
    _fonts()
    data = _content(sample)
    widths = [WIDTH * share / sum(SHARES) for share in SHARES]
    pictures = [picture for path in data["images"] if (picture := _picture(path, widths[0] + widths[1] - 8, 150))]
    cells = [
        [_p("样品生产任务单", TITLE), *[""] * 5],
        [_p(data["dates"][0], STRONG), "", "", _p(data["dates"][1], STRONG), "", ""],
        [_p(name, HEAD) for name in HEADERS],
        [_p(value, CENTER) for value in data["row"]],
        [pictures or "", "", _p(data["specification"]), "", "", ""],
        [_p(data["ending"][0], STRONG), "", "", "", _p(data["ending"][1], STRONG), ""],
    ]
    spans = [((0, 0), (5, 0)), ((0, 1), (2, 1)), ((3, 1), (5, 1)), ((0, 4), (1, 4)), ((2, 4), (5, 4)), ((0, 5), (3, 5)), ((4, 5), (5, 5))]
    # 规格写得很长时允许断到下一页，不然整张出不来
    long = _p(data["specification"], BODY).wrap(sum(widths[2:]) - 8, A4[1])[1] > A4[1] * 0.6
    table = Table(cells, colWidths=widths, rowHeights=[40, 24, 24, None, None if long or pictures else 160, 24], splitInRow=int(long),
                  style=_grid([("SPAN", *span) for span in spans] + [("VALIGN", (2, 4), (2, 4), "TOP"), ("ALIGN", (0, 4), (0, 4), "CENTER")]))
    output = BytesIO()
    SimpleDocTemplate(output, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
                      title=f"样品生产任务单 {sample.sample_no}").build([table])
    return output.getvalue()


def build_sample_xlsx(sample):
    data = _content(sample)
    book = Workbook()
    sheet = book.active
    sheet.title = "样品生产任务单"
    widths = [15, 19, 10, 18, 18, 18]
    for letter, width in zip("ABCDEF", widths):
        sheet.column_dimensions[letter].width = width
    merges = {"A1": "F1", "A2": "C2", "D2": "F2", "A5": "B5", "C5": "F5", "A6": "D6", "E6": "F6"}
    for row in sheet["A1:F6"]:
        for cell in row:
            cell.border = BORDER
    for start, end in merges.items():
        sheet.merge_cells(f"{start}:{end}")
    _write(sheet["A1"], "样品生产任务单", bold=True, center=True, size=18)
    for cell, value in (("A2", data["dates"][0]), ("D2", data["dates"][1]), ("A6", data["ending"][0]), ("E6", data["ending"][1])):
        _write(sheet[cell], value, bold=True)
    for letter, title, value in zip("ABCDEF", HEADERS, data["row"]):
        _write(sheet[f"{letter}3"], title, bold=True, center=True)
        _write(sheet[f"{letter}4"], value, center=True)
    _write(sheet["C5"], data["specification"])
    height = max(150, _lines(data["specification"], 58) * 14 + 8, len(data["images"]) * 115)
    needed = max(_lines(value, width - 2) for value, width in zip(data["row"], widths))
    for row, value in ((1, 36), (2, 24), (3, 24), (4, max(30, needed * 14 + 8)), (5, min(height, 409)), (6, 24)):
        sheet.row_dimensions[row].height = value
    # 图片一张接一张往下排，每张的位置按像素算
    top = 0
    for path in data["images"]:
        if not (found := shrink(path)):
            continue
        image = SheetImage(found[0])
        image.width, image.height = fit(found[1], found[2], 225, 140)
        image.anchor = OneCellAnchor(_from=AnchorMarker(col=0, colOff=pixels_to_EMU(6), row=4, rowOff=pixels_to_EMU(6 + top)),
                                     ext=XDRPositiveSize2D(pixels_to_EMU(image.width), pixels_to_EMU(image.height)))
        sheet.add_image(image)
        top += int(image.height) + 8
    page = sheet.page_setup
    page.orientation, page.paperSize, page.fitToWidth, page.fitToHeight = "portrait", 9, 1, 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_margins = PageMargins(0.4, 0.4, 0.5, 0.5)
    output = BytesIO()
    book.save(output)
    return output.getvalue()
