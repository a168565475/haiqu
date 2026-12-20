"""纯规则与匿名计划用例。禁止访问数据库，真实权限及目录另做只读验收。"""
import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

from django.test import SimpleTestCase
from django.urls import resolve
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.boms.import_plan.check_serializers import ImportPlanCheckRequestSerializer
from apps.boms.import_plan.checks import FAIL, PASS, RULES, SKIP, UNKNOWN, check_observations, check_one
from apps.boms.import_plan.plan_evidence import check_import_plan

from .test_import_plan import row, task


# 每条规则均给出适用且合规的证据，再只改一个实际字段制造违规。
CASES = {
    "R01": ({"source": {"role": "MATERIAL", "use": "粉料", "name": "塑粉"},
             "draft": {"edit_partition": "辅料类"}}, "draft.edit_partition", "包材类"),
    "R02": ({"source": {"role": "MATERIAL", "name": "喷胶棉"},
             "draft": {"edit_partition": "辅料类"}}, "draft.edit_partition", "面料类"),
    "R03": ({"source": {"role": "MATERIAL", "use": "面料来源", "material_text": "网布"},
             "draft": {"edit_partition": "面料类"}}, "draft.edit_partition", "辅料类"),
    "R04": ({"source": {"role": "MATERIAL", "use": "成品包装防护", "material_text": "珍珠棉"},
             "draft": {"edit_partition": "包材类"}}, "draft.edit_partition", "面料类"),
    "R05": ({"source": {"explicit_roll_width": ["1.5米"]},
             "draft": {"role": "MATERIAL", "edit_partition": "面料类", "specification": "150D"}},
            "draft.specification", "150D 1.5米"),
    "R06": ({"draft": {"remark": "内面朝上"}}, "draft.remark", "内面 Sheet 1 第 5 行"),
    "R07": ({"source": {"value_origin": "explicit", "quantity": 0, "quantity_scope": "单耗"},
             "draft": {"quantity_scope": "单耗", "quantity": "0.000"}}, "draft.quantity", None),
    "R08": ({"group": {"role": "面料采购", "purchase_owner_count": 1, "child_purchase_count": 0,
                       "source_purchase": "10", "saved_purchase": "10.00"}}, "group.purchase_owner_count", 2),
    "R09": ({"source": {"unit": "码", "nonempty_quantities": {"per_unit": 2}}, "draft": {"unit": "米"},
             "conversion": {"factor": "0.9144", "prompt_shown": True, "presented_quantities": {"per_unit": "1.83"}}},
            "conversion.presented_quantities", {"per_unit": "1.82"}),
    "R10": ({"source": {"use": "面料来源", "coating": "PE"}, "draft": {"finish": "pe 涂层"}}, "draft.finish", "PET"),
    "R11": ({"source": {"use": "面料来源", "coating": "PE", "base_status": "未写"},
             "draft": {"material": " "}}, "draft.material", "涤纶"),
    "R12": ({"source": {"size_form": "单片明确两端宽", "length": 18, "widths": [9, 10], "unit": "厘米",
                        "original_size_text": "18×9/10厘米"}, "draft": {"size": "18×10cm"},
             "evidence": {"original_size_text": "18×9/10厘米"}}, "draft.size", "18×9cm"),
    "R13": ({"draft": {"edit_partition": "管材类", "unit_weight": "0.20"},
             "measure": {"status": "可靠", "same_object_value": "0.2"}}, "draft.unit_weight", "0.21"),
    "R14": ({"draft": {"edit_partition": "管材类", "unit_weight": "1.02"}, "measure": {"status": "无可靠实测"},
             "formula": {"applicable": True, "erp_result": "1.0200"}}, "formula.applicable", False),
    "R15": ({"draft": {"supply": "客户供料", "purchase_required": False}}, "draft.purchase_required", True),
    "R16": ({"draft": {"filled": True}}, "draft.filled", False),
    "R17": ({"draft": {"filled": True, "matches_task": True}}, "draft.matches_task", False),
    "R18": ({"draft": {"same_catalog": True, "contains_material": True}}, "draft.contains_material", False),
    "R19": ({"draft": {"filled": True}}, "draft.filled", False),
    "R20": ({"draft": {"bound": True, "unit_selected": True, "attributes_ok": True}}, "draft.unit_selected", False),
    "R21": ({"draft": {"fabric": True, "parent": True}}, "draft.fabric", False),
    "R22": ({"draft": {"same_product": True, "bom": "20", "task": 20}}, "draft.bom", 21),
}


