"""数量回归只使用虚构数据，实际预测不得按答案分类清洗。"""
import unittest
from copy import deepcopy

from .quantity_eval import compare, detail, from_purchase, project, scoring
from .test_eval import guess, standard


class QuantityEvaluationTests(unittest.TestCase):
    def test_unit_sections_keep_per_unit_only_and_reject_extra_zero(self):
        for category in ("五金件", "塑料件类", "包材类", "包装材料"):
            with self.subTest(category=category):
                row = standard(category=category, quantity={"per_unit": 2, "net_total": 20})
                source = guess(row, quantity={"per_unit": 2, "purchase_total": 0})
                saved = deepcopy((row, source))
                results = compare([row], [source])
                self.assertEqual(results["仅换评分口径"]["整行"]["不符"], 1)
                self.assertEqual(results["三类只填单耗"]["整行"]["正确"], 1)
                self.assertEqual((row, source), saved)

    def test_missing_per_unit_and_wrong_category_cannot_borrow_answers(self):
        row = standard(category="五金件", quantity={"per_unit": 2})
        wrong = guess(row, category="辅料类", quantity={"per_unit": 2, "purchase_total": 40})
        self.assertEqual(compare([row], [wrong])["三类只填单耗"]["整行"]["不符"], 1)
        self.assertEqual(project(wrong), wrong)
        self.assertEqual(project(guess(row, role="CUT_PIECE", quantity=wrong["quantity"]))["quantity"], wrong["quantity"])
        for key, expected in (("quantity.purchase_total", "正确"), ("quantity.per_unit", "预测待核"),
                              ("quantity", "预测待核")):
            predicted = project(guess(row, unknown_fields=[key]))
            self.assertEqual(next(detail([row], [predicted], new_rule=True))["整行"], expected)

    def test_blank_rate_never_scores_as_zero_and_keeps_fixed_scope(self):
        a = standard(category="塑料件", quantity={"purchase_total": 0})
        b = standard(2, category="塑料件", quantity={"purchase_total": 0})
        c = standard(3, category="塑料件", quantity={"per_unit": 0})
        stats = compare([a, b, c], [guess(a), guess(b, source_row=4), guess(c, quantity={})])["三类只填单耗"]
        self.assertEqual(stats["原范围无可比值"], {"正确": 1, "漏行": 1, "额外行": 1})
        self.assertEqual(stats["原范围保守计分"]["分母"], 4)
        self.assertEqual(stats["原范围保守计分"]["分子"], 0)
        self.assertEqual(stats["整行"]["不符"], 1)
        self.assertEqual(stats["整行"]["分母"], 1)


class PurchaseUsageTests(unittest.TestCase):
    def setUp(self):
        self.row = guess(standard(unit="米", quantity={"purchase_per_unit": "0.3", "purchase_total": 6}))
        self.header = ("",) * 10 + ("单位", "单采购量", "订单量", "总采购量")
        self.data = ("",) * 10 + ("M", 0.3, 20, 6)
        self.note = "所有材料按生产单要求采购"

    def test_conditional_sheet_instruction_and_strict_mode(self):
        source = self.header, self.data, self.note
        original = deepcopy(self.row)
        result, _ = from_purchase(self.row, source, accept_c6=False)
        self.assertEqual(result, original)
        result, reason = from_purchase(self.row, source, accept_c6=True)
        self.assertEqual(reason, "带出")
        self.assertEqual(scoring.numeric(result["quantity"]["per_unit"]), scoring.numeric("0.3"))
        self.assertEqual(scoring.numeric(result["quantity"]["net_total"]), 6)
        self.assertEqual(self.row, original)

    def test_no_inference_for_untrusted_scope_or_units(self):
        for override in [{"supply": "外供"}, {"source_text": "外供"}, {"source_text": "含损耗 5%"},
                         {"unit": "个"}, {"unknown_fields": ["unit"]}, {"unknown_fields": ["category"]},
                         {"unknown_fields": ["task"]}, {"variant_quantity": 30}, {"variant": None}]:
            row = {**self.row, **override}
            result, reason = from_purchase(row, (self.header, self.data, self.note), accept_c6=True)
            self.assertNotEqual(reason, "带出", override)
            self.assertIs(result, row)

    def test_raw_cache_and_alternative_total_column(self):
        for header, data, can_fill in [
            (self.header[:-1] + ("", "总采购量"), self.data[:-1] + (None, 6), True),
            (self.header[:-1] + ("预算量",), self.data, False),
            (self.header, self.data[:-1] + (5,), False),
            (self.header, self.data[:-2] + (10, 6), False),
        ]:
            _, reason = from_purchase(self.row, (header, data, self.note), accept_c6=True)
            self.assertEqual(reason == "带出", can_fill)
