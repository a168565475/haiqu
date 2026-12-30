"""审批单打印成 PDF：版式照企业微信自带的打印页，每张单从新的一页开始，附件跟在自己那张单后面。"""
from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Image, LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .approval_client import SLIP_STATUSES, attachment_text, moment
from .approval_files import MISSING, OTHER, PDF, PICTURE

COMPANY = "浙江嗨趣休闲用品"
FONT_DIR = Path(__file__).resolve().parent.parent / "procurement" / "fonts"
pdfmetrics.registerFont(TTFont("ApprovalText", str(FONT_DIR / "NotoSansSC-Regular.ttf")))
pdfmetrics.registerFont(TTFont("ApprovalTitle", str(FONT_DIR / "NotoSansSC-Bold.ttf")))
TEXT = ParagraphStyle("ApprovalText", fontName="ApprovalText", fontSize=9, leading=12, wordWrap="CJK")
CENTER = ParagraphStyle("ApprovalCenter", parent=TEXT, alignment=TA_CENTER)
RIGHT = ParagraphStyle("ApprovalRight", parent=TEXT, alignment=TA_RIGHT)
TITLE = ParagraphStyle("ApprovalTitle", parent=CENTER, fontName="ApprovalTitle", fontSize=12, leading=18)
WIDTH = 172 * mm
QR_SIZE = 19 * mm
# 企业微信自己打的码还带一串 sp_id，接口不给；只带审批编号，手机企业微信也能扫开（用户 2026-12-30 试过）
DETAIL_URL = "https://app.work.weixin.qq.com/wework_admin/shenpi_mobile_detail?sp_no="
LABEL = 118 / 652
HALVES = (LABEL, 207 / 652, LABEL, 209 / 652)
LINE = colors.Color(.4, .4, .4)
# 长文字和附件各占一行；其余相邻两栏拼成一行
WIDE = {"Textarea", "File", "Total", "Table", "BankAccount", "RelatedApproval", "Location"}
SHORT = 18
# 附件图片：横的占一行，竖的两张并排，一页放两行；特别长的截图自己占一页
PICTURE_HEIGHT, LONG_HEIGHT = 124 * mm, 252 * mm
LONG_SHAPE = 2.6
MAX_PDF_PAGES = 20
TALL = 150 * mm


class SlipStart(Flowable):
    """记下从这一页起是哪张单，续页页脚要用。"""

    def __init__(self, number):
        super().__init__()
        self.number = number

    def wrap(self, *_):
        return 0, 0

    def draw(self):
        self.canv.approval_slip = (self.number, self.canv.getPageNumber())


class ApprovalDocument(SimpleDocTemplate):
    def afterPage(self):
        number, first = self.canv.approval_slip
        page = self.canv.getPageNumber() - first + 1
        if page > 1:
            self.canv.setFont("ApprovalText", 8)
            self.canv.drawCentredString(A4[0] / 2, 8 * mm, f"审批编号 {number} · 第 {page} 页")


def _cell(value, style=TEXT):
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


def _grid(rows, widths, borders=(("GRID", (0, 0), (-1, -1), .8, LINE),), *, repeat=0):
    def build(split):
        table = LongTable(rows, colWidths=[WIDTH * width for width in widths], repeatRows=repeat, splitInRow=split)
        table.setStyle(TableStyle([
            *borders, ("VALIGN", (0, 0), (-1, -1), "TOP" if split else "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return table

    measured = build(0)
    measured.wrap(WIDTH, A4[1])
    # 平时整行挪到下一页；一行字多到大半页放不下，才从中间断开
    return build(int(max(measured._rowHeights) > TALL))


def _gap():
    table = LongTable([[""]], colWidths=[WIDTH], rowHeights=[3.6 * mm])
    table.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .8, LINE)]))
    return table


def _heading(text):
    table = _grid([[_cell(text, CENTER)]], (1,))
    table.keepWithNext = True
    return table


def _fields(rows):
    """一行两栏或一栏。长文字不打头拼，跟在短栏后面时够短才拼。"""
    lines, index = [], 0
    while index < len(rows):
        row, following = rows[index], rows[index + 1] if index + 1 < len(rows) else None
        pair = (following and row["control"] not in WIDE and len(row["text"]) <= SHORT
                and (following["control"] not in WIDE or following["control"] == "Textarea")
                and len(following["text"]) <= SHORT and "\n" not in following["text"])
        cells = [_cell(row["title"], CENTER), _cell(row["text"] or "无")]
        if pair:
            lines.append(_grid([[*cells, _cell(following["title"], CENTER), _cell(following["text"] or "无")]], HALVES))
        else:
            lines.append(_grid([cells], (LABEL, 1 - LABEL)))
        index += 2 if pair else 1
    return lines


