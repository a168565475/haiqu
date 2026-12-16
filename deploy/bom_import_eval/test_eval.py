"""只使用虚构行和规则条件，不读业务原件，不建文件、目录或数据库。"""
import unittest
from pathlib import Path
from unittest.mock import patch

from . import check_bom, plan_eval, run
from .bom_rule_eval import load_rules, verdict
from .score_stage5 import FIELDS, REASONS, canonical, score


def standard(number=1, *, role="MATERIAL", slot="A01", variant="青色", **changes):
    fields = dict.fromkeys(FIELDS)
    fields.update(category="辅料类", name="测试件", unit="个")
    fields.update(changes)
    return dict(case="A", task="T", sheet="S", variant=variant, bom=slot,
                source_row=number, role=role, fields=fields)


def guess(row, **changes):
    result = {k: v for k, v in row.items() if k not in ("bom", "fields")}
    return {**result, **row["fields"], "cell": "D" + str(row["source_row"]), **changes}


class ScoringTests(unittest.TestCase):
    def test_shared_row_does_not_expand_and_other_causes_stay_separate(self):
        first = standard()
        gold = [first, standard(slot="A02", variant="白色"), standard(2), standard(3)]
        result = score(gold, [guess(first, variant=None, applies_to=["青色", "白色"]),
                              guess(gold[2], task="U"), guess(gold[3], role="SEWN_PART")])
        self.assertEqual(result["漏行分类"], dict(zip(REASONS, [2, 1, 1])))
        self.assertEqual(result["行数"], {"漏行": 4, "匹配": 0, "额外行": 3})
        self.assertEqual(result["字段"]["品名"]["分母"], 7)

    def test_variant_match_is_unique_and_does_not_guess_by_content(self):
        row = standard(variant="黄秀#7号\n青色")
        self.assertEqual(score([row], [guess(row, variant="⻘")])["行数"]["匹配"], 1)
        other = standard(slot="A02", variant="黄秀#8号青色", name="另一件")
        self.assertEqual(score([row, other], [guess(row, variant="青")])["行数"]["匹配"], 0)
        row = standard(variant="STYLE RED / 红色")
        self.assertEqual(score([row], [guess(row, variant="red")])["行数"]["匹配"], 1)

    def test_same_row_two_pieces_keep_order(self):
        rows = [standard(role="CUT_PIECE", name=n) for n in ("前片", "后片")]
        result = score(rows, [guess(r) for r in reversed(rows)])
        self.assertEqual(result["行数"]["匹配"], 2)
        self.assertEqual(result["字段"]["品名"]["不符"], 2)

    def test_zero_blank_unknown_and_unrecovered_are_distinct(self):
        row = standard(quantity={"per_unit": 1, "purchase_total": 0})
        del row["fields"]["color"]
        fields = score([row], [guess(row, quantity={"per_unit": 1, "purchase_total": None})])["字段"]
        self.assertEqual(fields["数量"]["不符"], 1)
        self.assertEqual(fields["规格"]["分母"], 0)
        self.assertEqual(fields["颜色"]["标准缺失"], 1)
        fields = score([row], [guess(row, unknown_fields=["quantity.per_unit"])])["字段"]
        self.assertEqual(fields["数量"]["预测待核"], 1)
        self.assertEqual(fields["数量"]["分子"], 0)
        self.assertEqual(score([row], [guess(row)])["字段"]["数量"]["分子"], 1)

    def test_references_require_same_variant_and_role(self):
        fabric = standard()
        part = standard(2, role="SEWN_PART")
        cut = standard(3, role="CUT_PIECE", links={"fabric_source_row": 1, "parent_part_row": 2})
        other = standard(slot="A02", variant="白色")
        rows = [fabric, part, cut, other]
        self.assertEqual(score(rows, [guess(x) for x in rows])["字段"]["裁片关联"]["分子"], 1)
        result = score(rows, [guess(x) for x in rows[1:]])
        self.assertEqual(result["字段"]["裁片关联"]["不符"], 1)

    def test_normalization_preserves_material_and_units(self):
        self.assertEqual(canonical("width", "120cm"), canonical("width", "1.2"))
        self.assertEqual(canonical("specification", "φ6 x 8 mm"), canonical("specification", "Φ6*8mm"))
        self.assertNotEqual(canonical("specification", "6*8mm"), canonical("specification", "6*8"))
        self.assertNotEqual(canonical("unit", "支"), canonical("unit", "米"))
        self.assertEqual(canonical("unit", "PCS"), canonical("unit", "个"))

    def test_input_integrity_and_invalid_rows(self):
        with patch.object(Path, "read_bytes", return_value=b"changed"):
            with self.assertRaisesRegex(run.InputError, "SHA-256"):
                run.read_bytes(Path("fixture"), "A", "0" * 64)
        for change in ({"source_row": True}, {"quantity": 12}, {"links": []}, {"task": ""}):
            with self.assertRaises(run.InputError):
                list(run.prediction_rows({"case": "X", "rows": [guess(standard(), **change)]}, "X", "A"))


