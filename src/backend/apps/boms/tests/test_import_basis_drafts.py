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

    def test_reversed_extraction_still_assigns_extra_to_last_task_variant_using_tube(self):
        first = self.products[0]
        second = self.new_product(2, 10)
        self.products = [second, first]
        tube = {
            "sheet": "用料", "cell": "D10", "purchase_cell": "Q10", "source_text": "圆管",
            "unit": "根", "category": "管材类", "supply": "自购", "scope": "ALL",
            "quantity": {"per_unit": 2, "purchase_total": "11"},
            "pipe": {"cutting_length_mm": 500, "pieces_per_bar": 4, "source_raw_bar_length_m": "2.1",
                     "bar_choice": "ERP"},
            **directory("TUBE", "TUBE", "圆管", {"shape": "圆管", "section_size": "20",
                                                 "thickness": "1", "material": "钢"}, "根"),
        }
        saved = self.save(self.build(tube)).data["data"]
        self.assertTrue(saved["readback_diff"]["matched"])
        rows = BomLine.objects.order_by("section__bom__product_line__line_number")
        self.assertEqual(list(rows.values_list("suggested_bar_count", flat=True)), [5, 10])
        self.assertEqual(self.preview["plan"]["purchases"][0]["bar_comparison"]["allowance_product_id"],
                         second["id"])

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

    def test_cut_per_part_multiplies_pieces_but_not_fabric_purchase(self):
        fabric = {"sheet": "布面", "cell": "D10", "source_text": "网布面料", "category": "面料类", "unit": "米",
                  "supply": "自购", "quantity": {"per_unit": "0.3", "purchase_total": 3}, "purchase_cell": "N10",
                  **directory("FABRIC", "AUXILIARY_GENERAL", "网布", {"specification": "标准网"}, "米")}
        part = {"sheet": "布面", "cell": "B11", "source_text": "扶手", "category": "裁剪明细", "unit": "个",
                "role": "SEWN_PART", "quantity": {"per_unit": 2}, "name": "扶手", "pending_new": True}
        cut = {"sheet": "布面", "cell": "D12", "source_text": "扶手内片 18×10cm", "cut_cell": "G12",
               "specification": "18×10cm",
               "role": "CUT_PIECE", "unit": "片", "category": "裁剪明细", "quantity": {"per_unit": 2},
               "links": {"parent_part_row": 11, "fabric_source_row": 10},
               **directory("FABRIC_SEMI", "FABRIC_SEMI", "扶手内片", {}, "片")}
        self.assert_needs_answer("CUT_BASIS", cut, part, fabric)
        cut["cut_basis"] = "PER_PART"
        payload = self.build(cut, part, fabric)
        usage, = (line for line in self.preview["plan"]["lines"] if line["role"] == "CUT_PIECE")
        self.assertEqual((usage["per_unit"], usage["net_total"]), ("4", "40"))
        saved = self.save(payload).data["data"]
        self.assertEqual(saved["readback_diff"], {"matched": True, "checked_boms": 1,
                                                 "checked_lines": 3, "differences": []})
        piece = BomLine.objects.get(component_kind="CUT_PIECE")
        self.assertEqual((piece.parent_part.parts_per_product, piece.pieces_per_part, piece.total_consumption),
                         (2, 2, "40"))
        origin = piece.raw_values["import_plan"]
        self.assertEqual((origin["cut_basis"], origin["cut_cell"], origin["quantity"]["per_unit"]),
                         ("PER_PART", "G12", "2"))
        self.assertEqual(piece.parent_part.source_row_number, 11)
        self.assertEqual(piece.fabric_source_line.source_row_number, 10)
        self.assertEqual(Decimal(piece.fabric_source_line.total_purchase_quantity), Decimal("3"))
        self.assertFalse(piece.purchase_required)
        self.assertFalse(piece.parent_part.purchase_required)
