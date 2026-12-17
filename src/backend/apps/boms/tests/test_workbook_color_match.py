"""同一件数不能代替颜色证据。只用虚构生产任务和用料表。"""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from openpyxl import Workbook, load_workbook

from ..workbook_color_plan import build_color_plan
from ..workbook_import import BomWorkbookError


def workbook_bytes(*, quantity=20):
    book = Workbook()
    sheet = book.active
    sheet.title = "用料"
    for cell, value in {
        "A2": "产品编号", "C2": "DEMO01", "A3": "产品名称", "C3": "示例成品",
        "A4": "产品规格", "C4": "60×80", "E4": "生产单号", "H4": "HT29991",
        "A5": "产品数量", "C5": quantity, "A6": "所有材料按生产单要求采购",
        "A8": "配件清单", "A9": "序号", "B9": "类别", "D9": "配件名称", "E9": "规格",
        "I9": "单耗", "J9": "订单量", "K9": "单位",
        "A10": 1, "B10": "五金件", "D10": "连接块", "E10": "小号", "I10": 2, "J10": quantity, "K10": "个",
    }.items():
        sheet[cell] = value
    for start, color in [(12, "红色"), (16, "蓝色")]:
        sheet[f"A{start}"] = color + "面辅料清单"
        for col, label in {"A": "序号", "B": "配件名称", "D": "裁片名称", "G": "裁片量", "H": "原材料",
                           "K": "单位", "L": "单采购量", "M": "订单量", "N": "总采购量"}.items():
            sheet[f"{col}{start+1}"] = label
        for col, value in {"A": 1, "B": "椅面", "D": f"{color}椅面大片", "G": 1,
                           "H": f"{color}300D牛津布/1.5M门幅", "K": "米", "L": 0.5, "M": 10, "N": 5}.items():
            sheet[f"{col}{start+2}"] = value
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


class ColorMatchingTests(SimpleTestCase):
    def setUp(self):
        task = SimpleNamespace(task_number="HT29991")
        self.products = [
            SimpleNamespace(pk=pk, quantity=10, production_task=task, product_code_snapshot="DEMO01",
                            product_name_snapshot="示例成品", specification_snapshot="60*80cm",
                            color_name_snapshot=color, color_code_snapshot="", color_card_snapshot="",
                            packaging_method="")
            for pk, color in [(1, "蓝色"), (2, "红色")]
        ]
        self.book = load_workbook(BytesIO(workbook_bytes()))
        self.addCleanup(self.book.close)
        self.sheet = self.book.active

    def plan(self, **cells):
        for coord, value in cells.items():
            self.sheet[coord] = value
        with TemporaryDirectory() as directory, patch(
            "apps.boms.workbook_color_plan.workbook_catalog_categories", return_value={}
        ):
            path = Path(directory) / "用料.xlsx"
            self.book.save(path)
            return build_color_plan(path, path.name, self.products)

    def test_equal_quantities_reordered_by_color_and_hidden_revision_ignored(self):
        duplicate = self.book.copy_worksheet(self.sheet)
        with self.assertRaisesRegex(BomWorkbookError, "多张用料页"):
            self.plan()
        duplicate.sheet_state = "hidden"
        preview, _ = self.plan()
        self.assertEqual([b["product_id"] for b in preview["blocks"]], ["2", "1"])
        self.assertEqual(preview["common"][0]["purchase"], "40 个")

    def test_no_guess_from_order_or_same_color_chip(self):
        for p in self.products:
            p.color_name_snapshot = "色样待核"
        with self.assertRaisesRegex(BomWorkbookError, "无法唯一"):
            self.plan()
        self.products[0].color_name_snapshot = "深蓝"
        self.products[0].color_code_snapshot = "3"
        self.products[1].color_name_snapshot = "红"
        self.products[1].color_code_snapshot = "4"
        with self.assertRaisesRegex(BomWorkbookError, "无法唯一"):
            self.plan(A12="3号红色面辅料清单", A16="4号蓝色面辅料清单")

    def test_ambiguous_block_or_conflicting_main_material(self):
        with self.assertRaisesRegex(BomWorkbookError, "重复"):
            self.plan(A16="红色面辅料清单")
        with self.assertRaisesRegex(BomWorkbookError, "主料"):
            self.plan(A16="蓝色面辅料清单", H18="黄色牛津布")

    def test_task_suffix_totals_and_per_piece_conflicts_block_creation(self):
        with self.assertRaisesRegex(BomWorkbookError, "单号"):
            self.plan(H4="HT29991-1")
        with self.assertRaisesRegex(BomWorkbookError, "各款合计"):
            self.plan(H4="HT29991", C5=21)
        with self.assertRaisesRegex(BomWorkbookError, "订单量"):
            self.plan(C5=20, M14=9, M18=11)
        with self.assertRaisesRegex(BomWorkbookError, "N18"):
            self.plan(M14=10, M18=10, K18="PCS", L18=1, N18=20)

    def test_task_in_workbook_checked_even_when_grand_total_matches(self):
        task = self.book.create_sheet("生产任务")
        for cell, value in {"A2": "生产单号", "B2": "HT29991", "F6": "数量", "G6": "总数量",
                            "F9": 8, "F10": 12, "G9": 20}.items():
            task[cell] = value
        with self.assertRaisesRegex(BomWorkbookError, "逐款核对"):
            self.plan()
        task["F9"] = task["F10"] = 10
        task["H6"] = "分批发货"
        with self.assertRaisesRegex(BomWorkbookError, "库存或分批"):
            self.plan()