def _detail(block):
    columns = len(block["heads"])
    first = LABEL if columns <= 5 else 80 / 652
    title, many = _cell(block["title"], CENTER), len(block["rows"]) > 1
    # 几行共用一个标题时写在表头，翻页跟着表头重复；不合并格子，合并了翻页拆不开
    rows = [[title if many else "", *(_cell(head, CENTER) for head in block["heads"])]]
    rows += [["" if many else title, *(_cell(cell or "无") for cell in row)] for row in block["rows"]]
    borders = [("BOX", (0, 0), (-1, -1), .8, LINE), ("LINEBELOW", (0, 0), (-1, 0), .8, LINE),
               ("LINEAFTER", (0, 0), (0, -1), .8, LINE), ("INNERGRID", (1, 0), (-1, -1), .8, LINE)]
    return _grid(rows, (first, *([(1 - first) / columns] * columns)), borders, repeat=1)


def _form(blocks):
    story, waiting = [], []

    def flush():
        if waiting:
            story.extend([*_fields(waiting), _gap()])
            waiting.clear()

    for block in blocks:
        if block["kind"] == "field":
            waiting.append(block)
        else:
            flush()
            story.extend([_detail(block), _gap()])
    flush()
    return story


def _when(stamp):
    at = moment(stamp)
    return f"{at.month}/{at.day} {at:%H:%M}"


def _operation(row):
    note = " ".join(part for part in (row["speech"], f"[{attachment_text(row['attachments'])}]" if row["attachments"] else "") if part)
    done = " ".join(part for part in (row["status"], _when(row["at"]) if row["at"] else "") if part)
    return "\n".join(part for part in (note, done) if part) or "—"


def _process(slip):
    widths = (LABEL, 207 / 652, 327 / 652)
    columns = _grid([[_cell(text, CENTER) for text in ("审批节点", "处理人", "操作记录")]], widths)
    columns.keepWithNext = True
    story = [_heading(f"审批流程-{SLIP_STATUSES[slip['status']]}"), columns]
    for step in slip["steps"]:
        head = "\n".join(part for part in (step["kind"], step["status"]) if part)
        rows = [[_cell(head if not index else "", CENTER), _cell(row["name"], CENTER), _cell(_operation(row), CENTER)]
                for index, row in enumerate(step["people"])]
        if rows:
            story.append(_grid(rows, widths))
    if slip["copied"]:
        names, at = "、".join(row["name"] for row in slip["copied"]), max(row["at"] for row in slip["copied"])
        text = f"{names}共{len(slip['copied'])}人 已抄送{f' {_when(at)}' if at else ''}"
        story.append(_grid([[_cell("抄送\n已抄送", CENTER), _cell(text, CENTER)]], (LABEL, 1 - LABEL)))
    if slip["comments"]:
        lines = [f"{row['name']}({moment(row['at']):%Y/%m/%d %H:%M})： " + " ".join(part for part in (
            f"[{attachment_text(row['attachments'])}]" if row["attachments"] else "", row["text"]) if part)
            for row in slip["comments"]]
        story.append(_grid([[_cell("备注信息", CENTER), _cell("\n".join(lines))]], (LABEL, 1 - LABEL)))
    return story


def _plain(rows, widths):
    table = LongTable(rows, colWidths=[WIDTH * width for width in widths])
    table.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return table


def _qr(number):
    code = QrCodeWidget(DETAIL_URL + number, barWidth=QR_SIZE, barHeight=QR_SIZE, barBorder=0, barLevel="M")
    drawing = Drawing(QR_SIZE, QR_SIZE)
    drawing.add(code)
    return drawing


def _foot(number, printed_by, printed_at):
    printed = f"打印日期：{moment(printed_at.timestamp()):%Y/%m/%d %H:%M}\n打印人：{printed_by}"
    table = LongTable([[_qr(number), _cell("使用手机企业微信\n扫一扫"), _cell(printed)]],
                      colWidths=[QR_SIZE + 2 * mm, WIDTH - QR_SIZE - 50 * mm, 48 * mm])
    table.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    return table


def _picture(entry, width, height):
    wide, high = ImageReader(BytesIO(entry["content"])).getSize()
    scale = min(width / wide, height / high)
    return Image(BytesIO(entry["content"]), wide * scale, high * scale)