class HardRuleTests(SimpleTestCase):
    def test_each_rule_pass_violation_and_missing(self):
        self.assertEqual(set(CASES), set(RULES))
        self.assertEqual(len(CASES), 22)
        for code, (valid, path, wrong) in CASES.items():
            with self.subTest(rule=code):
                item = check_one(code, {"sheet": "明细", "cell": "D5"}, valid)
                self.assertEqual((item["rule"], item["cell"], item["status"]), (code, "D5", PASS))
                self.assertIn("actual", item)
                self.assertIn("expected", item)
                changed = deepcopy(valid)
                group, field = path.split(".")
                changed[group][field] = wrong
                self.assertEqual(check_one(code, {}, changed)["status"], FAIL)
                self.assertEqual(check_one(code, {}, {})["status"], UNKNOWN)
                self.assertEqual(check_one(code, {}, dict(valid, _unknown="待核"))["status"], UNKNOWN)

    def test_false_is_not_zero_and_unrelated_evidence_does_not_apply(self):
        case = deepcopy(CASES["R07"][0])
        case["draft"]["quantity"] = False
        self.assertEqual(check_one("R07", {}, case)["status"], FAIL)
        case["draft"]["quantity_scope"] = "总耗"
        self.assertEqual(check_one("R07", {}, case)["status"], SKIP)
        self.assertEqual(check_one("R04", {}, {"source": {"role": "CUT_PIECE"}})["status"], SKIP)

    def test_exit_codes_do_not_return_partial_success(self):
        ok = ("R16", {}, CASES["R16"][0], "")
        self.assertEqual(check_observations([ok])["exit_code"], 0)
        self.assertEqual(check_observations([ok], [{"code": "待核"}])["exit_code"], 1)
        self.assertEqual(check_observations([])["exit_code"], 1)
        mixed = check_observations([ok, ("R16", {}, {}, ""), ("R16", {}, {"draft": {"filled": False}}, "")])
        self.assertEqual(mixed["counts"], {PASS: 1, FAIL: 1, UNKNOWN: 1, SKIP: 0})
        error = check_observations([ok, ("R99", {}, {}, "")])
        self.assertEqual((error["exit_code"], error["items"]), (2, []))


