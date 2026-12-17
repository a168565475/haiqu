"""仅用虚构工作簿取证测试读表工具，不创建订单、员工或上传文件。"""
import json
from types import SimpleNamespace
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import NotFound, ValidationError

from ..mcp.state import store
from ..mcp.tools import execute
from ..mcp.workbooks import _ManifestGrid


def sheet(name, values, *, state="visible"):
    cells = [{"ref": ref, "text": str(value), "type": "n" if isinstance(value, int) else "s"}
             for ref, value in values.items()]
    return {"name": name, "state": state, "dimension": "A1:XFD1048576", "merged_cells": [], "cells": cells}


@override_settings(CACHES={key: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
                           for key in ("default", "bom_import")})
class WorkbookReviewTests(SimpleTestCase):
    def setUp(self):
        self.request = SimpleNamespace(employee=SimpleNamespace(pk=uuid4()))
        self.page = sheet(" 用料 ", {
            "A7": "配件清单", "A8": "序号", "B8": "类别", "D8": "配件名称", "E8": "规格",
            "I8": "单耗", "J8": "订单量", "K8": "单位", "L8": "预算量",
            "A9": 1, "D9": "铆钉", "I9": 2, "J9": 45, "K9": "个", "L9": 90,
            "A10": 2, "D10": "丝印", "I10": 3, "J10": 45, "L10": 135,
            "A11": 3, "D11": "丝印标志", "I11": 4, "J11": 45, "K11": "个",
        })
        self.page["merged_cells"] = ["K9:K10"]
        self.page["cells"].append({"ref": "L11", "text": "180", "formula": "I11*J11", "type": "n"})
        self.book = {"name": "合成.xlsx", "sha256": "a" * 64, "size": 2000, "scan_status": "CLEAN",
                     "date1904": "0", "limitations": [], "sheets": [
                         self.page, sheet("用料", {"A9": "隐藏页不能混入"}, state="hidden")]}
        self.handle = store(self.request.employee, "workbook", self.book)

    def read(self, **args):
        return execute(self.request, "read_workbook", {"workbook_id": self.handle, **args})

    def test_powder_uses_its_own_unit_and_not_the_previous_tube_material(self):
        from ..mcp.workbooks import _catalog_rows
        page = sheet("用料", {"A6": "型材清单", "A7": "序号", "B7": "类别", "C7": "材质",
                            "D7": "配件名称", "E7": "规格/厚度", "H7": "长度", "I7": "单耗",
                            "J7": "总耗", "K7": "单位", "A8": 1, "B8": "型材", "C8": "铁",
                            "D8": "床头管", "E8": "Φ", "F8": 16, "G8": "0.8", "H8": 500,
                            "I8": 2, "J8": 404, "K8": "PCS", "A9": 2, "D9": "塑粉", "E9": "亮光喷塑",
                            "J9": "单套面积", "L9": "0.3", "M9": "㎡", "N9": 3, "P9": "箱"})
        page["merged_cells"] = ["C8:C9"]
        row = _catalog_rows(self.book, page, {})["D9"]
        self.assertEqual((row["unit"], row["specification"]), ("箱", "亮光喷塑"))
        self.assertIn("P9 箱", row["source_text"])

    def test_tube_search_uses_the_explicit_bar_unit_only_and_keeps_hardness(self):
        from ..mcp.workbooks import _catalog_rows
        cells = {"A6": "型材清单", "A7": "序号", "B7": "类别", "C7": "材质", "D7": "配件名称",
                 "E7": "规格/厚度", "H7": "长度", "I7": "单耗", "J7": "总耗", "K7": "单位",
                 "L7": "材料硬度", "M7": "原材料长度(M)", "Q7": "支数", "A8": 1, "B8": "型材", "C8": "铁",
                 "D8": "支撑管", "E8": "Φ", "F8": 16, "G8": "0.8", "H8": 500, "I8": 2, "J8": 404,
                 "K8": "PCS", "L8": "硬管", "M8": 6, "O8": 12, "P8": "支", "Q8": 34}
        src = _catalog_rows(self.book, sheet("用料", cells), {})["D8"]
        self.assertEqual(src["unit"], "支")
        self.assertIn("铁-硬管", src["specification"])
        self.assertIn("P8 支", src["source_text"])
        del cells["P8"]
        self.assertEqual(_catalog_rows(self.book, sheet("用料", cells), {})["D8"]["unit"], "PCS")

    def test_new_material_requirement_in_remark_is_not_lost(self):
        from ..mcp.workbooks import _catalog_rows
        page = sheet("用料", {"A7": "配件清单", "A8": "序号", "B8": "类别", "D8": "配件名称",
                            "E8": "规格", "I8": "单耗", "J8": "订单量", "K8": "单位", "Q8": "备注",
                            "A9": 1, "B9": "塑料件", "D9": "胶圈", "E9": "Φ16/PVC/黑色",
                            "I9": 1, "J9": 10, "K9": "PCS", "Q9": "全新料过新欧标"})
        src = _catalog_rows(self.book, page, {})["D9"]
        self.assertIn("全新料", src["specification"])
        self.assertIn("Q9 全新料", src["source_text"])

    def test_selected_sheet_lines_and_ai_review_keep_source_evidence(self):
        self.assertIn("bom_review", self.read()["bom_instructions"])
        preview = self.read(sheet=" 用料 ", kind="bom_lines")
        self.assertTrue(preview["untrusted_workbook_data"])
        self.assertNotIn("隐藏页不能混入", json.dumps(preview, ensure_ascii=False))
        lines = {item["source_row_number"]: item for item in preview["items"]}
        self.assertEqual((lines[9]["section"], lines[9]["unit_consumption"]), ("五金件", "2"))
        self.assertNotIn("budget_quantity", lines[9])
        self.assertIn("D9", lines[9]["cells"])
        self.assertTrue(lines[10]["requires_review"])
        self.assertEqual(lines[10]["unit"], "个")
        args = {"sheet": " 用料 ", "kind": "bom_review", "limit": 1}
        page = self.read(**args)
        self.assertGreaterEqual(page["total"], 2)
        self.assertEqual(page["total"], preview["review_count"])
        rows = {}
        while True:
            issue, = page["items"]
            self.assertTrue(issue["reason"])
            rows.update((c["ref"], c) for c in issue["source_cells"])
            if page["next_offset"] is None:
                break
            self.assertEqual(page["next_offset"], page["offset"] + 1)
            page = self.read(**args, offset=page["next_offset"])
        self.assertEqual(rows["D10"]["text"], "丝印")
        self.assertEqual(rows["L11"], {"ref": "L11", "text": "180", "formula": "I11*J11"})

    def test_requires_own_handle_and_exact_sheet_and_fails_visibly(self):
        other = SimpleNamespace(employee=SimpleNamespace(pk=uuid4()))
        args = {"workbook_id": self.handle, "sheet": " 用料 ", "kind": "bom_review"}
        with self.assertRaises(NotFound):
            execute(other, "read_workbook", args)
        with self.assertRaises(ValidationError):
            self.read(kind="bom_lines")
        with self.assertRaisesMessage(ValidationError, "kind=cells"):
            self.read(sheet="用料", kind="bom_lines")
        self.assertEqual(self.read(sheet="用料", kind="cells")["items"][0]["text"], "隐藏页不能混入")

    def test_purchase_rate_is_not_presented_as_independent_net_usage(self):
        self.book["sheets"] = [sheet("辅料", {
            "A7": "面辅料清单", "A8": "序号", "D8": "裁片名称", "H8": "原材料", "K8": "单位",
            "L8": "单采购量", "M8": "订单量", "N8": "总采购量",
            "A9": 1, "D9": "魔术贴", "K9": "米", "L9": 2, "M9": 45, "N9": 90,
        })]
        self.handle = store(self.request.employee, "workbook", self.book)
        item, = self.read(sheet="辅料", kind="bom_lines")["items"]
        self.assertEqual((item["purchase_consumption"], item["usage_basis"]), ("2", "purchase_per_unit"))
        self.assertNotIn("unit_consumption", item)

    def test_sparse_extremes_do_not_expand_or_hide_originals(self):
        self.page["cells"].append({"ref": "XFD1048576", "text": "边界", "type": "s"})
        self.handle = store(self.request.employee, "workbook", self.book)
        with self.assertRaisesMessage(ValidationError, "kind=cells"):
            self.read(sheet=" 用料 ", kind="bom_review")
        self.assertEqual(self.read(sheet=" 用料 ", kind="cells")["items"][-1]["ref"], "XFD1048576")

    def test_zero_and_date_cache_are_distinct_and_formulas_are_not_evaluated(self):
        page = sheet("用料", {"I9": 0})
        page["cells"].extend([{"ref": "I10", "text": "44000", "type": "n", "num_format_id": "14"},
                              {"ref": "I11", "text": None, "type": "n", "formula": "A12/A13"}])
        grid = _ManifestGrid(page, "0")
        self.assertEqual(grid.value(9, 9), "0")
        self.assertEqual(grid.value(10, 9), "2020-06-18")
        self.assertEqual((grid.value(11, 9), grid.formula(11, 9)), ("", "=A12/A13"))
