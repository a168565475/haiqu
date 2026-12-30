import hashlib
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ..finished_history import (
    MATERIAL, NO_ORDER, PLAN, Routing, _match_batches, _route_rows, allocate, calculate_ledger, match_product, order_key,
    read_options, summary,
)


def board(order="T9001", quantity=10, day=45000, floor="4楼", *, color="红", place="A1-1-1",
          name="测试椅", pack=5, shipments=(), balance=None):
    row = [order, name, None, "测试唛头", color, "件", "T1", "甲线", day, quantity,
           place, floor, pack, None, balance, None, None]
    for when, qty in shipments:
        row.extend([when, qty, "张三"])
    return row


def calculate(*rows):
    return calculate_ledger(enumerate(rows, 2), sha256="a" * 64)


def plan_row(order, completed):
    return [None, order, None, 30] + [None] * 10 + [completed]


class FinishedCalculationTests(TestCase):
    def test_merge_and_three_shipments(self):
        ledger = calculate(board(shipments=[(45003, 3), (45001, 4), (45002, 2)], balance=9),
                           board(shipments=[(45003, 1)]), board(place="B1"))
        result = allocate(ledger)
        first = next(iter(ledger.receipts))
        self.assertEqual((first.floor, first.day), ("四楼", date(2023, 3, 15)))
        self.assertEqual(ledger.receipts[first].rows, [2, 3])
        self.assertEqual(result.remaining[first], 10)
        self.assertEqual([lines[first] for lines in result.shipments.values()], [4, 2, 4])
        self.assertEqual(summary(ledger, result)["合并入库"], 2)
        self.assertEqual(ledger.mismatches[0][3:5], [9, 1])

    def test_reserve_each_batch_then_same_color_fifo_then_same_order(self):
        ledger = calculate(board(shipments=[(45002, 22)]), board(day=45001, quantity=4, color="蓝"),
                           board(day=45003, quantity=5, shipments=[(45004, 4)]),
                           board(day=45002, quantity=6), board("T90", quantity=50))
        result = allocate(ledger)
        self.assertEqual(list(result.remaining.values()), [0, 0, 0, 0, 50])
        self.assertEqual(result.excess[0][6:8], [11, 1])
        self.assertEqual(result.excess[0][-1], "5 扣 6、4 扣 1、3 扣 4")

    def test_no_order_does_not_borrow_and_dates_are_traced(self):
        ledger = calculate(board(None, shipments=[(None, 12)], name="=DISPIMG(1)"),
                           board(None, day=None, floor="1楼"), board("T9002", name=""))
        result = allocate(ledger)
        batches = list(result.remaining)
        self.assertEqual((batches[0].order, batches[0].name), (NO_ORDER, "见原表图片"))
        self.assertEqual(batches[0].day, batches[1].day)
        self.assertIn("日期按上一行补", ledger.receipts[batches[1]].notes)
        self.assertEqual((batches[1].floor, batches[2].name), ("一楼", "没写品名"))
        self.assertEqual(result.excess[0][6:8], [0, 2])
        self.assertEqual(next(iter(result.shipments))[:2], (batches[0].day, None))

    def test_invalid_and_empty_formula_rows(self):
        ledger = calculate(board(quantity=0), board(quantity=None), board(quantity="错"),
                           board(shipments=[(45001, "错")]), board("", name=""), board(pack=0))
        self.assertEqual(len(ledger.skipped), 4)
        self.assertIsNone(next(iter(ledger.receipts)).pack)
        self.assertEqual(ledger.source_rows["T9001"], [2, 3, 4, 5, 7])

    def test_exact_order_and_unique_color(self):
        self.assertEqual(order_key(" htt9001 "), order_key("T9001"))
        self.assertNotEqual(order_key("T90"), order_key("T9001"))
        red, blue = [SimpleNamespace(color_name_snapshot=c) for c in ("红", "蓝")]
        self.assertIs(match_product([red], "蓝"), red)
        self.assertIs(match_product([red, blue], "蓝"), blue)
        self.assertIsNone(match_product([red, red], "红"))

    def test_plan_priority_and_material_fallback(self):
        plan = [None, "HTT9001", None, 7] + [None] * 7 + [45002, None, "张三"]
        ledger = calculate_ledger([(2, board()), (3, board("T90")), (4, board("T9003"))],
                                  [(4, plan), (5, plan), (6, [None, 0])],
                                  [(3, ["T90", None, 1]), (4, ["T90", None, 2]), (5, ["T9001", None, 50]),
                                   (6, ["T9004", None, 3])])
        self.assertEqual({o: v.quantity for o, v in ledger.orders.items()}, {"T9001": 14, "T90": 3, "T9003": None})
        self.assertEqual(ledger.orders["T9001"].notes, ["张三"])
        self.assertIsNone(ledger.orders["T90"].ship_date)

    def test_names_use_first_valid_plan_then_material_independently_of_quantity(self):
        ledger = calculate_ledger(
            [(2, board()), (3, board("T9003")), (4, board("T9004"))],
            [(4, [None, "HTT9001", " （ 测试甲（加厚） ） ", 3]), (5, [None, "T9001", "后来的品名", 1]),
             (6, [None, "T9002", "#REF!", 5]), (7, [None, "T9005", "（甲）（乙）", 2])],
            [(3, ["T9001", "测试乙", 3]), (4, ["HTT9002", " ( 测试丙 ) ", 8]),
             (5, ["T9003", "（测试丁)", 6]), (6, ["T9003", "测试戊", 2]),
             (7, ["T9004", "#N/A", 1]), (8, ["T9006", "不在成品或计划表", 1])],
        )
        self.assertEqual({k: (v.product_name, v.quantity) for k, v in ledger.orders.items()}, {
            "T9001": ("测试甲（加厚）", 4), "T9002": ("测试丙", 5), "T9003": ("测试丁", 8),
            "T9004": ("", 1), "T9005": ("（甲）（乙）", 2),
        })
        self.assertEqual(ledger.orders["T9001"].name_source, {"sheet": PLAN, "row": 4})
        self.assertEqual(ledger.orders["T9002"].name_source, {"sheet": MATERIAL, "row": 4})

    def test_bad_names_do_not_hide_the_first_usable_value(self):
        for name in [None, "  ", "（）", "#N/A", " #REF! ", "#NAME?", "#DIV/0!", "#VALUE!", "=DISPIMG(1)"]:
            with self.subTest(name=name):
                ledger = calculate_ledger([(2, board())], [(4, [None, "T9001", name]), (5, [None, "T9001", "#试样"])])
                self.assertEqual(ledger.orders["T9001"].product_name, "#试样")
        with self.assertRaisesRegex(ValueError, "第 4 行"):
            calculate_ledger([(2, board())], [(4, [None, "T9001", "品" * 201])])

    def test_produced_reads_dates_and_completion_text_only(self):
        done = [45000, 45000.0, "45001", date(2025, 6, 1), "2025/6/1/甲线", "2025/6/2乙线",
                "2025-06-03", "2025年6月4日", " 完成 ", "已完成"]
        pending = [None, "", "  ", 0, "0", "#N/A", "#REF!", "#NAME?", "#VALUE!", "未完成", "2025/2/30"]
        for status in done + pending:
            with self.subTest(status=status):
                ledger = calculate_ledger([(2, board())], [(4, plan_row("T9001", status))])
                self.assertIs(ledger.orders["T9001"].produced, status in done)

    def test_produced_requires_every_plan_row_and_defaults_true_outside_plan(self):
        plans = [plan_row("T9001", "完成"), plan_row("HTT9001", 0),
                 plan_row("T9002", None), plan_row("T9002", "完成"),
                 plan_row("T9003", 45001), plan_row("T9003", "完成")]
        ledger = calculate_ledger([(2, board()), (3, board("T9004")), (4, board("T9005"))],
                                  enumerate(plans, 4), [(3, ["T9004", None, 10])])
        self.assertEqual({k: v.produced for k, v in ledger.orders.items()},
                         {"T9001": False, "T9002": False, "T9003": True, "T9004": True, "T9005": True})

    def test_missing_ship_dates_keep_each_receipt_day(self):
        ledger = calculate(board(shipments=[(None, 2)]), board(day=45001, shipments=[(None, 1)]))
        result = summary(ledger, allocate(ledger))
        self.assertEqual((result["按原发货日期合单"], result["出库单"]), (1, 2))


