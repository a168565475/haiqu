"""P6 评分的虚构用例。不读业务原件，不创建目录、文件或数据库。"""
import copy
import unittest
from datetime import date
from types import SimpleNamespace

from . import blind


def material(case, sheet=2, variant="7", index=7, row=3):
    fields = {"category": "五金件", "name": "样件甲", "unit": "个", "specification": None,
              "width": None, "color": None, "links": dict.fromkeys(blind.PARTS["links"]),
              "quantity": {"per_unit": "2", "net_total": "20", "purchase_total": "0", "purchase_per_unit": None}}
    base = {"case": case, "sheet": sheet, "task": str(sheet), "variant": variant,
            "source_row": row, "role": "MATERIAL"}
    actual = dict(base, fields=fields, index=index, reason=None, bom=f"{case}/{sheet}/{variant}")
    prediction = dict(base, cell=f"D{row}", questions={}, **copy.deepcopy(fields))
    return actual, prediction


def cell(value):
    return SimpleNamespace(value=value, data_type="s")


class TestBlind(unittest.TestCase):
    def setUp(self):
        self.gold, self.guesses = [list(v) for v in zip(*(material(c) for c in blind.CASES))]

    def report(self, accepted=()):
        return blind.evaluate(self.gold, self.guesses, set(accepted))

    def test_independent_totals_and_gates(self):
        report = self.report()
        self.assertTrue(report["三份分别达到门槛"])
        self.assertEqual(report["合计"]["字段"]["数量"]["分子"], 3)
        self.assertEqual(report["合计"]["字段"]["颜色"]["分母"], 0)
        self.assertIsNone(report["合计"]["字段"]["颜色"]["准确率"])

    def test_threshold_before_rounding_and_nonempty(self):
        counts = {"字段": {k: {"分子": n, "分母": 100} for k, n in blind.LIMITS.items()}}
        self.assertTrue(blind.thresholds(counts))
        counts["字段"]["单位"] = {"分子": 94999, "分母": 100000}
        self.assertFalse(blind.thresholds(counts))
        counts["字段"]["单位"] = {"分子": 0, "分母": 0}
        self.assertFalse(blind.thresholds(counts))

    def test_wrong_variant_is_missing_and_extra_even_if_only_one_expected(self):
        self.guesses[0]["variant"] = "8"
        result = self.report()["逐表"]["F"]
        self.assertEqual(result["行数"], {"匹配": 0, "额外行": 1, "漏行": 1})
        self.assertEqual(result["字段"]["品名"]["分母"], 2)

    def test_two_materials_and_duplicate_not_deduplicated(self):
        self.guesses.append(copy.deepcopy(self.guesses[0]))
        self.assertEqual(self.report()["逐表"]["F"]["行数"]["额外行"], 1)
        self.assertFalse(self.report()["三份分别达到门槛"])

    def test_zero_is_not_blank_and_composite_is_one_question(self):
        self.guesses[1]["quantity"]["purchase_total"] = None
        whole = self.report()
        self.assertEqual(whole["合计"]["字段"]["数量"]["分子"], 2)
        self.assertFalse(whole["逐表"]["G"]["四项达到门槛"])

    def test_guesses_and_unsupported_questions_not_credited(self):
        self.gold[0]["fields"]["name"] = blind.ASK
        self.guesses[0]["questions"]["name"] = "第2页 D3 · 是哪种牌号？"
        self.assertEqual(blind.question_items(self.gold, self.guesses), {})
        self.assertEqual(self.report()["逐表"]["F"]["字段"]["品名"]["分子"], 0)
        self.guesses[0]["name"] = None
        for text in ["待核", "第2页 D4 · 是哪种牌号？"]:
            self.guesses[0]["questions"]["name"] = text
            self.assertFalse(blind.question_items(self.gold, self.guesses))

    def test_question_needs_signed_specific_verdict_bound_to_inputs(self):
        self.gold[1]["fields"]["quantity"]["per_unit"] = blind.ASK
        self.gold[1]["reason"] = "只有整批预算"
        self.guesses[1]["quantity"]["per_unit"] = None
        self.guesses[1]["questions"]["per_unit"] = "第2页 D3 · 请确认制造单耗是多少？"
        items = blind.question_items(self.gold, self.guesses)
        self.assertEqual(set(items), {"G.7.per_unit"})
        binding = {"标准答案": "a", "预测": "b"}
        with self.assertRaises(blind.Pending):
            blind.adjudicate(items, None, binding)
        review = {"指纹": binding, "复核人": "样例甲", "日期": "2020-01-02", "问项": copy.deepcopy(items)}
        answer = review["问项"]["G.7.per_unit"]
        answer["裁定"] = "问错"
        self.assertFalse(self.report(blind.adjudicate(items, review, binding))["三份分别达到门槛"])
        answer["裁定"] = "问对"
        accepted = blind.adjudicate(items, review, binding)
        self.assertTrue(self.report(accepted)["三份分别达到门槛"])
        self.guesses[1]["quantity"]["net_total"] = "21"
        self.assertFalse(self.report(accepted)["三份分别达到门槛"])
        with self.assertRaises(blind.InputError):
            blind.adjudicate(items, review, {"标准答案": "other"})
        answer["封存问题"] = "重新写过的问题"
        with self.assertRaises(blind.InputError):
            blind.adjudicate(items, review, binding)

    def test_only_predeclared_alternative_can_be_excluded(self):
        _, alt = material("H", sheet=4)
        pack = {"rows": [*self.guesses, alt], "cases": {
            "H": {"pages": [{"sheet": 4, "scope": "待经办人选择"}]}}}
        rows = blind.selected_predictions(pack, {("F", 2), ("G", 2)})
        self.assertEqual(rows, self.guesses)
        self.assertEqual(len(blind.selected_predictions(pack, {("H", 4)})), 4)

    def test_signatures_and_formulas(self):
        self.assertTrue(blind.signed("示例", date.today()))
        self.assertFalse(blind.signed(" ", date.today()))
        self.assertFalse(blind.signed("示例", "2020-02-30"))
        self.assertFalse(blind.signed("示例", "2999-12-31"))
        with self.assertRaises(blind.InputError):
            blind.plain([SimpleNamespace(value="=1", data_type="f")], "例")
        self.assertEqual(blind.plain([cell(" "), cell(0)], "例"), [None, 0])

    def test_task_family(self):
        self.assertEqual(blind.task_family("HT00001"), blind.task_family("ht-00001-2"))
        self.assertNotEqual(blind.task_family("HT00002"), blind.task_family("HT00001-1"))
        with self.assertRaises(blind.InputError):
            blind.task_family("HT00001 见另一张表")

    def test_incomplete_quantity_and_cut_links(self):
        fields = ["面料类", "样件", None, None, None, "米"] + [None] * 6
        with self.assertRaises(blind.Pending):
            blind.fields_from(fields, "MATERIAL", "例")
        fields[6] = 0
        self.assertEqual(blind.fields_from(fields, "MATERIAL", "例")["quantity"]["per_unit"], 0)
        with self.assertRaises(blind.Pending):
            blind.fields_from(fields, "CUT_PIECE", "例")
        fields[7] = -1
        with self.assertRaises(blind.InputError):
            blind.fields_from(fields, "MATERIAL", "例")


if __name__ == "__main__":
    unittest.main()
