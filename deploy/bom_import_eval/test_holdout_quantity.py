import unittest
from unittest.mock import patch

if __package__:
    from . import holdout_quantity as q
else:
    import holdout_quantity as q


class HoldoutChecks(unittest.TestCase):
    @staticmethod
    def row(index, label="滚边带", group=1):
        return dict(task="T", page=1, row=index, group=group, key=("面辅", label))

    def test_same_cell_then_unique_move_in_same_block_only(self):
        refs = [self.row(1), self.row(2), self.row(3, group=2)]
        predictions = [self.row(2), self.row(3), self.row(4, group=3)]
        mapped, extra = q.align(refs, predictions)
        self.assertEqual((mapped, extra), ([1, 0, None], [2]))

    def test_never_use_amounts_to_choose_between_ambiguous_rows(self):
        keys = [dict(self.row(1), q=["7"]), dict(self.row(2), q=["9"])]
        guesses = [dict(self.row(8), q=["9"]), dict(self.row(7), q=["7"])]
        self.assertEqual(q.align(keys, guesses), ([None, None], [0, 1]))

    def test_missing_file_zero_unit_and_conversion(self):
        self.assertEqual(q.judge(["0", None], None, "米"), ["未对齐", None])
        self.assertEqual(q.judge(["0", "1"], dict(q=[None, "0.9144"], unit="米"), "码"),
                         ["待核或空", "正确"])
        self.assertEqual(q.judge(["0"], dict(q=["0"], unit="片"), "米"), ["单位不同或缺失"])
        self.assertIsNone(q.number("2024-01-04 00:00:00"))

    def test_block_boundaries_and_formula_only_values_are_separate(self):
        def cells(**data):
            row = [""] * 32
            for col, val in data.items():
                row[ord(col) - 65] = val
            return row
        grid = [cells(A="序号", I="单耗", J="订单量", L="预算量"),
                cells(A="1", D="脚套", I="2", J="10", K="个", L="22"),
                cells(A="序号", L="单采购量", N="总采购量"),
                cells(A="1", D="布面", K="M", L="0.3", M="10", N="3"),
                cells(A="2", D="带子", K="米", L="0.3", M="10", N="0", P="外供"),
                cells(A="总计", N="3")]
        with patch.object(q, "grids", return_value=[("用料", grid)]):
            rows, omissions = q.read_key("T", None)
        self.assertFalse(omissions)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["direct"], ["2", None, None, None])
        self.assertEqual(rows[1]["direct"], [None, None, "0.3", "3"])
        self.assertEqual(rows[1]["derived"], ["0.3", "3", None, None])
        self.assertEqual(rows[2]["derived"], [None] * 4)

    def test_stop_on_bad_seal_before_reading_any_answer(self):
        from pathlib import Path
        with patch.object(q, "digest", return_value="bad"), patch.object(q, "read_key") as reader:
            with self.assertRaises(ValueError):
                q.score({}, {}, Path("."), "expected")
            reader.assert_not_called()

    def test_replay_cannot_silently_replace_predictions(self):
        manifest = {"tasks": ["T"], "sources": {"T": {"rows": 1}}}
        runs = {k: [{"q": ["1"]}] for k in q.VERSIONS}
        runs["原表提取"] = [{"task": "T"}]
        changed = {**runs, "改后": [{"q": ["2"]}]}
        with patch.object(q, "load_sealed", return_value=(manifest, runs)), patch.object(
                q, "replay", return_value=changed), patch.object(q, "read_key") as key:
            with self.assertRaisesRegex(ValueError, "输出与封存不一致"):
                q.verify({}, {}, None, "sealed")
            key.assert_not_called()
