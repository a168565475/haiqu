from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.business_purchasing.models import BizOrder, BizPayment

from apps.business_purchasing.plan import next_new_year

from .support import FOLLOWER, OWN_ORDER, ROOT, SUPPLIER, BusinessPurchasingCase


class WorkbenchTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.today = timezone.localdate()
        self.boss = self.person("主管", FOLLOWER)

    def make(self, client, order_no, **changes):
        data = {"signed_on": str(self.today), "delivery_on": str(self.today + timedelta(days=5)), **changes}
        order = self.create_order(client, order_no=order_no, **data)
        done = self.post(client, f"orders/{order.data['data']['id']}/contracts/", etag=order["ETag"])
        self.assertEqual(done.status_code, 200, done.data)
        return done

    def board(self, client):
        response = client.get(f"{ROOT}orders/workbench/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def steps(self, order_no="T1"):
        order = BizOrder.objects.get(order_no=order_no)
        return {key: (step["state"], step["note"]) for key, step in self.order(self.boss, order.pk)["steps"].items()}

    def day(self, offset):
        return str(self.today + timedelta(days=offset))

    def goods(self):
        return [(str(row["on"]) if row["on"] else None, row["batch"], row["quantity"], row["amount"]) for row in self.board(self.boss)["goods"]]

    def bills(self):
        return [(str(row["on"]) if row["on"] else None, row["deposit"], row["amount"]) for row in self.board(self.boss)["bills"]]

    def ship(self, order, quantity, **changes):
        done = self.post(self.boss, f"orders/{order}/records/shipment/", {"shipped_on": self.day(0), "quantity": quantity, **changes})
        self.assertEqual(done.status_code, 200, done.data)

    def pay(self, order, amount):
        BizOrder.objects.filter(pk=order).update(review="APPROVED")
        self.assertEqual(self.post(self.boss, f"orders/{order}/payments/", {"kind": "DEPOSIT", "amount": amount}).status_code, 200)
        BizPayment.objects.update(status="PAID", paid_on=self.today)

    def test_goods_and_bills_by_the_day_they_are_due(self):
        order = self.make(self.boss, "T1").data["data"]["id"]
        self.assertEqual(self.goods(), [(self.day(5), None, 503, "5001.00")])
        self.assertEqual(self.bills(), [(self.day(0), True, "1000.20"), (self.day(5), False, "4000.80")])
        self.pay(order, "1000.20")
        self.assertEqual(self.bills(), [(self.day(5), False, "4000.80")])
        self.ship(order, 203)
        self.assertEqual(self.goods(), [(self.day(5), None, 300, "2982.70")])
        # 出了的那部分今天该付，付过的定金先抵它
        self.assertEqual(self.bills(), [(self.day(0), False, "1018.10"), (self.day(5), False, "2982.70")])
        money = self.board(self.boss)["money"]
        self.assertEqual(money, {"payable": "5001.00", "paid": "1000.20", "in_flight": "0.00", "owing": "4000.80", "unrecorded": 0})

    def test_monthly_terms_are_paid_a_month_later_and_no_date_stays_open(self):
        self.make(self.boss, "T1", payment_term="FULL_MONTHLY")
        self.make(self.boss, "T2", payment_term="FULL_MONTHLY", delivery_kind="AFTER_READY", delivery_days=45, delivery_on=None)
        self.assertEqual(sorted(self.bills(), key=str), sorted([(self.day(35), False, "5001.00"), (None, False, "5001.00")], key=str))

    def test_batches_are_due_one_by_one(self):
        order = self.make(self.boss, "T1", signed_on=self.day(-30), payment_term="FULL_ON_DELIVERY", delivery_kind="BATCHES", batches=[
            {"delivery_on": self.day(-3), "quantities": {"a": 100, "b": 300, "c": 3}}, {"delivery_on": self.day(9), "quantities": {"a": 100}}]).data["data"]
        self.assertEqual(self.goods(), [(self.day(-3), 1, 403, "4001.00"), (self.day(9), 2, 100, "1000.00")])
        self.assertEqual(self.bills(), [(self.day(-3), False, "4001.00"), (self.day(9), False, "1000.00")])
        BizOrder.objects.update(review="APPROVED")
        self.ship(order["id"], 403, batch=order["batches"][0]["id"])
        self.assertEqual(self.goods(), [(self.day(9), 2, 100, "1000.00")])

    def test_old_contracts_are_owed_in_full_and_counted_as_unrecorded(self):
        self.make(self.boss, "T1")
        BizOrder.objects.update(imported_from="旧.xls", review="")
        self.assertEqual(self.bills(), [(self.day(5), False, "5001.00")])
        self.assertEqual(self.board(self.boss)["money"]["unrecorded"], 1)

    def test_who_has_how_much_and_where_it_waits(self):
        other = self.person("业务乙")
        self.make(self.boss, "T1")
        self.make(self.boss, "T2", salesperson=str(other.employee.pk))
        self.create_order(self.boss, order_no="T9")
        board = self.board(self.boss)
        self.assertEqual([(row["name"], row["orders"], row["quantity"], row["amount"]) for row in board["people"]],
                         [("业务乙", 1, 503, "5001.00"), ("主管", 1, 503, "5001.00")])
        self.assertEqual((board["active"], board["waiting"]["contract"], board["waiting"]["signed"]), (2, 1, 2))

    def test_finance_sees_everyones_money(self):
        self.make(self.boss, "T1")
        board = self.board(self.person("财务", {"pay_bizpayment": "MODULE"}))
        self.assertEqual((board["scope"], board["active"], board["money"]["owing"]), ("ALL", 1, "5001.00"))

    def test_next_new_year(self):
        self.assertEqual([str(next_new_year(date(*day))) for day in ((2026, 12, 30), (2027, 2, 6), (2040, 1, 1))], ["2027-02-06", "2028-01-26", "None"])

    def test_each_step_says_when_it_was_done(self):
        order = self.make(self.boss, "T1").data["data"]["id"]

        def when():
            return {key: str(step["on"])[:10] if step["on"] else None for key, step in self.order(self.boss, order)["steps"].items()}

        utc = str(timezone.now())[:10]
        self.assertEqual(when(), {"supplier": utc, "contract": utc, "signed": None, "review": None, "pay": None, "ship": None, "invoice": None})
        self.pay(order, "1000.20")
        self.ship(order, 100)
        self.post(self.boss, f"orders/{order}/records/invoice/", {"received_on": self.day(0), "amount": "5001"})
        self.assertEqual([when()[key] for key in ("pay", "ship", "invoice")], [self.day(0)] * 3)
        BizOrder.objects.update(imported_from="旧.xls")
        self.assertEqual([when()[key] for key in ("contract", "signed", "review")], [self.day(0), None, None])

    def test_nothing_is_pressed_once_finished(self):
        self.make(self.boss, "T1")
        BizOrder.objects.update(status="COMPLETED", imported_from="旧.xls")
        self.assertEqual([state for state, _note in self.steps().values()], ["done"] * 4 + ["none"] * 3)

    def test_contract_steps_one_after_another(self):
        self.post(self.boss, "orders/", {"order_no": "T0", "purchaser": str(self.boss.employee.pk)})
        self.post(self.boss, "orders/", {"order_no": "T00"})
        self.create_order(self.boss, order_no="T9")
        self.make(self.boss, "T1")
        self.assertEqual([self.steps(no)["supplier"] for no in ("T0", "T00")], [("now", ""), ("now", "草稿")])
        self.assertEqual([self.steps("T9")[key][0] for key in ("supplier", "contract", "signed", "pay", "ship")], ["done", "now", "todo", "todo", "todo"])
        self.assertEqual([self.steps()[key] for key in ("contract", "signed", "review")], [("done", ""), ("now", ""), ("todo", "")])
        rows = BizOrder.objects.filter(signed_on=self.today, status="ACTIVE")
        rows.update(review="REJECTED")
        self.assertEqual(self.steps()["signed"], ("now", "审核退回"))
        rows.update(review="PENDING", review_sent_at=timezone.now() - timedelta(days=2))
        self.assertEqual([self.steps()[key] for key in ("signed", "review", "pay")], [("done", ""), ("now", "等 2 天"), ("todo", "")])
        rows.update(order_no="T1A", updated_at=timezone.now() + timedelta(minutes=1))
        self.assertEqual([self.steps("T1A")[key] for key in ("contract", "review")], [("now", "改过，要重出"), ("todo", "")])

    def test_pay_ship_and_invoice(self):
        order = self.make(self.boss, "T1").data["data"]["id"]
        BizOrder.objects.update(review="APPROVED")
        self.assertEqual([self.steps()[key] for key in ("pay", "ship", "invoice")], [("now", "付定金"), ("now", ""), ("todo", "")])
        self.post(self.boss, f"orders/{order}/payments/", {"kind": "DEPOSIT", "amount": "1000.20"})
        self.assertEqual(self.steps()["pay"], ("now", "申请中"))
        self.assertEqual(self.board(self.boss)["payments"]["pending"], {"count": 1, "amount": "1000.20"})
        BizPayment.objects.update(status="PAID", paid_on=self.today)
        self.assertEqual(self.steps()["pay"], ("part", "付了 20%"))
        self.post(self.boss, f"orders/{order}/records/shipment/", {"shipped_on": str(self.today), "quantity": 503})
        self.assertEqual([self.steps()[key] for key in ("pay", "ship", "invoice")], [("now", "付尾款"), ("done", ""), ("now", "没收到")])
        self.post(self.boss, f"orders/{order}/records/invoice/", {"received_on": str(self.today), "amount": "5001"})
        self.assertEqual(self.steps()["invoice"], ("done", ""))

    def test_old_contracts_say_nothing_about_money_never_recorded(self):
        self.make(self.boss, "T1", delivery_on=str(self.today))
        BizOrder.objects.update(imported_from="旧.xls", review="")
        steps = self.steps()
        self.assertEqual([steps[key][0] for key in ("supplier", "contract", "signed", "review", "pay", "ship", "invoice")],
                         ["done", "done", "done", "done", "none", "now", "todo"])

    def test_spend_counts_signed_orders_only(self):
        self.make(self.boss, "T1")
        self.make(self.boss, "T2")
        self.create_order(self.boss, order_no="T9", signed_on=str(self.today))
        board = self.board(self.boss)
        self.assertEqual(len(board["months"]), 12)
        self.assertEqual((board["months"][-1]["month"], Decimal(board["months"][-1]["amount"])), (str(self.today)[:7], Decimal("10002")))

    def test_only_own_orders_and_only_with_permission(self):
        mine = self.person("业务甲", OWN_ORDER)
        self.make(self.boss, "T1")
        self.make(mine, "T2")
        board = self.board(mine)
        self.assertEqual(([row["order_no"] for row in board["goods"]], board["active"], board["scope"]), (["T2"], 1, "OWN"))
        self.assertEqual(self.board(self.boss)["scope"], "ALL")
        self.assertEqual(self.person("只管供应商", SUPPLIER).get(f"{ROOT}orders/workbench/").status_code, 403)