def _picture_rows(pictures):
    """按顺序排；竖的等下一张竖的来凑一行。"""
    rows, waiting = [], None
    for entry in pictures:
        wide, high = ImageReader(BytesIO(entry["content"])).getSize()
        if high > wide * LONG_SHAPE:
            rows.append(([entry], LONG_HEIGHT))
        elif wide >= high:
            rows.append(([entry], PICTURE_HEIGHT))
        elif waiting is None:
            waiting = [entry]
            rows.append((waiting, PICTURE_HEIGHT))
        else:
            waiting.append(entry)
            waiting = None
    return rows


def _pictures(pictures):
    story = []
    for entries, height in _picture_rows(pictures):
        width = WIDTH / len(entries)
        table = LongTable([[_picture(entry, width - 4 * mm, height) for entry in entries],
                           [_cell(entry["caption"], CENTER) for entry in entries]], colWidths=[width] * len(entries))
        table.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                   ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                                   ("NOSPLIT", (0, 0), (-1, -1))]))
        story.append(table)
    return story


def _slip(slip, printed_by, printed_at, files=()):
    basics = [[_cell("申请人", CENTER), _cell(slip["name"]), _cell("申请人部门", CENTER), _cell(slip["department"])],
              [_cell("提交时间", CENTER), _cell(f"{moment(slip['submitted_at']):%Y/%m/%d %H:%M}"),
               _cell("当前审批状态", CENTER), _cell(SLIP_STATUSES[slip["status"]])]]
    return [
        SlipStart(slip["number"]), _cell(slip["type"], TITLE), Spacer(1, 4 * mm),
        _plain([[_cell(COMPANY), _cell(f"审批编号：{slip['number']}", RIGHT)]], (.5, .5)),
        _grid(basics, HALVES), _gap(), _heading("申请内容"), *_form(slip["blocks"]), *_process(slip), Spacer(1, 2 * mm),
        _foot(slip["number"], printed_by, printed_at), *_not_printed(files),
    ]


def _not_printed(files):
    reasons = {OTHER: "这种格式打不了", MISSING: "企业微信里已经没有了"}
    lines = [f"{entry['caption']} {entry['name']}：{entry.get('reason') or reasons[entry['kind']]}"
             for entry in files if entry["kind"] in reasons]
    return [Spacer(1, 3 * mm), _cell("没有打出来的附件，请在企业微信里看：\n" + "\n".join(lines))] if lines else []


def _build(story):
    buffer = BytesIO()
    side = (A4[0] - WIDTH) / 2
    ApprovalDocument(buffer, pagesize=A4, leftMargin=side - 6, rightMargin=side - 6, topMargin=12 * mm,
                     bottomMargin=14 * mm, title="企业微信审批单").build(story)
    return buffer


def approval_pdf(slips, *, printed_by, printed_at):
    story = []
    for slip in slips:
        story += [*([PageBreak()] if story else []), *_slip(slip, printed_by, printed_at)]
    return _build(story).getvalue()


def _caption_page(width, height, text):
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=(width, height))
    canvas.setFont("ApprovalText", 7)
    canvas.drawString(5 * mm, 2.5 * mm, text)
    canvas.save()
    return buffer


def _open_pdf(entry):
    """打得开就返回各页，打不开或太长的记下原因，写在审批单下面。"""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        reader = PdfReader(BytesIO(entry["content"]))
        pages = [] if reader.is_encrypted and not reader.decrypt("") else list(reader.pages)
        reason = "" if pages else "文件加了密码或是空的"
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, NotImplementedError):
        pages, reason = [], "文件打不开"
    if len(pages) > MAX_PDF_PAGES:
        pages, reason = [], f"有 {len(pages)} 页，超过 {MAX_PDF_PAGES} 页没有打"
    if reason:
        entry.update(kind=OTHER, reason=reason)
    return pages


def approval_pdf_with_files(slips, files_of, *, printed_by, printed_at):
    """每张单后面跟着它的附件。files_of(slip) 按顺序给出附件。"""
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for slip in slips:
        files = files_of(slip)
        for index, entry in enumerate(files, start=1):
            entry["caption"] = f"{slip['number']} 附件 {index}/{len(files)}"
        papers = [(entry, _open_pdf(entry)) for entry in files if entry["kind"] == PDF]
        pictures = _pictures([entry for entry in files if entry["kind"] == PICTURE])
        story = _slip(slip, printed_by, printed_at, files)
        writer.append(PdfReader(_build([*story, *([PageBreak(), *pictures] if pictures else [])])))
        for entry, pages in papers:
            for source in pages:
                page = writer.add_page(source)
                if not page.rotation:
                    box = page.mediabox
                    note = PdfReader(_caption_page(float(box.width), float(box.height), entry["caption"])).pages[0]
                    page.merge_translated_page(note, float(box.left), float(box.bottom))
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
