from types import SimpleNamespace

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from apps.boms.import_plan import build_import_plan
from apps.boms.import_quantity_policy import apply_workbook_policy
from apps.boms.material_flow_bom import apply_line_quantities
from apps.boms.models import BomLine, BomSection
from apps.procurement.services import _source_quantity

from .test_import_plan import row, task
from .test_import_plan_drafts import DraftFixtures, directory


def fabric(**kwargs):
    return {**row(category="面料类", name="布料", unit="米", scope="ALL", purchase_cell="N10",
                  quantity={"purchase_per_unit": "0.99", "purchase_total": "21.78"}), **kwargs}


class UsageTests(SimpleTestCase):
    def test_by_variant_no_double_buy_or_rewriting_source(self):
        item = fabric(product_quantities={"0": 10, "1": 12})
        plan = build_import_plan(task(item, counts=(20, 30)))
        self.assertFalse(plan["questions"])
        self.assertEqual([r["net_total"] for r in plan["lines"]], ["9.9", "11.88"])
        self.assertEqual([r["per_unit"] for r in plan["lines"]], ["0.99", "0.99"])
        self.assertEqual([r["purchase_total"] for r in plan["purchases"]], ["21.78"])
        self.assertEqual(plan["sources"], [item])
        self.assertNotIn("per_unit", item["quantity"])

    def test_manual_review_exclusions(self):
        for exception in (dict(supply="客供"), dict(supply="库存"), dict(supply="外供"),
                          dict(has_loss=True), dict(has_net=True), dict(source_text="布料外供"),
                          dict(source_text="另列净用量"), dict(source_text="含损耗3%"),
                          dict(unit="码"), dict(unit="件"), dict(unit="?"),
                          dict(quantity={"purchase_per_unit": 0, "purchase_total": 2}),
                          dict(quantity={"purchase_per_unit": 2, "purchase_total": 0})):
            with self.subTest(exception=exception):
                plan = build_import_plan(task(fabric(**exception)))
                self.assertIsNone(plan["lines"][0]["per_unit"])
                self.assertIn("USAGE_REVIEW", [q["code"] for q in plan["questions"]])
                self.assertFalse(plan["purchases"])

    def test_independent_usage_wins_and_other_roles_excluded(self):
        explicit = fabric(quantity={"per_unit": "0.9", "purchase_per_unit": 1, "purchase_total": 200}, has_loss=True)
        plan = build_import_plan(task(explicit))
        self.assertEqual(plan["lines"][0]["net_total"], "180")
        self.assertNotIn("usage_basis", plan["lines"][0])
        for item in (fabric(role="CUT_PIECE"), fabric(category="五金件"), fabric(category="管材类")):
            self.assertIsNone(build_import_plan(task(item))["lines"][0]["per_unit"])

    def test_direct_excel_does_not_restore_unsafe_fallback(self):
        def original(note, total="10"):
            return dict(unit="米", source_row_number=12, part_name="网布", unit_consumption="1",
                        purchase_consumption="1", total_purchase_quantity=total, source_order_quantity="10",
                        raw_values={"workbook_quantity": {"unit_consumption": "1"}, "P": note})
        rows = [original(""), original("外供"), original("含损耗"), original("", "0")]
        apply_workbook_policy({"sections": [{"title": "面料类", "lines": rows}]}, SimpleNamespace(quantity=20))
        self.assertEqual([x["unit_consumption"] for x in rows], ["1", "", "", ""])
        self.assertEqual(rows[0]["total_consumption"], "10")
        for row_data in rows[1:]:
            line = BomLine(section=BomSection(section_type="FABRIC", title="面料类"), line_number=1, **row_data)
            apply_line_quantities(line, 20)
            self.assertFalse(line.total_consumption)
            with self.assertRaises(ValidationError):
                apply_line_quantities(line, 20, require_complete=True)


class PurchaseUsageDraftTests(DraftFixtures, APITestCase):
    def test_shared_meter_input_survives_real_save_readback_and_replay(self):
        self.products.append(self.new_product(2, 12))
        item = fabric(**directory("FABRIC", "AUXILIARY_GENERAL", "网布", {"specification": "标准网"}, "米"))
        self.save(self.build(dict(item, has_loss=True)), 400)
        self.assertFalse(BomLine.objects.exists())
        payload = self.build(item)
        response = self.save(payload)
        self.save(payload, 200)
        self.assertTrue(response.data["data"]["readback_diff"]["matched"])
        lines = list(BomLine.objects.order_by("section__bom__product_line__line_number"))
        self.assertEqual([(x.unit_consumption, x.total_consumption) for x in lines], [("0.99", "9.9"), ("0.99", "11.88")])
        self.assertEqual([(x.purchase_required, x.total_purchase_quantity) for x in lines], [(True, "21.78"), (False, "")])
        self.assertTrue(all(x.raw_values["import_plan"]["usage_basis"] == "purchase_per_unit" for x in lines))
        for line in lines:
            apply_line_quantities(line, line.section.bom.order_quantity, require_complete=True)
        self.assertEqual([_source_quantity(x, x.section.bom)[2] for x in lines], ["21.78", ""])
