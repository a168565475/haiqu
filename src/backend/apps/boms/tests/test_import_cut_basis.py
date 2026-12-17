"""多部位裁片按格址确认口径，不改原料采购量。"""
from copy import deepcopy

from django.test import SimpleTestCase

from ..import_plan import build_import_plan
from .test_import_plan import row, task


def part(count=2, **kwargs):
    return row("B11", name="扶手", source_text="扶手", category="裁剪明细", role="SEWN_PART", unit="个",
               quantity={"per_unit": count}, **kwargs)


def cut(pieces=2, **kwargs):
    return row("D12", name="面片", source_text="面片 18×10cm", specification="18×10cm", category="裁剪明细",
               role="CUT_PIECE", unit="片", quantity={"per_unit": pieces},
               links={"parent_part_row": 11, "fabric_source_row": 10}, **kwargs)


class ImportCutBasisTests(SimpleTestCase):
    def test_same_source_count_means_different_product_totals(self):
        for basis, per, by_part, total in (("PER_PRODUCT", "2", 1, "20"), ("PER_PART", "4", 2, "40")):
            with self.subTest(basis=basis):
                data = task(cut(cut_cell="G12", cut_basis=basis), part(), counts=(10,))
                original = deepcopy(data)
                plan = build_import_plan(data)
                self.assertEqual(plan["questions"], [])
                line = plan["lines"][0]
                self.assertEqual((line["per_unit"], line["pieces_per_part"], line["net_total"]), (per, by_part, total))
                self.assertEqual((line["cut_basis"], line["cut_cell"], line["parts_per_product"]), (basis, "G12", 2))
                self.assertIn("片/部位", line["conversions"]["per_unit"])
                self.assertEqual(plan["sources"], original["rows"])
                self.assertEqual(data, original)

    def test_missing_basis_is_not_inferred_from_divisibility(self):
        for args in ({"cut_cell": "G12"}, {"cut_basis": "UNKNOWN"}):
            plan = build_import_plan(task(cut(**args), part(), counts=(10,)))
            question, = plan["questions"]
            self.assertEqual((question["code"], question["cell"]), ("CUT_BASIS", args.get("cut_cell", "D12")))
            self.assertIn("20 片", question["message"])
            self.assertIn("40 片", question["message"])
            self.assertIsNone(plan["lines"][0]["per_unit"])
            self.assertIsNone(plan["lines"][0]["net_total"])

    def test_fabric_meters_must_not_become_a_piece_count(self):
        item = dict(cut(2, cut_basis="PER_PART"), unit="米")
        plan = build_import_plan(task(item, part(), counts=(10,)))
        self.assertEqual(plan["questions"][0]["code"], "CUT_BASIS")
        self.assertIn("米数", plan["questions"][0]["message"])
        self.assertIsNone(plan["lines"][0]["net_total"])

    def test_no_even_split_or_guess_for_unresolved_parents(self):
        cases = [(cut(1, cut_basis="PER_PRODUCT"), part()), (cut(1, cut_cell="G12"), part()),
                 (cut(cut_basis="PER_PART"), part("1.5")), (cut(cut_basis="PER_PART"), part(sheet="其他")),
                 (cut(cut_basis="PER_PART"), part(), part(item_key="另一部位"))]
        for rows in cases:
            with self.subTest(rows=rows):
                plan = build_import_plan(task(*rows))
                self.assertIn("CUT_BASIS", [q["code"] for q in plan["questions"]])
                self.assertIsNone(plan["lines"][0]["net_total"])

    def test_one_part_and_legacy_normalized_rows_still_work(self):
        for rows in ((cut(4, cut_basis="UNKNOWN"), part(1)), (cut(4), part())):
            plan = build_import_plan(task(*rows, counts=(10,)))
            self.assertEqual(plan["questions"], [])
            self.assertEqual(plan["lines"][0]["net_total"], "40")

    def test_part_counts_are_product_specific_and_conflicting_total_is_not_overwritten(self):
        data = task(cut(cut_basis="PER_PART", scope="ALL"), part(1, applies_to=["0"]),
                    part(2, applies_to=["1"]), counts=(3, 5))
        data["rows"][0]["quantity"]["net_total"] = 26
        plan = build_import_plan(data)
        self.assertEqual(plan["questions"], [])
        self.assertEqual([r["net_total"] for r in plan["lines"] if r["role"] == "CUT_PIECE"], ["6", "20"])
        data["rows"][0]["quantity"]["net_total"] = 16
        plan = build_import_plan(data)
        self.assertEqual(plan["questions"][0]["code"], "USAGE_CONFLICT")
        self.assertIsNone(plan["lines"][0]["net_total"])

    def test_each_piece_has_its_own_basis_without_multiplying_fabric_meters(self):
        fabric = row("H10", name="网布", category="面料类", unit="米", purchase_cell="N10",
                     quantity={"per_unit": "0.2", "purchase_total": 2})
        cover = cut(4, cut_cell="G12", cut_basis="PER_PRODUCT")
        lining = dict(cut(4, cut_cell="G13", cut_basis="PER_PART"), cell="D13")
        plan = build_import_plan(task(cover, lining, part(), fabric, counts=(10,)))
        self.assertEqual(plan["questions"], [])
        self.assertEqual([r["net_total"] for r in plan["lines"][:2]], ["40", "80"])
        self.assertEqual([r["pieces_per_part"] for r in plan["lines"][:2]], [2, 4])
        purchase, = plan["purchases"]
        self.assertEqual((purchase["cell"], purchase["purchase_total"]), ("N10", "2"))