class ImportPlanCheckTests(SimpleTestCase):
    def setUp(self):
        self.pid, self.cid, self.mid, self.uid = [str(uuid4()) for _ in range(4)]
        self.catalogs = {self.mid: SimpleNamespace(category_key="HARDWARE", template_key="HARDWARE",
                                                  updated_at=timezone.now())}
        self.units = {(self.mid, self.uid): "件"}
        self.live = {self.pid: SimpleNamespace(pk=self.pid, line_number=1, quantity=2, material_snapshot="钢", product_catalog=(
            SimpleNamespace(pk=self.cid, archived_at=None, materials=["钢"])))}
        self.product = {"id": self.pid, "quantity": 2, "material": "钢", "product_catalog_id": self.cid}
        self.material = row(material_catalog_id=self.mid, material_selection={
            "unit_id": self.uid, "attributes": {"specification": "小号"}}, quantity={"per_unit": 1, "purchase_total": 2})

    def run_plan(self, *rows, products=None):
        data = task(*rows, products=products or [self.product])
        request = ImportPlanCheckRequestSerializer(data={"production_task_id": str(uuid4()), "extraction": data})
        request.is_valid(raise_exception=True)
        result = check_import_plan(request.validated_data["extraction"], data["rows"], self.live, self.catalogs, self.units)
        self.assertNotEqual(result["exit_code"], 2, result.get("error"))
        json.dumps(result)
        self.result = result
        return result

    def statuses(self, code):
        return [i["status"] for i in self.result["items"] if i["rule"] == code]

    def test_check_route_and_reject_client_verdict_or_invalid_cell(self):
        self.assertEqual(resolve("/api/v1/boms/import-plans/check/").url_name, "bom-check-import-plan")
        for patch in ({"status": PASS}, {"contexts": []}, {"cell": "XFE3"}, {"quantity": {"per_unit": False}},
                      {"links": {"parent_part_row": -1}}, {"material_selection": {"attributes_ok": True}}):
            with self.subTest(field=list(patch)), self.assertRaises(ValidationError):
                self.run_plan(dict(self.material, **patch))

    def test_plan_is_rebuilt_and_checked_against_task_and_catalog(self):
        self.assertEqual(self.run_plan(self.material)["exit_code"], 0)
        self.product.update(quantity=3, material="木", product_catalog_id=str(uuid4()))
        self.material["material_selection"]["unit_id"] = str(uuid4())
        self.assertEqual(self.run_plan(self.material)["exit_code"], 1)
        for code in ("R17", "R18", "R20", "R22"):
            self.assertEqual(self.statuses(code), [FAIL])
        del self.product["material"]
        self.run_plan(self.material)
        self.assertEqual(self.statuses("R17"), [UNKNOWN])

    def test_questions_and_absent_material_never_clear_check(self):
        result = self.run_plan(dict(self.material, scope="UNKNOWN"))
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual({q["code"] for q in result["questions"]}, {"SCOPE_UNKNOWN", "NO_MATERIAL"})
        self.assertEqual(self.run_plan(dict(self.material, supply="待核"))["exit_code"], 1)

    def test_source_supply_overrides_erroneous_self_purchase_and_zero_is_kept(self):
        self.run_plan(dict(self.material, source_text="配件外供"))
        self.assertEqual(self.statuses("R15"), [FAIL])
        self.run_plan(dict(self.material, source_text="配件外供", supply="待核"))
        self.assertEqual(self.statuses("R15"), [UNKNOWN])
        self.run_plan(dict(self.material, source_text="客供样品", quantity={"per_unit": 0, "purchase_total": 0}))
        self.assertEqual(self.statuses("R15"), [SKIP])
        self.assertEqual(self.statuses("R07"), [PASS])
        self.run_plan(dict(self.material, supply="外供", quantity={"per_unit": 1, "purchase_per_unit": 0}))
        self.assertEqual(self.statuses("R07"), [])
        self.assertEqual(self.statuses("R15"), [PASS])
        self.run_plan(row(category="辅料类", supply="外供", quantity={"per_unit": 0, "purchase_per_unit": 0}))
        self.assertEqual(self.statuses("R07"), [PASS, PASS])

    def test_width_pe_base_and_ambiguous_purpose(self):
        self.run_plan(row(category="面料类", source_text="网布", source_material="PE 涂层 1.5米门幅",
                          use="面料来源", specification="150D 1.5米", material="涤纶"))
        self.assertEqual(self.statuses("R03"), [PASS])
        self.assertEqual(self.statuses("R05"), [FAIL])
        self.assertEqual(self.statuses("R10"), [FAIL])
        self.assertEqual(self.statuses("R11")[0], FAIL)
        self.run_plan(row(category="包材类", source_text="珍珠棉"))
        self.assertEqual(self.statuses("R04"), [UNKNOWN])
        self.run_plan(row(category="包材类", source_text="成品防护珍珠棉"))
        self.assertEqual(self.statuses("R04"), [PASS])
        self.run_plan(row(category="面料类", source_text="旁列 PE 涂层", source_material="涤纶"))
        self.assertEqual(self.statuses("R10"), [SKIP])

    def test_yards_need_matching_shown_values_and_purchase_once_across_variants(self):
        extra = str(uuid4())
        self.live[extra] = SimpleNamespace(**{**vars(self.live[self.pid]), "pk": extra})
        products = [self.product, dict(self.product, id=extra)]
        fabric = row(category="面料类", unit="码", scope="ALL", purchase_cell="N10",
                     quantity={"per_unit": 2, "purchase_total": 8})
        self.run_plan(fabric, products=products)
        self.assertEqual(self.statuses("R08"), [PASS])
        self.assertEqual(self.statuses("R09"), [UNKNOWN, UNKNOWN])
        fabric["conversion_receipt"] = {"sheet": "用料", "cell": "D10", "factor": "0.9144",
                                        "quote": "2码 × 0.9144 = 1.83米，8码 = 7.3152米",
                                        "presented_quantities": {"per_unit": "1.83", "purchase_total": "7.3152"}}
        self.run_plan(fabric, products=products)
        self.assertEqual(self.statuses("R09"), [PASS, PASS])
        fabric["conversion_receipt"]["cell"] = "D11"
        self.run_plan(fabric, products=products)
        self.assertEqual(self.statuses("R09"), [UNKNOWN, UNKNOWN])

    def test_cut_links_use_same_sheet_and_role_and_keep_original_size(self):
        parent = row("A11", role="SEWN_PART")
        cut = row("E12", role="CUT_PIECE", source_text="18×9/10厘米", specification="18×10cm",
                  links={"parent_part_row": 11, "fabric_source_row": 10})
        fabric = row(category="面料类", unit="米", purchase_cell="N10", quantity={"per_unit": 1, "purchase_total": 2})
        self.run_plan(fabric, parent, cut)
        self.assertEqual(self.statuses("R21"), [PASS])
        self.assertEqual(self.statuses("R12"), [PASS])
        self.assertEqual(self.statuses("R08"), [PASS])
        self.run_plan(fabric, parent, dict(cut, quantity={"per_unit": 1, "purchase_total": 2}))
        self.assertEqual(self.statuses("R08"), [FAIL])
        self.run_plan(fabric, dict(parent, sheet="其他"), dict(cut, specification="18×9cm"))
        self.assertEqual(self.statuses("R21"), [FAIL])
        self.assertEqual(self.statuses("R12"), [FAIL])
        self.run_plan(fabric, parent, dict(cut, source_text="18×9/10厘米，21×12/14厘米"))
        self.assertEqual(self.statuses("R12"), [UNKNOWN])

    def test_slash_between_two_complete_sizes_is_not_a_single_tapered_piece(self):
        parent = row("A11", role="SEWN_PART")
        fabric = row(category="面料类", unit="米", purchase_cell="N10", quantity={"per_unit": 1, "purchase_total": 2})
        first = row("E12", role="CUT_PIECE", source_text="衬布18*9／21*12", specification="18×9",
                    item_key="前片", links={"parent_part_row": 11, "fabric_source_row": 10})
        second = dict(first, item_key="后片", specification="21×12")
        self.run_plan(fabric, parent, first, second)
        self.assertEqual(self.statuses("R12"), [UNKNOWN, UNKNOWN])
        self.assertEqual(self.statuses("R21"), [PASS, PASS])

    def test_measurements_do_not_cross_cut_and_bar_or_guess_formula(self):
        pipe = row(category="管材类", source_text="钢管喷塑", unit="支", tube_coating_color="",
                   tube_weights={"cut": {"unit_weight_kg": "0.2", "measurement_text": "切段单支实测 200g"},
                                 "bar": {"unit_weight_kg": "0.2", "measurement_text": "切段单支实测 200g"}})
        self.run_plan(pipe)
        self.assertEqual(self.statuses("R13"), [PASS, UNKNOWN])
        self.assertEqual(self.statuses("R14"), [UNKNOWN])
        self.assertEqual(self.statuses("R19"), [FAIL])
        self.run_plan(dict(pipe, source_text="电镀", tube_weights={}))
        self.assertEqual(self.statuses("R14"), [UNKNOWN, UNKNOWN])
        self.assertEqual(self.statuses("R19"), [])

    def test_measurement_requires_explicit_single_object_and_consistent_evidence(self):
        pipe = row(category="管材类", unit="根", source_text="钢管喷塑，切段单支实测 200.05g，整根每支称重 1kg",
                   tube_coating_color="黑", tube_weights={"cut": {"unit_weight_kg": "0.2001"},
                                                        "bar": {"unit_weight_kg": "1.0000"}})
        self.run_plan(pipe)
        self.assertEqual(self.statuses("R13"), [PASS, PASS])
        self.assertEqual(self.statuses("R19"), [PASS])
        self.assertEqual(self.statuses("R14"), [])
        pipe["tube_weights"]["bar"]["measurement_text"] = "原管每根实称 2kg"
        self.run_plan(pipe)
        self.assertEqual(self.statuses("R13"), [PASS, UNKNOWN])
        self.run_plan(dict(pipe, source_text="切段总重实测 2kg，整根单支理论值非实测 2kg"))
        self.assertEqual(self.statuses("R13"), [UNKNOWN, UNKNOWN])

    def test_pending_pipe_allowance_blocks_success_even_when_hard_rules_pass(self):
        self.catalogs[self.mid].category_key = self.catalogs[self.mid].template_key = "TUBE"
        self.units[self.mid, self.uid] = "根"
        pipe = row(category="管材类", name="钢管", unit="根", source_text="钢管电镀",
                   material_catalog_id=self.mid, material_selection={"unit_id": self.uid, "attributes": {
                       "material": "钢", "shape": "圆管", "section_size": "20", "thickness": "1"}},
                   pipe={"cutting_length_mm": 500, "pieces_per_bar": 4, "source_raw_bar_length_m": "2.1"},
                   tube_weights={"cut": {"unit_weight_kg": "0.2", "measurement_text": "切段单支实测 200克"},
                                 "bar": {"unit_weight_kg": "0.84", "measurement_text": "整根单支实测 840克"}})
        result = self.run_plan(pipe)
        self.assertEqual((result["counts"][FAIL], result["counts"][UNKNOWN]), (0, 0))
        self.assertEqual(result["exit_code"], 1)
        question, = result["questions"]
        self.assertEqual((question["code"], question["product_id"]), ("PIPE_CONFIRMATION", self.pid))
        self.assertEqual(question["base_bars_by_product"], {self.pid: 1})

    def test_same_row_numbers_from_other_products_are_not_valid_links(self):
        other = str(uuid4())
        self.live[other] = SimpleNamespace(**{**vars(self.live[self.pid]), "pk": other})
        products = [self.product, dict(self.product, id=other)]
        fabric = row(category="面料类", unit="米", applies_to=[other], purchase_cell="N10",
                     quantity={"per_unit": 1, "purchase_total": 2})
        parent = row("A11", role="SEWN_PART", applies_to=[self.pid])
        cut = row("A12", role="CUT_PIECE", applies_to=[self.pid],
                  links={"fabric_source_row": 10, "parent_part_row": 11})
        self.run_plan(fabric, parent, cut, products=products)
        self.assertEqual(self.statuses("R21"), [FAIL])
        link = next(item for item in self.result["items"] if item["rule"] == "R21")
        self.assertEqual(link["actual"], {"parent": True, "fabric": False})
