"""付款申请单、往来对账单的 Excel 文件。金额直接写已保存的结果，不在表里重新计算。"""
import io
from decimal import Decimal
from urllib.parse import quote

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MONEY = "#,##0.00"
ZERO = Decimal("0.00")
TITLE = Font(name="宋体", size=16, bold=True)
BODY = Font(name="宋体", size=10)
BOLD = Font(name="宋体", size=10, bold=True)
THIN = Side(style="thin", color="808080")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", fgColor="EEF3F9")
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right", vertical="center")

DIGITS = "零壹贰叁肆伍陆柒捌玖"


def _upper_integer(number):
    for size, unit in ((10 ** 8, "亿"), (10 ** 4, "万")):
        if number >= size:
            high, low = divmod(number, size)
            gap = "零" if low and low < size // 10 else ""
            return _upper_integer(high) + unit + gap + (_upper_integer(low) if low else "")
    text, pending = "", False
    for size, unit in ((1000, "仟"), (100, "佰"), (10, "拾"), (1, "")):
        digit = number // size % 10
        if digit:
            text += ("零" if pending and text else "") + DIGITS[digit] + unit
        pending = not digit
    return text


def rmb_upper(amount):
    """人民币大写金额，例如 100.05 → 壹佰元零伍分。"""
    cents = int(amount * 100)
    yuan, jiao, fen = cents // 100, cents // 10 % 10, cents % 10
    text = _upper_integer(yuan) + "元" if yuan else ""
    if not jiao and not fen:
        return (text or "零元") + "整"
    if jiao:
        text += DIGITS[jiao] + "角"
    elif yuan:
        text += "零"
    return text + (DIGITS[fen] + "分" if fen else "整")


class SheetWriter:
    def __init__(self, title, widths, *, landscape=False):
        self.book = Workbook()
        self.sheet = self.book.active
        self.sheet.title = title[:31]
        self.columns = len(widths)
        self.row = 0
        for index, width in enumerate(widths, start=1):
            self.sheet.column_dimensions[get_column_letter(index)].width = width
        page = self.sheet.page_setup
        page.paperSize, page.orientation = 9, "landscape" if landscape else "portrait"
        page.fitToWidth, page.fitToHeight = 1, 0
        self.sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        self.sheet.print_options.horizontalCentered = True
        self.sheet.page_margins.left = self.sheet.page_margins.right = 0.4
        self.sheet.page_margins.top = self.sheet.page_margins.bottom = 0.5
        self.sheet.sheet_view.showGridLines = False

    def put(self, column, value, *, font=BODY, align=LEFT, border=BOX, fill=None, number_format=None):
        cell = self.sheet.cell(self.row, column, value)
        if isinstance(value, str):
            cell.data_type = "s"  # 以 = 开头的文字也按文字保存，不当公式。
        cell.font, cell.alignment, cell.border = font, align, border
        if fill:
            cell.fill = fill
        if number_format:
            cell.number_format = number_format

    def span(self, first, last):
        if last > first:
            self.sheet.merge_cells(start_row=self.row, end_row=self.row, start_column=first, end_column=last)

    def next_row(self, height=20):
        self.row += 1
        self.sheet.row_dimensions[self.row].height = height

    def title(self, text):
        self.next_row(32)
        self.put(1, text, font=TITLE, align=CENTER, border=Border())
        self.span(1, self.columns)

    def fields(self, spans, *pairs, height=20):
        """一行“标签 + 内容”，spans 是每一对占用的 (标签列, 内容首列, 内容末列)。"""
        self.next_row(height)
        for (label_column, first, last), (label, value) in zip(spans, pairs):
            self.put(label_column, label, font=BOLD, fill=HEADER_FILL)
            for column in range(first, last + 1):
                self.put(column, None)
            money = isinstance(value, Decimal)
            self.put(first, value, align=RIGHT if money else LEFT, number_format=MONEY if money else None)
            self.span(first, last)

    def table(self, headers, rows, totals, *, empty="", height=20):
        """headers 是 (列名, 对齐, 数字格式)；totals 按列名给合计。"""
        self.next_row(24)
        self.sheet.print_title_rows = f"{self.row}:{self.row}"
        for column, (name, _, _) in enumerate(headers, start=1):
            self.put(column, name, font=BOLD, align=CENTER, fill=HEADER_FILL)
        header_row = self.row
        for values in rows:
            self.next_row(height)
            for column, (value, (_, align, number_format)) in enumerate(zip(values, headers), start=1):
                self.put(column, value, align=align, number_format=number_format)
        self.next_row(22)
        for column, (name, align, number_format) in enumerate(headers, start=1):
            self.put(column, "合计" if column == 1 else totals.get(name), font=BOLD, align=align, fill=HEADER_FILL,
                     number_format=number_format)
        return header_row

    def signatures(self, *labels):
        self.next_row(12)
        self.next_row(30)
        width = self.columns // len(labels)
        for index, label in enumerate(labels):
            first = index * width + 1
            self.put(first, f"{label}：", border=Border())
            self.span(first, first + width - 1)

    def response(self, filename):
        buffer = io.BytesIO()
        self.book.save(buffer)
        response = HttpResponse(buffer.getvalue(), content_type=XLSX)
        response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename, safe='')}"
        response["Cache-Control"] = "private, no-store"
        return response


