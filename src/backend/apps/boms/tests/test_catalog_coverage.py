"""目录覆盖率实验只用虚构档案。检索函数不挂到服务上。"""

import unittest
from copy import deepcopy

from apps.boms.mcp.specifications import compare_specification
from apps.boms.tests.catalog_coverage import MODES, AttributeTrial, CatalogTrial


def example(category, template, title, options, *, unit="个", count=2):
    values = []
    for field, entries in options.items():
        for value in entries:
            values.append({
                "id": f"v{len(values)}", "field_key": field, "value": value,
                "parent_id": "v0" if field == "section_size" else None, "selectable": True,
            })
    return {
        "id": "a", "name": title, "category": category, "category_key": category,
        "template_key": template, "units": [{"unit_name": unit, "selectable": True}],
        "values": values, "confirmed_alias": False, "confirmed_bom_count": count,
    }


class CatalogCoverageTests(unittest.TestCase):
    def setUp(self):
        self.trial = CatalogTrial(MODES, [("a", "HARDWARE", "示例件", []), ("b", "AUXILIARY", "示例件乙", [])])
        self.tape = example("AUXILIARY", "TAPE", "某带", {
            "specification": ["2.5cm", "2.5"], "material": ["丙纶"], "color": ["黑色"],
        }, unit="米")
        self.hook = example("AUXILIARY", "AUXILIARY_GENERAL", "某贴", {
            "specification": ["2.5cm"], "material": ["勾面", "毛面"],
        }, unit="米")
        self.tube = example("TUBE", "TUBE", "示例管", {
            "shape": ["圆管"], "section_size": ["16", "∅16"], "thickness": ["0.7"],
        }, unit="根")
        self.cotton = example("FABRIC", "COTTON", "某棉", {"width": ["1.5"], "thickness": ["1.5", "5"]}, unit="米")

    def choose(self, row, term, spec, unit, *, policy=None, extra=(), by_size=False):
        trial = policy or self.trial
        refs = deepcopy([row, *extra])
        for item in refs:
            item["spec_match"] = trial.compare(spec, item)
        return trial.rank(
            refs, query=term, unit=unit, category=row["category_key"], by_size=by_size, aliases={},
        )

    def test_tape_requires_unit_and_all_qualifiers(self):
        self.assertEqual(self.trial.compare("2.5cm宽/丙纶", self.tape)["options"], [
            {"specification": "2.5cm", "material": "丙纶"},
        ])
        for word in ("2.5mm宽", "2.5宽", "2.5cm厚", "2.5cm宽/未知", "2.5cm宽/丙纶/黑色/其他"):
            with self.subTest(word=word):
                self.assertFalse(self.trial.compare(word, self.tape)["options"])

    def test_hook_requires_the_right_side(self):
        for side in ("勾面", "毛面"):
            self.assertEqual(self.trial.compare("2.5cm宽/" + side, self.hook)["options"], [
                {"specification": "2.5cm", "material": side},
            ])
        for word in ("2.5cm宽/勾面/毛面", "2.5cm宽/毛", "2.5cm宽/两面", "2.5cm宽/勾面/未知"):
            with self.subTest(word=word):
                self.assertFalse(self.trial.compare(word, self.hook)["options"])
        self.hook["values"][-1]["selectable"] = False
        self.assertFalse(self.trial.compare("2.5cm宽/毛面", self.hook)["options"])

    def test_width_rules_are_independent(self):
        tape = CatalogTrial({"tape"}, [])
        hook = CatalogTrial({"hook"}, [])
        self.assertFalse(tape.compare("2.5cm宽/勾面", self.hook)["options"])
        self.assertFalse(hook.compare("2.5cm宽/丙纶", self.tape)["options"])
        self.tape["confirmed_bom_count"] = 1
        self.assertIsNone(self.choose(self.tape, "某带", "2.5cm宽/丙纶", "米", policy=tape)["auto_selected_id"])

    def test_tube_needs_same_wall_and_shape(self):
        self.assertEqual(self.trial.compare("Φ16×0.7", self.tube)["options"], [
            {"shape": "圆管", "section_size": "16", "thickness": "0.7"},
        ])
        self.assertFalse(self.trial.compare("Φ16×0.8", self.tube)["options"])
        self.assertFalse(self.trial.compare("方管16×16×0.7", self.tube)["options"])
        self.tube["values"].append({"field_key": "thickness", "id": "t", "value": "0.70"})
        self.assertEqual(self.trial.compare("Φ16×0.7", self.tube)["status"], "ambiguous")

    def test_tube_multiple_parents(self):
        self.tube["values"].append({"field_key": "shape", "id": "s", "value": "圆管"})
        self.assertEqual(self.trial.compare("Φ16×0.7", self.tube)["status"], "ambiguous")

    def test_thickness_is_not_width(self):
        self.assertEqual(self.trial.compare("1.5mm厚", self.cotton)["options"], [{"thickness": "1.5"}])
        for word in ("1.5cm厚", "1.5厚", "1.5mm厚/另一种要求", "1.6mm厚"):
            self.assertFalse(self.trial.compare(word, self.cotton)["options"])

    def test_sparse_history_does_not_bypass_units_names_or_multiple_hits(self):
        cat = example("HARDWARE", "HARDWARE", "示例件", {"specification": ["2*12mm"]}, count=0)
        self.assertEqual(self.choose(cat, "示例件", "2x12", "PCS")["auto_selected_id"], "a")
        self.assertIsNone(self.choose(cat, "示例件", "2x12", "米")["auto_selected_id"])
        self.assertIsNone(self.choose(cat, "示例", "2x12", "PCS")["auto_selected_id"])
        self.assertIsNone(self.choose(cat, "示例件", "2x12", "PCS", by_size=True)["auto_selected_id"])
        other = dict(cat, id="b", confirmed_bom_count=21, confirmed_alias=True, name="另一个品名")
        self.assertIsNone(self.choose(cat, "示例件", "2x12", "PCS", extra=[other])["auto_selected_id"])
        trial = CatalogTrial(MODES, [("a", "HARDWARE", "示例件", []), ("c", "PLASTIC", "示例-件", [])])
        self.assertIsNone(self.choose(cat, "示例件", "2x12", "PCS", policy=trial)["auto_selected_id"])

    def test_equivalence_needs_more_than_one_number(self):
        cat = example("HARDWARE", "HARDWARE", "示例件", {"specification": ["16mm"]}, count=1)
        self.assertIsNone(self.choose(cat, "示例件", "16", "个")["auto_selected_id"])

    def test_cross_category_collision_holds_for_review(self):
        cat = example("PLASTIC", "PLASTIC", "样品盖塑件", {"specification": ["Φ22"]}, count=20)
        source = ("a", "PLASTIC", "样品盖塑件", ["Φ22"])
        trial = CatalogTrial(MODES, [source, ("c", "AUXILIARY", "样品盖", ["22"])])
        result = self.choose(cat, "样品盖塑件", "Φ22", "个", policy=trial)
        self.assertIsNone(result["auto_selected_id"])
        self.assertEqual(result["decision"], "review")
        self.assertEqual([c["id"] for c in result["top3"]], ["a"])
        trial = CatalogTrial(MODES, [source, ("c", "AUXILIARY", "样品盖", ["23"])])
        self.assertEqual(self.choose(cat, "样品盖塑件", "Φ22", "个", policy=trial)["auto_selected_id"], "a")

    def test_disabled_keeps_standard_logic(self):
        trial = CatalogTrial(set(), [])
        for text, item in [("2.5cm宽/勾面", self.hook), ("1.5mm厚", self.cotton), ("Φ16×0.7", self.tube)]:
            self.assertEqual(trial.compare(text, item), compare_specification(text, item))
        with self.assertRaises(ValueError):
            CatalogTrial({"unexpected"}, [])

    def test_complete_attributes_exclude_free_text_and_partial_options(self):
        view = [("a", "TUBE", "示例管", [])]
        trial = AttributeTrial({"direct", "tube"}, view)
        self.tube["confirmed_bom_count"] = 0
        self.assertEqual(self.choose(self.tube, "示例管", "Φ16×0.7", "支", policy=trial)["auto_selected_id"], "a")
        self.assertIsNone(self.choose(self.tube, "示例管", "Φ16×0.8", "支", policy=trial)["auto_selected_id"])
        trial = AttributeTrial({"direct"}, [("a", "HARDWARE", "示例件", [])])
        word = example("HARDWARE", "HARDWARE", "示例件", {"specification": ["带垫M6"]}, count=0)
        self.assertIsNone(self.choose(word, "示例件", "带垫M6", "个", policy=trial)["auto_selected_id"])
        trial = AttributeTrial({"direct"}, [("a", "PLASTIC", "示例盖", [])])
        cap = example("PLASTIC", "PLASTIC", "示例盖", {
            "specification": ["28*14"], "material": ["PE"], "color": ["黑色"],
        }, count=0)
        for text in ("28*14", "28*14/PE", "28*14/黑色", "28*14/PE/红色"):
            with self.subTest(text=text):
                self.assertIsNone(self.choose(cap, "示例盖", text, "个", policy=trial)["auto_selected_id"])
        self.assertEqual(self.choose(cap, "示例盖", "28*14/PE/黑色", "个", policy=trial)["auto_selected_id"], "a")
