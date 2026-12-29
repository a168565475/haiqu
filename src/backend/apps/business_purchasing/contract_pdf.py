"""合同 PDF：横向 A4，照业务部现在用的 Excel 版式。只读合同快照。"""
from html import escape
from io import BytesIO
from pathlib import Path

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, Image, KeepTogether, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle

from .contract_images import fit, shrink, stamp
from .emphasis import RED_LABELS, runs

FONT, BOLD = "BizSans", "BizSans-Bold"
FONT_FOLDER = Path(settings.BASE_DIR) / "apps" / "procurement" / "fonts"
PAGE = landscape(A4)
MARGIN = 24
WIDTH = PAGE[0] - 2 * MARGIN
HEIGHT = PAGE[1] - 2 * MARGIN
GRAY = colors.HexColor("#d9d9d9")
MAX_BATCH_COLUMNS = 6


def _fonts():
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(FONT_FOLDER / "NotoSansSC-Regular.ttf")))
        pdfmetrics.registerFont(TTFont(BOLD, str(FONT_FOLDER / "NotoSansSC-Bold.ttf")))
        pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def _style(name, size=8.5, align=TA_LEFT, font=FONT):
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=size * 1.4, alignment=align, wordWrap="CJK", autoLeading="max")


BODY, CENTER = _style("body"), _style("center", align=TA_CENTER)
HEAD = _style("head", align=TA_CENTER, font=BOLD)
STRONG = _style("strong", font=BOLD)
TITLE = _style("title", 17, TA_CENTER, BOLD)


def _text(value):
    return escape(str(value or "")).replace("\n", "<br/>")


def _rich(value, size=BODY.fontSize):
    """标红、加大的字。"""
    parts = []
    for text, red, big in runs(value):
        font = (' color="#ff0000"' if red else "") + (f' size="{size * 1.35:.1f}"' if big else "")
        parts.append(f"<font{font}>{_text(text)}</font>" if font else _text(text))
    return "".join(parts)


def _label(value):
    return Paragraph(f'<font color="#ff0000">{_text(value)}</font>' if value in RED_LABELS else _text(value), HEAD)


def _p(value, style=BODY):
    return Paragraph(_text(value), style)


def money(value):
    return f"¥{float(value):,.2f}" if value not in (None, "") else ""


def unit_price(value):
    """单价最多四位小数，至少两位。"""
    whole, _, tail = str(value or "0").partition(".")
    return f"¥{int(whole):,}.{tail.ljust(2, '0')}"


def _picture(path, max_width, max_height):
    found = shrink(path)
    if not found:
        return None
    stream, width, height = found
    width, height = fit(width, height, max_width, max_height)
    return Image(stream, width=width, height=height)


def _grid(extra=()):
    return TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                       ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                       ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), *extra])


def _head(snapshot):
    cells, widths, shades = [_p("合同编号", HEAD), _p(snapshot["order_no"], CENTER)], [1.1, 1.8], [0]
    for person in snapshot["people"]:
        shades.append(len(cells))
        cells += [_p(person["label"], HEAD), _p(person["name"], CENTER)]
        widths += [1.3 if len(person["label"]) > 5 else 1.1, 1]
    shades.append(len(cells))
    cells += [_p("日期", HEAD), _p(snapshot["signed_on"], CENTER)]
    widths += [0.7, 1.8]
    unit = WIDTH / sum(widths)
    title = Table([[_p(snapshot["title"], TITLE)]], colWidths=[WIDTH], rowHeights=[34], style=_grid())
    people = Table([cells], colWidths=[width * unit for width in widths],
                   style=_grid([("BACKGROUND", (index, 0), (index, 0), GRAY) for index in shades]))
    parties = Table([[_p("购货单位：", STRONG), _p(snapshot["buyer"]), _p("以下简称甲方", HEAD)],
                     [_p("供货单位：", STRONG), _p(snapshot["supplier"]), _p("以下简称乙方", HEAD)]],
                    colWidths=[62, WIDTH - 182, 120], style=_grid())
    return [title, people, parties]


def _columns(snapshot):
    """（标题, 宽度比例）；有色卡图、有批次才加对应的列。"""
    lines = [line for product in snapshot["products"] for line in product["lines"]]
    columns = [("name", "品名", 1.1), ("image", "产品图片", 1.7), ("label", "详细描述", 0.9), ("value", "", 3.2), ("color", "颜色", 1.4)]
    if any(line["color_image"] for line in lines):
        columns.append(("color_image", "颜色示意图", 0.9))
    columns += [("quantity", "数量", 0.8), ("cartons", "件数", 0.7)]
    if 0 < len(snapshot["batches"]) <= MAX_BATCH_COLUMNS:
        columns += [(f"batch{index}", f"第{index + 1}批\n{day}", 0.9) for index, day in enumerate(snapshot["batches"])]
    price = "含税工厂价" if snapshot["taxed"] else "不含税工厂价"
    return columns + [("unit_price", price, 0.95), ("amount", "总金额", 1.15)]