class PlanReplayTests(unittest.TestCase):
    def test_variant_quantity_evidence_must_agree_and_blank_variant_alone_is_not_shared(self):
        a = guess(standard(), quantity={"per_unit": 2, "net_total": 60})
        b = guess(standard(2), quantity={"per_unit": 1, "net_total": 30})
        self.assertFalse(plan_eval.product_counts([a]))
        self.assertEqual(plan_eval.product_counts([a, b]), {"青色": 30})
        b["quantity"]["net_total"] = 31
        self.assertFalse(plan_eval.product_counts([a, b]))
        row = guess(standard(), variant=None, quantity={"per_unit": 1, "net_total": 60})
        counts = {"青色": 30, "白色": 30}
        self.assertFalse(plan_eval.scope_for(row, counts, {}))
        row["attributes"] = {"applicable_order_units": 60}
        self.assertEqual(plan_eval.scope_for(row, counts, {}), counts)
        row["unknown_fields"] = ["适用性"]
        self.assertFalse(plan_eval.scope_for(row, counts, {}))

    def test_specific_carton_scope_requires_matching_task_page_counts(self):
        counts = {"青色": 30, "白色": 50}
        source = {"order_total": 80, "products": [
            {"source_cell": "D1", "product_quantity": 20, "pcs_per_carton": 2},
            {"source_cell": "D2", "product_quantity": 10, "pcs_per_carton": 1},
            {"source_cell": "D3", "product_quantity": 50, "pcs_per_carton": 1}]}
        evidence = [{"variant": "青色", "evidence": {"product_color_source": ["S!D1", "S!D2"]}},
                    {"variant": "白色", "evidence": {"product_color_source": ["S!D3"], "task_summary": source}}]
        packages = plan_eval.package_counts(evidence, counts)
        row = {"attributes": {"items_per_carton": 1}, "evidence": {"scope": "整单或指定包装", "order_quantity": 60}}
        self.assertEqual(plan_eval.scope_for(row, counts, packages), {"青色": 10, "白色": 50})
        row["evidence"]["order_quantity"] = 61
        self.assertFalse(plan_eval.scope_for(row, counts, packages))

    def test_usage_diagnostics_do_not_change_composite_scoring(self):
        a = standard(quantity={"per_unit": 1, "net_total": 20, "purchase_total": 22})
        b = standard(slot="A02", variant="白色", quantity={"per_unit": 1, "net_total": 30})
        original = [guess(a, variant=None)]
        candidates = [guess(a, quantity={"per_unit": 1, "net_total": 20, "purchase_total": "UNKNOWN"}),
                      guess(b, quantity={"per_unit": 1, "net_total": 29})]
        stats = run.new_usage_matches([a, b], original, candidates)
        self.assertEqual(stats, {"新增匹配": 2, "原匹配丢失": 0, "单耗相符/有标准值": "2/2", "总耗相符/有标准值": "1/2"})
        self.assertEqual(score([a, b], candidates)["字段"]["数量"]["分子"], 0)


class RuleTests(unittest.TestCase):
    def test_zero_and_unknown_conditions(self):
        rules = load_rules(check_bom.RULES)
        self.assertEqual(len(rules), 22)
        source = dict(quantity=0, quantity_scope="单件", value_origin="explicit")
        draft = dict(quantity_scope="单件")
        for value, expected in [({}, "资料不足"), ({"quantity": None}, "违规"), ({"quantity": "0"}, "通过")]:
            ctx = {"source": source, "draft": {**draft, **value}}
            self.assertEqual(verdict(rules["R07"], ctx), expected)
        self.assertEqual(verdict(rules["R15"], {"draft": {"supply": "客供", "purchase_required": 0}}), "违规")

    def test_completeness_without_external_scripts(self):
        item = {"bom": "A", "line_id": "1", "source": {"note": "外供"},
                "live": {"category": "五金件", "role": "MATERIAL", "purchase_required": True}}
        result = check_bom.run_checks({"bills": {"A": {"task": "T"}}, "items": [item]})
        self.assertEqual(result["各规则"]["R15"]["违规"], 1)
        self.assertEqual(result["各规则"]["R20"]["违规"], 1)
        self.assertEqual(result["各规则"]["R16"]["资料不足"], 1)
        self.assertEqual(result["退出码"], 1)
        with self.assertRaises(ValueError):
            check_bom.run_checks({"bills": {"A": {"task": "T"}}, "items": [item, item]})

    def test_all_rules_must_be_accounted_for(self):
        # 一组虚构条件，包含明确不适用的规则。少一条证据不能输出通过。
        ctx = {
            "source": {"role": "MATERIAL", "name": "塑粉", "use": "粉料", "value_origin": "derived",
                       "unit": "箱", "size_form": "无"},
            "group": {"role": "无"},
            "draft": {"edit_partition": "辅料类", "remark": "", "supply": "自购", "filled": True,
                      "matches_task": True, "same_catalog": True, "contains_material": True, "bound": True,
                      "attributes_ok": True, "unit_selected": True, "fabric": True, "parent": True,
                      "same_product": True, "bom": 3, "task": 3},
        }
        contexts = [{"rule": f"R{i:02}", "context": ctx} for i in range(1, 23)]
        self.assertEqual(check_bom.run_checks({"contexts": contexts})["退出码"], 0)
        self.assertEqual(check_bom.run_checks({"contexts": contexts[:-1]})["退出码"], 1)
        self.assertEqual(check_bom.run_checks({})["退出码"], 1)


if __name__ == "__main__":
    unittest.main()
