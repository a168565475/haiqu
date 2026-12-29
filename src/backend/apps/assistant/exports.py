"""把一次查询导出成 Excel。模型只说导哪次查询、要哪几列；数据由程序按本人权限重新查，不用模型写的数字。"""
import json
from datetime import date

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from rest_framework.exceptions import ValidationError

from . import files
from .tool_queries import Found, full_rows

MAX_ROWS = 5000
_TASK = {"task_number": "生产任务单号"}
# 员工只认生产任务单号：这几列只有他点名要了（查询参数里填了 with_numbers）才导
OWN_NUMBERS = {"order_number", "purchase_order"}
# 能导的查询和列名。没写在这里的列一律不导。
COLUMNS = {
    "find_tasks": ("生产任务", {**_TASK, "order_number": "订单号", "status": "状态", "customer": "客户", "delivery_date": "交期",
                            "overdue_days": "超期天数", "planner": "计划员", "products": "产品"}),
    "delivery_risks": ("交期风险", {**_TASK, "batch": "批次", "delivery_date": "交期", "overdue_days": "超期天数", "products": "产品",
                                "batch_quantity": "数量", "completed": "已完成", "required_to_date": "到今天应完成", "unit": "单位",
                                "stage": "状态", "progress": "进度", "reason": "原因", "bottlenecks": "卡在哪", "planner": "计划员"}),
    "material_shortages": ("缺料", {**_TASK, "material": "材料", "quantity": "还差", "unit": "单位", "expected_arrival_dates": "预计到货"}),
    "outsourcing_status": ("外发未回齐", {"order_number": "外发单号", **_TASK, "status": "状态", "factories": "加工厂", "craft": "工艺", "color": "颜色",
                                     "dispatched": "发出", "returned": "回来", "not_returned": "还差", "due_date": "约定回货", "overdue_days": "超期天数"}),
    "find_stock": ("库存", {"kind": "类别", "name": "名称", "specification": "规格", "material": "材质", "color": "颜色", "category": "分类", "stage": "加工状态",
                          "quantity": "数量", "unit": "单位", "bar_length_m": "每根米数", "meters": "米数", "weight_kg": "重量（公斤）",
                          "warehouse": "仓库", "zone": "库区", "last_inbound": "最近入库"}),
    "find_reports": ("报工", {"employee": "员工", "date": "日期", **_TASK, "operation": "工序", "part": "部位", "submitted": "已提交", "waiting": "等着核实", "unit": "单位"}),
    "purchase_arrivals": ("采购到货", {"purchase_order": "采购单号", **_TASK, "product": "产品", "material": "材料", "specification": "规格", "supplier": "供应商",
                                   "unit": "单位", "ordered": "订购", "received": "已到", "not_received": "未到", "waiting_quality_check": "待质检",
                                   "due_date": "约定到货", "overdue_days": "超期天数", "notes": "说明"}),
    "purchase_needs": ("没下单的料", {**_TASK, "product": "产品", "material": "材料", "raw_material": "原料", "specification": "规格", "unit": "单位", "required": "需要",
                                "ordered": "已下单", "not_ordered": "没下单", "status": "状态", "check_why": "待核对原因", "materials": "没下单几种",
                                "to_check": "待核对几种", "needed_by": "最晚到料", "buy_before": "最迟采购", "buy_overdue_days": "已晚几天", "delivery_date": "交期"}),
    "bom_lines": ("BOM 用料", {**_TASK, "product": "产品", "color": "产品颜色", "bom_status": "BOM 状态", "section": "分区", "part": "部件", "material": "材质",
                             "specification": "规格", "per_product": "每件用量", "total": "总用量", "unit": "单位"}),
}


def _cell(value):
    """列表和小结构写成一句话，例如“铝合金折叠椅 黑色 250 把；…”。"""
    if isinstance(value, dict):
        return " ".join(str(_cell(item)) for item in value.values() if item not in (None, ""))
    if isinstance(value, list):
        return "；".join(str(_cell(item)) for item in value)
    if isinstance(value, str) and len(value) == 10 and value[4:5] == "-":
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    return value


def write_workbook(path, title: str, labels: list[str], rows: list[list], notes: list[str]) -> None:
    book = Workbook(write_only=True)
    sheet = book.create_sheet(title)
    sheet.freeze_panes = "A2"

    def cell(value, bold=False):
        made = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            made.data_type = "s"  # 一律当文字：= + - @ 开头的不能变成公式
        if bold:
            made.font = Font(bold=True)
        return made

    widths = [max([len(label) * 2, *(len(str(row[index] or "")) for row in rows[:200])]) for index, label in enumerate(labels)]
    for index, width in enumerate(widths):
        sheet.column_dimensions[chr(65 + index)].width = min(max(width + 2, 8), 50)
    sheet.append([cell(label, bold=True) for label in labels])
    for row in rows:
        sheet.append([cell(value) for value in row])
    about = book.create_sheet("说明")
    about.column_dimensions["A"].width = 100
    for note in notes:
        about.append([cell(note)])
    book.save(path)


def export_excel(actor, args) -> Found:
    from .tools import _execute, _rows, clean

    name, asked = args["query"], args.get("columns") or []
    query = args.get("args") or {}
    title, labels = COLUMNS[name]
    if not query.get("with_numbers"):
        labels = {key: label for key, label in labels.items() if key not in OWN_NUMBERS}
    unknown = [key for key in asked if key not in labels]
    if unknown:
        raise ValidationError(f"没有这几列：{'、'.join(unknown)}。可以选：{'、'.join(f'{key}（{label}）' for key, label in labels.items())}")
    with full_rows(MAX_ROWS):
        found = _execute(actor, name, json.dumps(query, ensure_ascii=False), actor.disabled)
    if isinstance(found, str):
        raise ValidationError(found)
    rows = _rows(clean(found.data)) or []
    if not rows:
        raise ValidationError("没有查到内容，没有导出。")
    keys = [key for key in labels if (key in asked if asked else any(row.get(key) not in (None, "", []) for row in rows))]
    now, total = timezone.localtime(), found.total or len(rows)
    notes = [f"{title}，{now:%Y-%m-%d %H:%M} 由 {actor.employee.display_name} 从企业智能体导出，按本人权限查询。",
             f"一共 {total} 行" + (f"，只导出前 {len(rows)} 行。" if total > len(rows) else "。"), *found.warnings]
    file = files.save_export(f"{title}_{now:%Y%m%d-%H%M}.xlsx", lambda path: write_workbook(
        path, title, [labels[key] for key in keys], [[_cell(row.get(key)) for key in keys] for row in rows], notes), actor=actor)
    return Found({"exported": file.name, "exported_rows": len(rows), "columns": [labels[key] for key in keys]},
                 warnings=(f"一共 {total} 行，只导出前 {MAX_ROWS} 行。",) if total > len(rows) else ())
