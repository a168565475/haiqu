"""原表定量与 ERP 建议逐行核对。"""
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from ..import_plan import build_import_plan
from ..import_plan.pipes import bar_choice_question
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

    def test_explains_whole_order_threshold_and_credits_only_once(self):
        first = original(10, 0, 303, "SOURCE")
        second = original(11, 1, 304)
        plan = build_import_plan(task(first, second, counts=(300, 300, 100)))
        p = plan["purchases"][1]
        c = p["bar_comparison"]
        self.assertEqual((c["group_base_bars"], c["group_source_bars"], c["group_target_bars"]), (600, 607, 608))
        self.assertEqual((c["credited_elsewhere"], c["erp_extra_bars"], c["delta_bars"]), (3, 5, 1))
        self.assertEqual(c["last_use_line"], 2)
        self.assertIn("本行补 5 支", bar_choice_question(p)["message"])

    def test_fixed_and_percentage_rules_can_be_higher_or_lower_than_source(self):
        for base, source, target, delta in (
            (500, 503, 505, 2), (501, 507, 509, 2), (667, 670, 675, 5),
            (1000, 1010, 1008, -2), (1050, "1060", 1061, 1), (3924, "3963.24", 3963, -1),
        ):
            with self.subTest(base=base):
                p, = build_import_plan(task(original(10, 0, source), counts=(base,)))["purchases"]
                c = p["bar_comparison"]
                self.assertEqual((c["erp_bars"], c["delta_bars"]), (target, delta))
                self.assertTrue(c["requires_choice"])
                self.assertEqual(p["bar_count"], c["source_bars"])
                self.assertIn("比原表多" if delta > 0 else "比原表少", bar_choice_question(p)["message"])

    def test_distinguishes_rounding_per_variant_from_the_actual_allowance(self):
        material = original(10, 0, 103)
        material["applies_to"] = ["0", "1", "2"]
        material["pipe"].update(cutting_length_mm=1500, pieces_per_bar=3)
        p, = build_import_plan(task(material, counts=(101, 101, 101)))["purchases"]
        c = p["bar_comparison"]
        self.assertEqual((c["pooled_base_bars"], c["split_rounding_bars"], p["base_bars"]), (101, 1, 102))
        self.assertEqual((c["source_extra_bars"], c["erp_extra_bars"]), (2, 5))
        self.assertEqual((c["allowance_delta_bars"], c["delta_bars"], c["erp_bars"]), (3, 4, 107))
        self.assertIn("逐款取整多 1 支", bar_choice_question(p)["message"])
        self.assertEqual(p["bar_count"], 103)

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
