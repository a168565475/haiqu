"""原表定量与 ERP 建议逐行核对。"""
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from ..import_plan import build_import_plan
from .test_import_plan import pipe, task


def original(row, product, total, choice=None):
    material = pipe(f"D{row}", "same", [str(product)], purchase_total=total)
    material["purchase_cell"] = f"Q{row}"
    if choice:
        material["pipe"]["bar_choice"] = choice
    return material


class PipeChoiceTests(SimpleTestCase):
    def test_shared_allowance_once_and_last_use(self):
        for first, quantities in (("SOURCE", [303, 305]), ("ERP", [300, 308])):
            plan = build_import_plan(task(original(10, 0, 303, first), original(11, 1, 304, "ERP"),
                                          counts=(300, 300, 100)))
            a, b = plan["purchases"]
            self.assertEqual([a["bar_count"], b["bar_count"]], quantities)
            self.assertEqual(b["bar_comparison"]["allowance_product_id"], "1")
            self.assertEqual(b["bar_comparison"]["group_allowance_bars"], 8)
            self.assertEqual(a["bar_count"] + b["bar_count"], 608)

    def test_two_parts_in_last_variant_do_not_depend_on_row_order(self):
        rows = [original(10, 0, 303, "SOURCE"), original(11, 0, 304, "ERP")]
        for order in (rows, rows[::-1]):
            plan = build_import_plan(task(*order, counts=(300,)))
            self.assertEqual({p["cell"]: p["bar_count"] for p in plan["purchases"]}, {"Q10": 303, "Q11": 305})
            self.assertFalse(plan["questions"])

    def test_later_erp_choice_keeps_earlier_automatic_base_only(self):
        first = pipe("D10", "same", ["0"])
        last = original(11, 1, 304, "ERP")
        plan = build_import_plan(task(first, last, counts=(300, 300)))
        a, b = plan["purchases"]
        self.assertEqual((a["bar_count"], b["bar_count"]), (300, 308))
        self.assertTrue(a["requires_confirmation"])
        self.assertFalse(plan["questions"])

    def test_same_suggestion_needs_no_decision_and_no_double_rounding(self):
        p, = build_import_plan(task(original(10, 0, "1887.257"), counts=(1869,)))["purchases"]
        self.assertEqual(p["bar_count"], 1888)
        self.assertFalse(p["bar_comparison"]["requires_choice"])
        self.assertEqual(p["bar_comparison"]["erp_bars"], 1888)
        self.assertEqual(p["source_bar_count"], "1887.257")

    def test_same_length_without_identity_and_shortage_are_not_automatic(self):
        rows = [original(10, 0, 203), original(11, 0, 201)]
        for row in rows:
            del row["pipe"]["source_inventory_material_id"]
        plan = build_import_plan(task(*rows))
        self.assertFalse(plan["purchases"])
        self.assertEqual({q["code"] for q in plan["questions"]}, {"PIPE_ALLOWANCE"})
        self.assertFalse(build_import_plan(task(original(10, 0, 199, "ERP")))["purchases"])

    def test_no_override_for_supply_exception_or_zero(self):
        zero, = build_import_plan(task(original(10, 0, 0)))["purchases"]
        self.assertEqual(zero["bar_count"], 0)
        self.assertNotIn("bar_comparison", zero)
        for row in (original(10, 0, 0, "ERP"), dict(original(10, 0, 210, "ERP"), supply="客供"),
                    original(10, 0, 210, "BOTH")):
            with self.assertRaises(ValidationError):
                build_import_plan(task(row))