def _anchors(count, rows):
    """count 样东西分到 rows 行里，每样从哪行开始、到哪行结束；最后一样占到底。"""
    return [(index, index if index < count - 1 else rows - 1) for index in range(count)]


def _goods(snapshot, images):
    columns = _columns(snapshot)
    index_of = {key: position for position, (key, _, _) in enumerate(columns)}
    unit = WIDTH / sum(width for _, _, width in columns)
    widths = [width * unit for _, _, width in columns]
    cells = [[_p(title, HEAD) for _, title, _ in columns]]
    styles = [("BACKGROUND", (0, 0), (-1, 0), GRAY), ("SPAN", (index_of["label"], 0), (index_of["value"], 0))]

    tall = False
    for product in snapshot["products"]:
        specs = product["specs"] + ([{"label": "备注", "value": product["note"]}] if product["note"] else [])
        count = max(len(specs), len(product["lines"]), 1)
        rows = [["" for _ in columns] for _ in range(count)]
        first = len(cells)
        pictures = [picture for pk in product["images"][:4]
                    if (picture := _picture(images.get(pk), widths[1] - 8, 96 if len(product["images"]) == 1 else 62))]
        rows[0][0] = _p(product["name"], CENTER)
        rows[0][1] = pictures or ""
        for spec, (start, _) in zip(specs, _anchors(len(specs), count)):
            rows[start][index_of["label"]], rows[start][index_of["value"]] = _label(spec["label"]), Paragraph(_rich(spec["value"]), BODY)
        for line, (start, _) in zip(product["lines"], _anchors(len(product["lines"]), count)):
            values = {"color": line["color"], "quantity": line["quantity"], "cartons": line["cartons"],
                      "unit_price": "" if line["is_sample"] else unit_price(line["unit_price"]),
                      "amount": "" if line["is_sample"] else money(line["amount"]),
                      **{f"batch{position}": value for position, value in enumerate(line["batches"])}}
            for key, value in values.items():
                if key in index_of:
                    rows[start][index_of[key]] = _p(value, CENTER)
            if "color_image" in index_of and line["color_image"]:
                rows[start][index_of["color_image"]] = _picture(images.get(line["color_image"]), widths[index_of["color_image"]] - 8, 40) or ""

        # 合并单元格不能跨页，放不下就整个产品挪到下一页。高得一页也放不下的才不合并，只去掉中间的横线，让它能断开。
        heights = [max((cell.wrap(widths[position] - 8, HEIGHT)[1] + 6 for position, cell in enumerate(row) if isinstance(cell, Paragraph)),
                       default=0) for row in rows]
        too_tall = sum(heights) > HEIGHT * 0.85
        # 只有单独一行就快占满一页时，才允许从一行中间断开
        tall = tall or max(heights) > HEIGHT * 0.6
        blocks = [(0, 0, count - 1), (1, 0, count - 1)]
        blocks += [(column, start, end) for start, end in _anchors(len(specs), count) for column in (index_of["label"], index_of["value"])]
        blocks += [(column, start, end) for start, end in _anchors(len(product["lines"]), count) for column in range(index_of["color"], len(columns))]
        for column, start, end in blocks:
            if end <= start:
                continue
            if not too_tall:
                styles.append(("SPAN", (column, first + start), (column, first + end)))
            else:
                styles.append(("LINEBELOW", (column, first + start), (column, first + end - 1), 0.9, colors.white))
        styles.append(("BACKGROUND", (index_of["label"], first), (index_of["label"], first + count - 1), colors.HexColor("#efefef")))
        cells += rows

    totals = snapshot["totals"]
    total = ["" for _ in columns]
    total[0] = _p("含税工厂价总计" if snapshot["taxed"] else "不含税工厂价总计", HEAD)
    total[index_of["quantity"]] = _p(totals["quantity"], HEAD)
    total[index_of["cartons"]] = _p(totals["cartons"] if totals["cartons"] != "0" else "", HEAD)
    total[index_of["amount"]] = _p(money(totals["amount"]), HEAD)
    for position in range(len(snapshot["batches"])):
        if f"batch{position}" in index_of:
            total[index_of[f"batch{position}"]] = _p(_batch_total(snapshot, position), HEAD)
    cells.append(total)
    styles += [("BACKGROUND", (0, -1), (-1, -1), GRAY), ("SPAN", (0, -1), (index_of["quantity"] - 1, -1)),
               ("ALIGN", (1, 1), (1, -1), "CENTER")]
    if "color_image" in index_of:
        styles.append(("ALIGN", (index_of["color_image"], 1), (index_of["color_image"], -1), "CENTER"))
    return Table(cells, colWidths=widths, repeatRows=1, splitInRow=int(tall), style=_grid(styles))


