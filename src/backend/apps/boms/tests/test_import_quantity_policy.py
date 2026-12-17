"""仅使用虚构单据。原表合计不进入只写单耗的分区。"""
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.boms.import_plan import build_import_plan
from apps.boms.import_quantity_policy import EMPTY_AMOUNTS, apply_workbook_policy, packing_size
from apps.boms.material_flow_bom import apply_line_quantities
from apps.boms.models import BomLine
from apps.procurement.group_services import bom_group_line_snapshot
from apps.procurement.packaging_requirements import _replacement_quantity
from apps.procurement.services import _source_line, _source_quantity
from apps.production_tasks.models import ProductionTaskProduct

from .test_import_plan import row, task
from .test_import_plan_drafts import DraftFixtures, directory


class PerUnitCases(SimpleTestCase):
    def test_carton_requires_real_packing_evidence_and_valid_scope(self):
        self.assertEqual(packing_size("6 PCS/CTN"), 6)
        self.assertEqual(packing_size("每箱装 6 件"), 6)
        self.assertIsNone(packing_size("6.5件/箱"))
        self.assertIsNone(packing_size("每箱装 6 件", 3))
        item = row(name="纸箱", category="包材类", applies_to=["0", "2"],
                   product_quantities={"0": 100, "2": 120}, quantity={"per_unit": "0.167"})
        plan = build_import_plan(task(item, counts=(300, 300, 1020)))
        self.assertEqual([q["code"] for q in plan["questions"]], ["PACKING_SIZE"])
        item["units_per_box"] = 6
        plan = build_import_plan(task(item, counts=(300, 300, 1020)))
        self.assertEqual(plan["questions"], [])
        self.assertEqual([(r["order_quantity"], r["units_per_box"]) for r in plan["lines"]], [(100, 6), (120, 6)])
        self.assertFalse(plan["purchases"])

    def test_zero_or_missing_not_silently_bought(self):
        for category in ("五金件", "塑料件类", "包材类"):
            for qty, reason in [({"per_unit": 2, "purchase_total": 0}, "ZERO_PURCHASE"),
                                ({"net_total": 200}, "USAGE_MISSING")]:
                plan = build_import_plan(task(row(category=category, quantity=qty)))
                self.assertIn(reason, [q["code"] for q in plan["questions"]])
                self.assertFalse(plan["purchases"])

    def test_direct_excel_source_safeguards(self):
        rows = [dict(raw_values={"Q": note}, source_row_number=i, part_name=name,
                     unit="个", unit_consumption="0.167", budget_quantity=budget)
                for i, (name, note, budget) in enumerate([("纸箱", "非外供", "520.038"),
                    ("箱贴", "外供", "0"), ("袋", "用库存", "2"), ("膜", "客供", "10"), ("带", "", "0")], 1)]
        plan = {"sections": [{"title": "包材类", "lines": rows}]}
        apply_workbook_policy(plan, SimpleNamespace(quantity=3114, packaging_method="每箱6件"))
        self.assertTrue(all(not r[f] for r in rows for f in EMPTY_AMOUNTS))
        self.assertEqual(rows[0]["raw_values"]["units_per_box"], "6")
        self.assertNotIn("purchase_required", rows[0]["raw_values"])
        self.assertTrue(all(r["raw_values"]["purchase_required"] is False for r in rows[1:4]))
        self.assertEqual(rows[4]["unit_consumption"], "")
        self.assertEqual([r["row"] for r in plan["calculation_summary"]["import_review"]], [5])


class ImportedQuantityDraftTests(DraftFixtures, APITestCase):
    def test_repacking_uses_only_products_assigned_to_this_carton(self):
        pid = self.products[0]["id"]
        ProductionTaskProduct.objects.filter(pk=pid).update(packaging_method="每箱6件")
        box = {**self.item, "category": "包材类", "units_per_box": 7,
               "quantity": {"per_unit": "0.167"}, "product_quantities": {pid: 5},
               **directory("PACKAGING", "CARTON", "纸箱", {"size": "小号"}, "个")}
        self.save(self.build(box), 400)
        self.assertFalse(BomLine.objects.exists())
        box["units_per_box"] = 6
        self.save(self.build(box))
        line = BomLine.objects.get()
        bom = line.section.bom
        snap = bom_group_line_snapshot(_source_line(bom, line.section, line, bom.product_line))
        self.assertEqual(snap["packaging_product_quantity"], "5")
        basis = dict(source_snapshot=snap, planned_purchase_quantity=0, required_quantity=Decimal(1),
                     remaining_purchase_quantity=Decimal(1))
        self.assertEqual(_replacement_quantity(basis, {pid: bom}, 5, 0), (1, [5]))

    def test_three_sections_and_carton_readback(self):
        plastic = {**self.item, "cell": "D9", "category": "塑料件类",
                   **directory("PLASTIC", "PLASTIC", "脚套", {"model": "小号"}, "个")}
        label = {**self.item, "cell": "D10", "category": "包材类", "quantity": {"per_unit": 3},
                 **directory("PACKAGING", "PACKAGING_GENERAL", "箱贴", {"specification": "小号"}, "个")}
        box = {**self.item, "cell": "D11", "category": "包材类", "units_per_box": 6,
               "quantity": {"per_unit": "0.167", "purchase_total": "1.67"},
               **directory("PACKAGING", "CARTON", "纸箱", {"size": "小号"}, "个")}
        response = self.save(self.build(self.item, plastic, label, box))
        self.assertTrue(response.data["data"]["readback_diff"]["matched"])
        lines = list(BomLine.objects.order_by("source_row_number"))
        self.assertEqual([line.unit_consumption for line in lines], ["2", "2", "3", "0.167"])
        for line in lines:
            self.assertTrue(line.purchase_required)
            self.assertTrue(all(getattr(line, key) == "" for key in EMPTY_AMOUNTS))
            line.budget_quantity = "999"
            apply_line_quantities(line, 10, require_complete=True)
            self.assertTrue(all(getattr(line, key) == "" for key in EMPTY_AMOUNTS))
        self.assertEqual([_source_quantity(line, line.section.bom)[0] for line in lines], [20, 20, 30, 2])
