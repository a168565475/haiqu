from copy import deepcopy
from unittest import TestCase

from .workbuddy_comparison import changes, score


class ComparisonTests(TestCase):
    def setUp(self):
        self.row = {"source_cell": "D2", "source_index": 0, "component_kind": "", "section__title": "五金件",
                    "material_catalog_id": "a", "unit": "个", "unit_consumption": "2", "total_consumption": "",
                    "purchase_consumption": "", "total_purchase_quantity": None,
                    "suggested_bar_count": None, "purchase_required": True}
        self.run_data = {"example": {"readback": {"matched": True, "checked_lines": 1}, "lines": [self.row]}}
        self.key = {"confirmed": {"example": [self.row]}, "drafts": {"example": [self.row]},
                    "mapping": {"example": [0]}}

    def test_zero_and_unknown_are_different(self):
        current = deepcopy(self.run_data)
        current["example"]["lines"][0].update(unit_consumption="2.00", purchase_consumption=0)
        diff = changes(self.run_data, current)
        self.assertEqual((diff["unit_consumption"], diff["purchase_consumption"]), (0, 1))

    def test_compare_only_after_matching_readback_and_same_source(self):
        current = deepcopy(self.run_data)
        current["example"]["readback"]["matched"] = False
        with self.assertRaises(ValueError):
            changes(self.run_data, current)
        current["example"]["readback"]["matched"] = True
        current["example"]["lines"][0]["source_cell"] = "D3"
        with self.assertRaises(ValueError):
            changes(self.run_data, current)
        with self.assertRaises(ValueError):
            score(self.key, current)

    def test_pending_is_not_an_incorrect_pick(self):
        current = deepcopy(self.run_data)
        current["example"]["lines"][0]["material_catalog_id"] = None
        self.assertEqual(score(self.key, current)["确认行"]["catalog"], {"未选": 1})
        self.assertEqual(score(self.key, self.run_data)["选档"]["选对"], 1)

    def test_no_reusing_the_same_draft_answer(self):
        self.key["confirmed"]["example"] *= 2
        self.key["mapping"]["example"] *= 2
        with self.assertRaises(ValueError):
            score(self.key, self.run_data)
