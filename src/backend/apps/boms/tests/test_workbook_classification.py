"""用虚构原格检查归区、存疑及同一附件的目录授权边界。"""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings

from ..mcp import workbooks
from ..mcp.state import store
from ..workbook_import import parse_bom_grid
from .test_mcp_workbook_review import sheet


ACCESSORY = {"A1": "配件清单（五金配件过盐雾测试）", "A2": "序号", "B2": "类别", "D2": "配件名称",
             "E2": "规格", "I2": "单耗", "K2": "单位", "L2": "预算量"}
FABRIC = {"A1": "面辅料清单", "A2": "序号", "B2": "配件名称", "D2": "裁片名称", "G2": "裁片量",
          "H2": "原材料", "K2": "单位", "L2": "单采购量", "M2": "订单量", "N2": "总采购量"}


def parse(fields, categories):
    grid = workbooks._ManifestGrid(sheet("用料", fields), "0")
    plan = parse_bom_grid(grid, "测试.xlsx", sheet_name="用料", catalog_categories=categories)
    lines = {line["source_row_number"]: line for group in plan["sections"] for line in group["lines"]}
    issues = {row["row"]: row["reason"] for row in plan["calculation_summary"]["ai_review"]}
    return lines, issues


class WorkbookClassificationTests(SimpleTestCase):
    def test_mixed_heading_not_a_hardware_label_and_no_catalog_binding(self):
        lines, issues = parse({
            **ACCESSORY, "B3": "塑料件及包材", "D3": "说明书", "I3": 1, "D4": "连接片", "I4": 1,
            "D5": "丝印", "I5": 1, "D6": "PP袋", "E6": "塑料自封袋", "I6": 2,
        }, {"说明书": "包材类", "丝印": "包材类", "塑料自封袋": "包材类"})
        self.assertEqual(set(issues), {4, 5})
        self.assertIn("工艺", issues[5])
        for row in (3, 6):
            self.assertEqual(lines[row]["category"], "包材类")
            self.assertNotIn("material_catalog_id", lines[row])
            self.assertTrue(lines[row]["raw_values"]["workbook_category_evidence"])
        self.assertEqual(lines[6]["part_name"], "PP袋")

    def test_single_heading_and_coating_are_evidence_but_color_alone_is_not(self):
        lines, issues = parse({
            **ACCESSORY, "D3": "垫片", "E3": "白色", "I3": 1, "D4": "垫片", "E4": "蓝白锌", "I4": 2,
            "A5": "包材清单", "A6": "序号", "D6": "品名", "I6": "单耗", "L6": "预算量",
            "D7": "独立附件", "I7": 3, "D8": "目录异类", "I8": 1,
        }, {"目录异类": "五金件"})
        self.assertEqual(set(issues), {3, 8})
        self.assertEqual(lines[4]["category"], "五金件")
        self.assertEqual(lines[7]["category"], "包材类")
        self.assertEqual(lines[8]["raw_values"]["workbook_review_kind"], "category_conflict")

    def test_raw_name_conflict_and_explicit_accessory_are_not_overridden(self):
        lines, issues = parse({
            **FABRIC, "D3": "目珠", "H3": "大圆珠/黑色/PP", "K3": "PCS", "L3": 1,
            "D4": "束口珠", "H4": "大圆珠黑色", "K4": "PCS", "L4": 1,
            "D5": "外袋拉链", "H5": "5号/黑色", "K5": "M", "L5": 0.6,
            "B6": "外袋辅料", "D6": "垫布", "K6": "片", "L6": 2,
        }, {"目珠": "辅料类", "大圆珠": "塑料件类", "拉链": "辅料类", "垫布": "裁剪明细"})
        self.assertEqual(set(issues), {3, 4, 6})
        self.assertEqual([lines[r]["category"] for r in range(3, 7)], ["待核分类", "待核分类", "辅料类", "辅料类"])
        self.assertIn("不能按规格", issues[4])
        self.assertEqual(lines[6]["raw_values"]["workbook_category_hint"], "裁剪明细")
        self.assertIn("核对用途", issues[6])
        self.assertEqual(lines[5]["raw_values"]["workbook_component_status"], "material")
        self.assertEqual(lines[5]["purchase_consumption"], "0.6")

    def test_tube_fit_does_not_prove_plastic_material(self):
        lines, issues = parse({
            **ACCESSORY, "D3": "伸缩套", "E3": "匹配两种圆管", "I3": 1,
            "D4": "伸缩套", "E4": "黑色/PP", "I4": 2,
        }, {"伸缩套": "塑料件类"})
        self.assertEqual(set(issues), {3})
        self.assertEqual(lines[3]["category"], "待核分类")
        self.assertEqual(lines[4]["category"], "塑料件类")

    def test_same_name_piece_preserves_purchase_and_does_not_guess_fabric(self):
        lines, issues = parse({
            **FABRIC, "D3": "垫布", "G3": 1, "K3": "片", "L3": 1, "M3": 10, "N3": 10,
            "D4": "垫布", "G4": 1, "K4": "片", "L4": 2, "M4": 10, "N4": 20,
            "D5": "垫布", "K5": "PCS", "L5": 2, "M5": 10, "N5": 20,
            "D6": "垫布", "G6": 2, "K6": "M", "L6": 0.1, "M6": 10, "N6": 1,
        }, {"垫布": "裁剪明细"})
        self.assertEqual(set(issues), {3, 4, 5, 6})
        self.assertEqual(lines[3]["raw_values"]["workbook_review_kind"], "component_source")
        self.assertIn("来源面料", issues[3])
        self.assertIn("不能直接对应", issues[4])
        self.assertIn("不能拿单采购量代替片数", issues[5])
        self.assertIn("按米", issues[6])
        for row, amount in ((3, "10"), (4, "20"), (5, "20"), (6, "1")):
            self.assertEqual(lines[row]["category"], "待核分类")
            self.assertEqual(lines[row]["total_purchase_quantity"], amount)
            self.assertNotIn("workbook_fabric_key", lines[row]["raw_values"])
            self.assertTrue(lines[row]["raw_values"]["import_material_matching_deferred"])

    @override_settings(CACHES={name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
                                for name in ("default", "bom_import")})
    def test_workbook_handle_does_not_cache_catalog_permissions(self):
        request = SimpleNamespace(user=object(), employee=SimpleNamespace(pk=uuid4()))
        page = sheet("用料", {**ACCESSORY, "D3": "罕见附件", "I3": 1})
        handle = store(request.employee, "workbook", {
            "name": "测试.xlsx", "sha256": "a" * 64, "date1904": "0", "sheets": [page]})
        args = {"workbook_id": handle, "sheet": "用料", "kind": "bom_lines"}
        with patch.object(workbooks.module_policy, "has_permission", side_effect=[False, True, False]) as allowed, \
                patch.object(workbooks, "workbook_catalog_categories", return_value={"罕见附件": "包材类"}) as lookup:
            first, = workbooks.read_workbook(request, args)["items"]
            allowed.assert_called_once_with(request, "material_catalog.view_materialcatalog")
            lookup.assert_not_called()
            second, = workbooks.read_workbook(request, args)["items"]
            third, = workbooks.read_workbook(request, args)["items"]
            lookup.assert_called_once_with()
        self.assertEqual(first["section"], "待核分类")
        self.assertEqual(second["section"], "包材类")
        self.assertIn("category_evidence", second)
        self.assertEqual(third, first)
