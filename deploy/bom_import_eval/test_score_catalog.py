"""仅用合成标识测试标准答案计分。"""
import unittest
from unittest.mock import patch

from .score_catalog import replay, score


def row(i, keys, answer="A"):
    return {"task": "demo", "bom": "draft-free", "section": "部件", "idx": i, "keys": keys, "standard_id": answer}


def prediction(value, checked=True):
    return {"choice": value, "first": "A", "spec_checked": checked, "unit": True}


class CatalogScoreTests(unittest.TestCase):
    def test_count_wrong_skipped_unlabelled_and_extra_separately(self):
        rows = [row(1, ["a", "b"]), row(2, ["c"]), row(3, []), row(4, ["d"], None)]
        sample = {"demo": {key: prediction(value) for key, value in zip("abcde", "AABBA")}}
        out = score(rows, sample)
        self.assertEqual(out["summary"]["choice"], {
            "eligible": 3, "selected": 2, "correct": 1, "wrong": 1, "miss": 1, "no_id": 1,
            "precision": 1 / 2, "correct_coverage": 1 / 3,
        })
        self.assertEqual(out["summary"]["first"]["correct"], 2)
        self.assertEqual(out["extra"], [{"task": "demo", "key": "e", "prediction": "A"}])

    def test_combined_line_must_be_unanimous_and_supported(self):
        answers = {"a": prediction("A"), "b": prediction("A", checked=False)}
        for second in ("A", "B", None):
            answers["b"]["choice"] = second
            out = score([row(1, ["a", "b"])], {"demo": answers})["summary"]
            self.assertEqual(out["choice"]["correct"], int(second == "A"))
            self.assertEqual(out["checked"]["miss"], 1)
            self.assertIsNone(out["checked"]["precision"])

    def test_reject_double_counted_prediction_and_duplicate_standard(self):
        for rows in ([row(1, ["a"]), row(2, ["a"])], [row(1, ["a"]), row(1, [])]):
            with self.assertRaises(ValueError):
                score(rows, {"demo": {"a": prediction("A")}})

    def test_refuse_tampered_predictions_before_scoring(self):
        with patch("pathlib.Path.read_bytes", side_effect=[b"changed", b'{"sealed_sha": "other"}']):
            with self.assertRaisesRegex(ValueError, "封存"):
                replay("predictions", "aligned")
