import unittest

from deploy.bom_import_eval.workbook_fidelity import quantities


class FidelityTests(unittest.TestCase):
    def test_equal_numbers_do_not_mask_swapped_roles_or_missing_evidence(self):
        raw = {"workbook_source_header_row": 3, "workbook_quantity_cells": {"unit_consumption": "L4"}}
        line = dict(source_row_number=4, part_name="螺钉", unit_consumption="2", raw_values=raw)
        page = {"cells": {3: [{"I": "单耗", "L": "预算量"}, {}], 4: [{"I": "2", "L": "2"}, {}]},
                "plan": {"sections": [{"title": "五金件", "lines": [line]}]}}
        self.assertFalse(next(quantities(page))["match"])
        raw["workbook_quantity_cells"]["unit_consumption"] = "I4"
        self.assertTrue(next(quantities(page))["match"])
        line["unit_consumption"] = "3"
        self.assertFalse(next(quantities(page))["match"])

    def test_derived_total_must_have_record_and_correct_variant_quantity(self):
        info = {"usage_basis": "purchase_per_unit"}
        raw = {"workbook_source_header_row": 3, "workbook_quantity": info}
        line = dict(source_row_number=4, part_name="辅料", total_consumption="2.5", raw_values=raw)
        page = {"cells": {3: [{"L": "单采购量", "M": "订单量"}, {}], 4: [{"L": "0.5", "M": "5"}, {}]},
                "plan": {"sections": [{"title": "辅料类", "lines": [line]}]}}
        self.assertFalse(next(quantities(page))["match"])
        info["usage_formula"] = "purchase_consumption * source_order_quantity"
        self.assertTrue(next(quantities(page))["match"])
        line["total_consumption"] = "25"
        self.assertFalse(next(quantities(page))["match"])
