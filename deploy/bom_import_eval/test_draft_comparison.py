from unittest import TestCase

from .draft_comparison import compare, group_verified, measure


class DraftComparisonTests(TestCase):
    def test_missing_is_not_zero(self):
        self.assertEqual(measure("0", "", True), "草稿缺值")
        self.assertEqual(measure("", 0, True), "仅草稿有值")
        self.assertEqual(measure("1.230", "1.23", True), "相同")
        self.assertEqual(measure("1", "1", False), "单位待核")
        self.assertEqual(measure("2", "2.01", True), "数值不同")

    def test_unit_only_and_incomplete_selection(self):
        row = {"section__title": "包材类", "unit": "PCS", "unit_consumption": "2", "material_catalog_id": "A",
               "total_consumption": "100"}
        draft = {"unit": "个", "unit_consumption": "2.0"}
        a, b, c = ("X", 1), ("X", 2), ("X", 3)
        result = compare({a: row, b: row}, {b: draft, c: draft}, {a: b})
        self.assertEqual(result["counts"]["catalog"], {"未选": 1, "未对齐": 1})
        self.assertEqual(result["counts"]["unit_consumption"]["相同"], 1)
        self.assertEqual(result["counts"]["total_consumption"]["按单耗口径不评分"], 2)
        self.assertEqual(result["extra"], [c])

    def test_no_double_credit_or_cross_task(self):
        a, b, c = ("X", 1), ("X", 2), ("Y", 1)
        with self.assertRaises(ValueError):
            compare({a: {}, b: {}}, {b: {}}, {a: b, b: b})
        with self.assertRaises(ValueError):
            compare({a: {}}, {c: {}}, {a: c})

    def test_manual_group_requires_distinct_cells_and_complete_counts(self):
        row = {"section__bom__production_task__task_number": "X", "section__title": "面料类",
               "part_name": "布料", "material_catalog_id": None, "purchase_required": True,
               "material": "", "unit": "米", "source_cell": "H1", "unit_consumption": "0.21",
               "total_consumption": "21", "purchase_consumption": "", "total_purchase_quantity": ""}
        second = dict(row, source_cell="H2", unit_consumption="0.03", total_consumption="3")
        combined = group_verified([row, second])
        self.assertEqual(combined["unit_consumption"], "0.24")
        self.assertEqual(combined["total_consumption"], "24")
        self.assertEqual(combined["purchase_consumption"], "")
        for change in ({"unit": "片"}, {"source_cell": "H1"}, {"total_consumption": ""},
                       {"material_catalog_id": "A"}, {"material": "PE"}):
            with self.assertRaises(ValueError):
                group_verified([row, dict(second, **change)])
