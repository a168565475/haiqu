from decimal import Decimal

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.boms.material_flow_bom import apply_line_quantities
from apps.boms.models import BomLine, BomSection
from apps.boms.workbook_pipe_quantity import apply_workbook_pipe_inputs
from apps.procurement.services import _source_quantity


class WorkbookQuantityTests(SimpleTestCase):
    def imported_line(self, title, unit, usage, base, purchase):
        evidence = dict(unit=unit, unit_consumption=usage, source_order_quantity=base,
                        total_purchase_quantity=purchase)
        line = BomLine(section=BomSection(section_type="FABRIC", title=title), line_number=1,
                       raw_values={"workbook_quantity": evidence}, **evidence)
        return line

    def test_row_basis_survives_repeated_saves(self):
        line = self.imported_line("面料类", "米", "0.41", "4141", "1697.81")
        for _ in range(2):
            apply_line_quantities(line, Decimal("119400"))
            self.assertEqual(Decimal(line.total_consumption), Decimal("1697.81"))
            self.assertEqual(line.total_purchase_quantity, "1697.81")

    def test_explicit_zero_purchase_is_independent_of_gross_usage(self):
        line = self.imported_line("面料类", "米", "16", "4141", "0")
        apply_line_quantities(line, 119400)
        self.assertEqual(Decimal(line.total_consumption), 66256)
        self.assertEqual(line.total_purchase_quantity, "0")
        self.assertEqual(_source_quantity(line, None)[0], 0)

    def test_accessory_uses_its_own_count_and_unit(self):
        line = self.imported_line("辅料类", "PCS", "2", "201", "402")
        apply_line_quantities(line, 202)
        self.assertEqual(line.unit, "PCS")
        self.assertEqual(Decimal(line.total_consumption), 402)
        self.assertEqual(line.total_purchase_quantity, "402")

    def test_blank_purchase_does_not_fall_back_to_whole_order(self):
        line = self.imported_line("辅料类", "米", "2", "", "")
        apply_line_quantities(line, 202)
        self.assertEqual(line.total_purchase_quantity, "")
        self.assertEqual(line.total_consumption, "")
        self.assertIsNone(_source_quantity(line, None)[0])

    def test_paint_powder_preserves_separate_net_and_budget_in_boxes(self):
        line = self.imported_line("辅料类", "箱", "", "", "4.2119375")
        line.raw_values["workbook_quantity"]["total_consumption"] = "3.2119375"
        line.total_consumption = "3.2119375"
        line.budget_quantity = "4.2119375"
        apply_line_quantities(line, 1700)
        self.assertEqual((line.unit, line.total_consumption, line.total_purchase_quantity, line.budget_quantity),
                         ("箱", "3.2119375", "4.2119375", "4.2119375"))

    def test_external_purchase_zero_and_meter_rate_survive_save(self):
        line = self.imported_line("辅料类", "米", "0.85", "0", "0")
        line.raw_values["purchase_required"] = False
        apply_line_quantities(line, 1002)
        self.assertFalse(line.purchase_required)
        self.assertEqual((line.unit_consumption, line.total_consumption, line.total_purchase_quantity), ("0.85", "0", "0"))

    def test_manual_fabric_still_recalculates_when_rate_changes(self):
        line = BomLine(section=BomSection(section_type="FABRIC", title="面料类"), line_number=1,
                       unit="米", unit_consumption="2")
        apply_line_quantities(line, 202)
        self.assertEqual(Decimal(line.total_purchase_quantity), 404)

    def test_unknown_section_cannot_pass_product_verification(self):
        line = self.imported_line("待核分类", "个", "2", "201", "402")
        with self.assertRaisesMessage(ValidationError, "请先确认此行的实际分类"):
            apply_line_quantities(line, 201, require_complete=True)

    def test_pipe_with_ambiguous_two_dimension_section_cannot_pass_verification(self):
        for unresolved in ("", "待核", "Φ"):
            line = BomLine(section=BomSection(title="管材类", section_type="PROFILE"), line_number=1,
                           raw_values={"workbook_source_title": "型材清单", "tube_shape": unresolved, "tube_diameter": "20*28"})
            with self.assertRaisesMessage(ValidationError, "请核对原表管材截面形状"):
                apply_line_quantities(line, 100, require_complete=True)

    def test_catalog_unit_cannot_silently_relabel_the_workbook_purchase(self):
        line = self.imported_line("辅料类", "箱", "1", "201", "201")
        line.material_catalog_id = "7d51a5b9-d9ef-4882-a0b2-f1856ed85cf7"
        line.material_selection_snapshot = {"unit_name": "个"}
        with self.assertRaisesMessage(ValidationError, "原表用量单位"):
            apply_line_quantities(line, 201)

    def pipe(self, formula, purchase):
        row = {"source_row_number": 10, "length_value": "695", "source_formulas": {"Q": formula},
               "raw_values": {"J": "400", "M": "6.305", "N": "切", "O": "9", "P": "支", "Q": purchase,
                              "tube_cut_piece_count": "9", "import_material_matching_deferred": True}}
        apply_workbook_pipe_inputs(row, {"J": "总耗", "M": "原材料长度(M)", "Q": "支数"})
        return BomLine(section=BomSection(title="管材类", section_type="PROFILE"), line_number=1,
                       length_value=row["length_value"], unit_consumption="2", raw_values=row["raw_values"])

    def test_pipe_source_length_and_explicit_allowance_survive_resave(self):
        for formula, purchase, expected in (("=J10/O10*1.01", "44.888888", 45), ("=J10/O10+10", "54.44444", 55),
                                             ("=J10/O10", "44.4444444", 45)):
            with self.subTest(formula=formula):
                line = self.pipe(formula, purchase)
                for _ in range(2):
                    apply_line_quantities(line, 200, recalculate_pipe=True)
                    self.assertEqual(Decimal(line.original_material_length), Decimal("6.305"))
                    self.assertEqual(line.suggested_bar_count, expected)
                    self.assertEqual(Decimal(line.total_purchase_quantity), expected * Decimal("6.305"))
                if "*" in formula:
                    self.assertEqual(line.raw_values["source_purchase_allowance_percent"], "1")

    def test_pipe_cached_total_is_kept_only_for_the_source_basis(self):
        line = self.pipe("", "46.8")
        apply_line_quantities(line, 200, recalculate_pipe=True)
        self.assertEqual(line.suggested_bar_count, 47)
        apply_line_quantities(line, 100, recalculate_pipe=True)
        self.assertEqual((line.suggested_bar_count, line.total_purchase_quantity), (None, ""))
        self.assertTrue(line.raw_values["workbook_pipe_allocation_pending"])
        self.assertIsNone(_source_quantity(line, None)[0])

    def test_extra_ten_bars_for_one_source_order_are_not_repeated_on_every_split_product(self):
        line = self.pipe("=J10/O10+10", "54.44444")
        apply_line_quantities(line, 100, recalculate_pipe=True)
        self.assertIsNone(line.suggested_bar_count)
        self.assertTrue(line.raw_values["workbook_pipe_allocation_pending"])