class FinishedOptionsTests(TestCase):
    def setUp(self):
        self.ledger = calculate(board(color="红"), board("T9002", color="红", shipments=[(45001, 10)]))
        self.red = Mock(color_name_snapshot="朱红")
        self.green = Mock(color_name_snapshot="草绿")
        self.task = Mock(pk=1, task_number="HTT9001", status="IN_PRODUCTION")
        self.task.products.select_related.return_value = [self.red, self.green]
        self.paused = Mock(pk=2, task_number="HTT9002", status="PAUSED")
        self.paused.products.select_related.return_value = [self.green]
        self.active = {"T9001": [self.task], "T9002": [self.paused]}

    def options(self, text, history=None):
        data = text.encode()
        with patch.object(Path, "read_bytes", return_value=data) as read:
            options = read_options("colors.json", history)
        read.assert_called_once()
        self.assertEqual(options.colors_sha256, hashlib.sha256(data).hexdigest())
        return options

    def test_color_and_history_are_separate_and_keep_original_stock(self):
        options = self.options('{"HTT9001":{"红":"朱红"}}', " t9002 ")
        routing = Routing(options=options, active=self.active)
        batches = list(self.ledger.receipts)
        self.assertEqual(_match_batches(self.ledger, routing), {self.red: [batches[0]]})
        self.assertEqual(routing.manual, {})
        self.paused.products.select_related.assert_not_called()
        routing.matched[batches[0]] = self.red
        first, second = _route_rows(self.ledger, routing)
        self.assertEqual((first[3], first[-1]), ("红", "朱红"))
        self.assertEqual((second[5], second[8]), ("按旧货导", "HTT9002"))
        self.assertEqual(allocate(self.ledger, routing.manual).remaining[batches[1]], 0)

    def test_missing_order_color_and_ambiguous_target_fail(self):
        for text, error in [('{"T90":{"红":"朱红"}}', "在办"),
                            ('{"T9001":{"蓝":"朱红"}}', "原表入库"),
                            ('{"T9001":{"红":"未知色"}}', "唯一匹配")]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, error):
                _match_batches(self.ledger, Routing(options=self.options(text), active=self.active))
        for products in ([self.green], [self.red, self.red]):
            self.task.products.select_related.return_value = products
            with self.assertRaisesRegex(ValueError, "唯一匹配"):
                _match_batches(self.ledger, Routing(options=self.options('{"T9001":{"红":"朱红"}}'),
                                                    active=self.active))

    def test_history_requires_an_active_order_and_only_affects_named_orders(self):
        with self.assertRaisesRegex(ValueError, "在办"):
            _match_batches(self.ledger, Routing(options=read_options(as_history="T90"), active=self.active))
        routing = Routing(options=read_options(as_history="HTT9002"), active=self.active)
        _match_batches(self.ledger, routing)
        self.assertEqual(list(routing.manual.values()), ["不能唯一匹配款色"])
        normal = Routing(active=self.active)
        _match_batches(self.ledger, normal)
        self.assertEqual(list(normal.manual.values()), ["不能唯一匹配款色", "任务不在生产中"])
        self.assertEqual(read_options(as_history="T9001, HTT9002").as_history, {"T9001", "T9002"})

    def test_invalid_json_structure_duplicate_keys_and_conflicting_options(self):
        for text in ('[]', '{"T9001":[]}', '{"T9001":{"红":3}}', '{"T9001":{"红":"绿","红":"紫"}}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.options(text)
        with self.assertRaisesRegex(ValueError, "同时"):
            self.options('{"T9001":{"红":"朱红"}}', "HTT9001")
