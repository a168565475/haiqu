"""把列表导成 Excel，列和顺序照业务部原来的登记表。"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

INVOICE = {"UNTAXED": "不含税", "MISSING": "", "PART": "收到一部分", "RECEIVED": "已收到"}
ORDER_COLUMNS = (
    ("订单编号", "order_no", 14), ("供应商", "supplier_full_name", 28), ("业务", "salesperson", 9), ("跟单", "order_follower", 9),
    ("验货", "inspector", 9), ("品名", "product_name", 16), ("数量", "quantity", 9), ("单价", "unit_price", 9), ("总金额", "amount", 13),
    ("付款方式", "payment_label", 24), ("定金金额", "deposit_amount", 12), ("定金付款日期", "deposit_paid_on", 13),
    ("余款金额", "balance", 12), ("余款付款日期", "balance_paid_on", 13), ("正本合同", lambda row: "已收到" if row["original_received_on"] else "", 10),
    ("发票", lambda row: INVOICE[row["invoice"]], 11), ("交期", "delivery_on", 12), ("出货日期", "shipped_on", 12), ("出货数量", "shipped", 10),
    ("发货数据", "difference", 10), ("备注", "internal_note", 30), ("状态", "status_label", 9),
)
ORDERED = {True: "是", False: "否", None: ""}
SAMPLE_COLUMNS = (
    ("样品单编号", "sample_no", 20), ("供应商名称", "supplier_name", 26), ("采购", "purchaser", 9), ("业务", "salesperson", 9),
    ("样品名称", "name", 18), ("样品数量", "quantity", 10), ("样品费", "fee", 10), ("样品费支付日期", "fee_paid_on", 15), ("样品交期", "due_on", 12),
    ("是否下单", lambda row: ORDERED[row["is_ordered"]], 10), ("样品费是否返还", lambda row: row["refund_label"] if row["refund"] else "", 15),
    ("样品单异常情况说明", "remark", 34),
)
NUMBERS = {"unit_price", "amount", "deposit_amount", "balance", "fee"}


def build_sheet(title, columns, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append([label for label, _, _ in columns])
    for index, (_, _, width) in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.cell(1, index).font = Font(bold=True)
    for position, row in enumerate(rows, 2):
        for index, (_, key, _) in enumerate(columns, 1):
            value = key(row) if callable(key) else row[key]
            if key in NUMBERS and value:
                try:
                    value = float(value)
                except ValueError:
                    pass  # 单价不一样时写的是“多个”
            cell = sheet.cell(position, index, None if value == "" else value)
            if isinstance(value, str):
                cell.data_type = "s"  # 以等号开头的也只当文字，不当公式
            if key in NUMBERS:
                cell.number_format = "#,##0.00##" if key == "unit_price" else "#,##0.00"
            cell.alignment = Alignment(vertical="center", wrap_text=key in ("internal_note", "remark"))
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    output = BytesIO()
    book.save(output)
    return output.getvalue()
