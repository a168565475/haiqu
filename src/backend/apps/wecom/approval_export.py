"""审批单导出 Excel：一张明细，加上按部门、按人的汇总。"""
from collections import defaultdict
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Border
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from apps.finance.payable_workbooks import BOLD, CENTER, HEADER_FILL, LEFT, MONEY, RIGHT, SheetWriter

from .approval_client import BANK_HEADS, SHANGHAI, TYPES, moment

MOMENT = "yyyy-mm-dd hh:mm"
NOTE = "只算已通过的，按提交日期。每种单子分开合计：先采购再报销或付款的，是同一笔钱，不能加在一起。"
# 列名、宽度、对齐、数字格式
COLUMNS = (("审批编号", 15, CENTER, None), ("类型", 10, CENTER, None), ("申请人", 10, CENTER, None), ("部门", 18, LEFT, None),
           ("事由", 24, LEFT, None), ("明细", 40, LEFT, None), ("金额", 13, RIGHT, MONEY), ("收款人", 18, LEFT, None),
           ("提交时间", 17, CENTER, MOMENT), ("审批状态", 11, CENTER, None), ("通过时间", 17, CENTER, MOMENT),
           ("附件", 7, CENTER, None), ("打印时间", 17, CENTER, MOMENT), ("打印人", 10, CENTER, None))


class ApprovalBook(SheetWriter):
    def __init__(self):
        self.book = Workbook()
        self.book.remove(self.book.active)

    def open(self, name, widths):
        self.sheet, self.columns, self.row = self.book.create_sheet(name), len(widths), 0
        for index, width in enumerate(widths, start=1):
            self.sheet.column_dimensions[get_column_letter(index)].width = width
        page = self.sheet.page_setup
        page.paperSize, page.orientation, page.fitToWidth, page.fitToHeight = 9, "landscape", 1, 0
        self.sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)

    def heads(self, names):
        self.next_row(24)
        for column, name in enumerate(names, start=1):
            self.put(column, name, font=BOLD, align=CENTER, fill=HEADER_FILL)
        self.sheet.freeze_panes = f"A{self.row + 1}"
        self.sheet.print_title_rows = f"{self.row}:{self.row}"


def _clock(at):
    return at.astimezone(SHANGHAI).replace(tzinfo=None, second=0, microsecond=0) if at else None


def _lines(slip):
    """报销、采购的明细写成一格：一行一样，金额和附件另有地方看。"""
    rows = []
    for block in slip["blocks"]:
        if block["kind"] == "table" and block["heads"] != BANK_HEADS:
            for cells in block["rows"]:
                rows.append(" ".join(f"{head}{cell}" if head == "数量" else cell for head, cell in zip(block["heads"], cells, strict=True)
                                     if cell and not any(word in head for word in ("金额", "附件", "时间", "日期"))))
    return "\n".join(row for row in rows if row)


def _payee(slip):
    for block in slip["blocks"]:
        if block["kind"] == "table" and block["heads"] == BANK_HEADS:
            return "、".join(dict.fromkeys(row[1] for row in block["rows"] if row[1]))
        if block["kind"] == "field" and "收款人" in block["title"]:
            return block["text"]
    return ""


def _details(book, entries):
    book.open("明细", [width for _, width, _, _ in COLUMNS])
    book.heads([name for name, *_ in COLUMNS])
    for slip, row in entries:
        lines = _lines(slip)
        book.next_row(max(20, 14 * (lines.count("\n") + 1 + len(lines) // 26)))
        values = (row["id"], row["type"], row["applicant"], row["department"], row["reason"], lines, row["amount"], _payee(slip),
                  _clock(moment(row["submitted_at"])), row["status"], _clock(moment(row["passed_at"])) if row["passed_at"] else None,
                  row["attachments"] or None, _clock(row["printed_at"]), row["printed_by"])
        for column, (value, (_, _, align, number_format)) in enumerate(zip(values, COLUMNS, strict=True), start=1):
            book.put(column, value, align=align, number_format=number_format)
    book.sheet.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{book.row}"


def _totals(book, name, labels, widths, rows, key, period):
    """每种单子两列：几张、多少钱。没有的单子不占列。"""
    types = [kind for kind in TYPES if any(row["type"] == kind for row in rows)]
    groups = defaultdict(lambda: defaultdict(lambda: [0, Decimal(0)]))
    for row in rows:
        for spot in (groups[key(row)][row["type"]], groups[None][row["type"]]):
            spot[0] += 1
            spot[1] += row["amount"] or 0
    book.open(name, [*widths, *([9, 14] * len(types))])
    book.next_row(22)
    book.put(1, f"{period}。{NOTE}", border=Border())
    book.span(1, max(book.columns, 6))
    book.heads([*labels, *(f"{kind}{unit}" for kind in types for unit in ("张数", "金额"))])
    total = groups.pop(None, {})
    for group in [*sorted(groups), None]:
        cells = total if group is None else groups[group]
        style = {"font": BOLD, "fill": HEADER_FILL} if group is None else {}
        book.next_row()
        for column, text in enumerate(group or ("合计", *[""] * (len(labels) - 1)), start=1):
            book.put(column, text, **style)
        for index, kind in enumerate(types):
            count, amount = cells.get(kind) or (None, None)
            book.put(len(labels) + 1 + index * 2, count, align=CENTER, **style)
            book.put(len(labels) + 2 + index * 2, amount, align=RIGHT, number_format=MONEY, **style)


def approval_workbook(entries, start, end):
    """entries 是（存着的内容，列表里的一行）。"""
    book = ApprovalBook()
    _details(book, entries)
    rows = [row for _, row in entries if row["printable"]]
    period = f"{start} 至 {end}"
    _totals(book, "按部门", ("部门",), (24,), rows, lambda row: (row["department"],), period)
    _totals(book, "按人", ("部门", "申请人"), (24, 12), rows, lambda row: (row["department"], row["applicant"]), period)
    buffer = BytesIO()
    book.book.save(buffer)
    return buffer.getvalue()