def payment_application_response(application):
    factory = application.party_type == "FACTORY"
    writer = SheetWriter("付款申请单", (13, 12, 24, 14, 16, 16, 16))
    halves = ((1, 2, 3), (4, 5, 7))
    whole = ((1, 2, 7),)
    writer.title("付款申请单（已撤回）" if application.withdrawn_at else "付款申请单")
    writer.fields(halves, ("申请单号", application.number), ("申请日期", application.applied_on.isoformat()))
    writer.fields(halves, ("加工厂" if factory else "供应商", application.supplier_name_snapshot), ("收款抬头", application.payee))
    writer.fields(halves, ("申请部门", application.department_name_snapshot or "—"), ("经办人", application.recorded_by_name_snapshot))
    writer.fields(halves, ("申请金额", application.amount), ("大写金额", rmb_upper(application.amount)))
    writer.fields(halves, ("已付金额", Decimal(application.paid_amount)), ("申请剩余金额", Decimal(application.remaining_amount)))
    writer.fields(whole, ("付款说明", application.note or "—"), height=32)
    if application.withdrawn_at:
        writer.fields(whole, ("撤回原因", application.withdrawal_reason), height=32)
    writer.next_row(8)
    lines = list(application.lines.all())
    writer.table(
        (("序号", CENTER, None), ("货款月份", CENTER, None), ("外发应付单号" if factory else "采购应付单号", LEFT, None),
         ("业务日期" if factory else "入库日期", CENTER, None), ("已确认应付金额", RIGHT, MONEY),
         ("申请时已抵金额", RIGHT, MONEY), ("本次申请金额", RIGHT, MONEY)),
        ((index, line.inbound_date.strftime("%Y-%m"), line.payable_number, line.inbound_date.isoformat(),
          line.confirmed_amount, line.offset_amount, line.amount) for index, line in enumerate(lines, start=1)),
        {name: sum((getattr(line, field) for line in lines), ZERO) for name, field in (
            ("已确认应付金额", "confirmed_amount"), ("申请时已抵金额", "offset_amount"), ("本次申请金额", "amount"))},
    )
    writer.signatures("经办人签字", "审核签字", "批准签字")
    return writer.response(f"付款申请单-{application.number}.xlsx")


LEDGER_SUMMARY = (
    ("期初未付", "opening_amount"), ("本月应付", "current_amount"), ("本月实付", "paid_amount"), ("本月抵账", "offset_amount"),
    ("期末未付", "closing_amount"), ("未抵预付款", "unused_prepayment"), ("本月开票", "invoiced_amount"),
    ("截止目前欠票", "pending_invoice_amount"),
)
# (列名, 数据字段, 列宽, 对齐, 数字格式)。列名与页面一致；金额放在最后便于核对，总宽按横向 A4 能看清来定。
LEDGER_START = (
    ("业务日期", "business_date", 11, CENTER, None), ("类型", "type_display", 12, CENTER, None),
    ("状态", "status_display", 10, CENTER, None), ("业务单号", "number", 16, LEFT, None),
    ("原单号／对应单号", "source_number", 17, LEFT, None),
)
SUPPLIER_SOURCES = (
    ("采购单号", "purchase_order_number", 15, LEFT, None), ("入库单号", "inbound_number", 15, LEFT, None),
    ("生产单号", "production_task_number", 14, LEFT, None), ("材料名称", "material", 16, LEFT, None),
)
FACTORY_SOURCES = (
    ("外发单号", "order_number", 15, LEFT, None), ("生产任务单号", "production_task_number", 14, LEFT, None),
    ("项目／部件", "material", 16, LEFT, None),
)
LEDGER_END = (
    ("规格", "specification", 18, LEFT, None), ("结算数量", "quantity", 10, RIGHT, "#,##0.####"),
    ("计价单位", "unit", 9, CENTER, None), ("核定单价", "unit_price", 10, RIGHT, "#,##0.00##"),
    ("本笔应付", "amount", 12, RIGHT, MONEY), ("本笔实付", "paid_amount", 12, RIGHT, MONEY),
    ("本笔抵账", "offset_amount", 12, RIGHT, MONEY),
)


def ledger_statement_response(*, party_name, party_number, factory, month, summary, entries):
    columns = LEDGER_START + (FACTORY_SOURCES if factory else SUPPLIER_SOURCES) + LEDGER_END
    writer = SheetWriter("往来对账单", [column[2] for column in columns], landscape=True)
    writer.title("往来对账单")
    writer.fields(((1, 2, 4), (5, 6, 7), (8, 9, 10)), ("往来单位", f"{party_name}（{party_number}）"),
                  ("对账月份", f"{month:%Y年%m月}"), ("导出日期", timezone.localdate().isoformat()))
    amounts = [(label, summary.get(field) or ZERO) for label, field in LEDGER_SUMMARY]
    spans = ((1, 2, 2), (3, 4, 4), (5, 6, 6), (7, 8, 8))
    writer.fields(spans, *amounts[:4])
    writer.fields(spans, *amounts[4:])
    writer.next_row(8)

    def value(entry, field):
        found = entry.get(field)
        return found.isoformat() if field == "business_date" else found

    header_row = writer.table(
        [(name, align, number_format) for name, _, _, align, number_format in columns],
        ([value(entry, column[1]) for column in columns] for entry in entries),
        {name: sum((entry.get(field) or ZERO for entry in entries), ZERO)
         for name, field in (("本笔应付", "amount"), ("本笔实付", "paid_amount"), ("本笔抵账", "offset_amount"))},
        height=26,
    )
    writer.sheet.freeze_panes = writer.sheet.cell(header_row + 1, 1)
    writer.signatures("我方核对（盖章）", "对方确认（盖章）", "确认日期")
    return writer.response(f"往来对账单-{party_name}-{month:%Y-%m}.xlsx")
