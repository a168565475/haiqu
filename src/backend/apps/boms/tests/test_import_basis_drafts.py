"""通过建计划和保存接口验证有原格的管材与多部位裁片，限虚构测试库。"""
from decimal import Decimal

from rest_framework.test import APITestCase

from ..models import Bom, BomImportDraftReceipt, BomLine
from .test_import_plan_drafts import DraftFixtures, directory


class ImportBasisDraftTests(DraftFixtures, APITestCase):
    def assert_needs_answer(self, code, *rows):
        payload = self.build(*rows)
        self.assertIn(code, {q["code"] for q in self.preview["checks"]["questions"]})
        self.save(payload, 400)
        self.assertFalse(Bom.objects.exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())

    def test_pipe_choice_changes_final_quantity_without_adding_both_allowances(self):
        tube = {
            "sheet": "用料", "cell": "D10", "purchase_cell": "Q10", "source_text": "圆管电镀",
            "unit": "根", "category": "管材类", "supply": "自购",
            "quantity": {"per_unit": 2, "purchase_total": "5.25"},
            "pipe": {"cutting_length_mm": 500, "pieces_per_bar": 4, "source_raw_bar_length_m": "2.1",
                     "headers": {"J": "总耗", "O": "每根切割支数", "Q": "支数"},
                     "raw_values": {"J": "20", "O": "4", "Q": "5.25"},
                     "source_formulas": {"Q": "=J10/O10*1.05"}},
            **directory("TUBE", "TUBE", "圆管", {"shape": "圆管", "section_size": "20",
                                                 "thickness": "1", "material": "钢"}, "根"),
        }
        self.assert_needs_answer("PIPE_BAR_CHOICE", tube)
        # 10 件共 20 段，基础 5 支。原表含损耗向上取 6 支，ERP 另一个方案为 5 + 5 支。
        for choice, bars, meters in (("SOURCE", 6, "12.60"), ("ERP", 10, "21.00")):
            with self.subTest(choice=choice):
                tube["pipe"]["bar_choice"] = choice
                saved = self.save(self.build(tube)).data["data"]
                self.assertTrue(saved["readback_diff"]["matched"])
                line = BomLine.objects.get(section__bom_id=saved["drafts"][0]["id"])
                self.assertEqual((line.suggested_bar_count, line.suggested_purchase_meters), (bars, Decimal(meters)))
                self.assertEqual(Decimal(line.total_purchase_quantity), Decimal(meters))
                comparison = line.raw_values["import_plan"]["bar_comparison"]
                self.assertEqual((comparison["source_bars"], comparison["erp_bars"], comparison["choice"]),
                                 (6, 10, choice))
                self.assertEqual((Decimal(comparison["source_meters"]), Decimal(comparison["erp_meters"])),
                                 (Decimal("12.60"), Decimal("21.00")))