def _batch_total(snapshot, position):
    return sum(line["batches"][position] or 0 for product in snapshot["products"] for line in product["lines"] if not line["is_sample"])


def _batch_table(snapshot):
    """超过六批，另起一张表：一批一行，一个颜色一列会太宽，所以颜色也竖着排。"""
    rows = [[_p(title, HEAD) for title in ("批次", "交期", "品名", "颜色", "数量", "备注")]]
    for position, day in enumerate(snapshot["batches"]):
        for product in snapshot["products"]:
            for line in product["lines"]:
                if line["batches"][position]:
                    rows.append([_p(f"第{position + 1}批", CENTER), _p(day, CENTER), _p(product["name"], CENTER), _p(line["color"], CENTER),
                                 _p(line["batches"][position], CENTER), _p(snapshot["batch_notes"][position])])
    return Table(rows, colWidths=[WIDTH * share for share in (0.1, 0.12, 0.2, 0.25, 0.13, 0.2)], repeatRows=1, splitInRow=1,
                 style=_grid([("BACKGROUND", (0, 0), (-1, 0), GRAY)]))


def _row(flowable):
    """整行一格。短的不断开，免得只露一条边就换页；很长的才允许跨页。"""
    long = flowable.wrap(WIDTH - 8, HEIGHT)[1] > HEIGHT * 0.4
    return Table([[flowable]], colWidths=[WIDTH], splitInRow=int(long), style=_grid())


class _Seal(Flowable):
    """公章按实物大小（直径 40 毫米）盖在“购货单位/甲方”上。"""

    SIZE = 40 * mm

    def __init__(self, stream):
        super().__init__()
        self.image = ImageReader(stream)

    def wrap(self, width, height):
        return self.SIZE + 60, self.SIZE - 8

    def draw(self):
        self.canv.drawImage(self.image, 60, 0, self.SIZE, self.SIZE, mask="auto", preserveAspectRatio=True)


def _watermark(canvas, _document):
    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#e4e4e4"))
    canvas.setFont(BOLD, 72)
    canvas.translate(PAGE[0] / 2, PAGE[1] / 2)
    canvas.rotate(30)
    canvas.drawCentredString(0, 0, "预览")
    canvas.restoreState()


def build_contract_pdf(snapshot, images, *, preview=False):
    _fonts()
    output = BytesIO()
    document = BaseDocTemplate(output, pagesize=PAGE, title=f"{snapshot['title']} {snapshot['order_no']}", author=snapshot["buyer"])
    frame = Frame(MARGIN, MARGIN, WIDTH, HEIGHT, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    document.addPageTemplates(PageTemplate(id="contract", frames=[frame], onPage=_watermark if preview else lambda *_: None))

    clauses = {row["key"]: row for row in snapshot["clauses"]}
    story = _head(snapshot)
    if "goods" in clauses:
        story.append(_row(Paragraph(f"<b>{_text(clauses['goods']['title'])}：</b>{_rich(clauses['goods']['body'])}", BODY)))
    story.append(_goods(snapshot, images))
    if len(snapshot["batches"]) > MAX_BATCH_COLUMNS:
        story += [Spacer(1, 6), _batch_table(snapshot), Spacer(1, 6)]
    elif any(snapshot["batch_notes"]):
        story.append(_row(_p("；".join(f"第{index}批：{note}" for index, note in enumerate(snapshot["batch_notes"], 1) if note))))
    terms = [_row(Paragraph(f"<b>{_text(row['title'])}：</b>{_rich(row['body'])}", BODY)) for row in snapshot["clauses"] if row["key"] != "goods"]
    # 签章处至少带着最后一条条款，不单独占一页
    ending = [terms.pop()] if terms and not terms[-1].splitInRow else []
    story += terms
    seal = snapshot.get("seal") and images.get(snapshot["seal"])
    seal = seal and stamp(seal)
    buyer_cell = [_p("购货单位/甲方：", STRONG), _Seal(seal)] if seal else _p("购货单位/甲方：", STRONG)
    sign = Table([[buyer_cell, _p("供货单位/乙方：", STRONG)]], colWidths=[WIDTH / 2] * 2, rowHeights=[126 if seal else 70],
                 style=_grid([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(KeepTogether([*ending, *([_row(_p(snapshot["footer"]))] if snapshot["footer"] else []), sign]))
    for pk in snapshot["appendix"]:
        if picture := _picture(images.get(pk), WIDTH, HEIGHT - 30):
            story += [PageBreak(), picture]
    document.build(story)
    return output.getvalue()
