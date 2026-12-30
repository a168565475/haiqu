from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.business_purchasing.models import BizOrder, BizPayment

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
        row = next(row for row in self.board(self.boss)["orders"] if row["order_no"] == order_no)
        return {key: (step["state"], step["note"]) for key, step in row["steps"].items()}

    def test_nearest_delivery_first_and_undated_last(self):
        self.make(self.boss, "T3", delivery_on=str(self.today + timedelta(days=20)))
        self.make(self.boss, "T4", delivery_kind="AFTER_READY", delivery_days=45, delivery_on=None)
        self.make(self.boss, "T1")
        board = self.board(self.boss)
        self.assertEqual([row["order_no"] for row in board["orders"]], ["T1", "T3", "T4"])
        self.assertIsNone(board["orders"][-1]["delivery_on"])
        self.assertEqual(board["active"], {"count": 3, "amount": "15003.00"})

    def test_batches_show_the_earliest_one_not_shipped(self):
        def day(offset):
            return str(self.today + timedelta(days=offset))

        order = self.make(self.boss, "T1", signed_on=day(-30), delivery_kind="BATCHES", batches=[
            {"delivery_on": day(-3), "quantities": {"a": 100, "b": 300, "c": 3}}, {"delivery_on": day(9), "quantities": {"a": 100}}]).data["data"]
        BizOrder.objects.update(review="APPROVED")

        def ship(batch, quantity):
            done = self.post(self.boss, f"orders/{order['id']}/records/shipment/", {
                "shipped_on": day(0), "quantity": quantity, "batch": order["batches"][batch]["id"]})
            self.assertEqual(done.status_code, 200, done.data)
            row = self.board(self.boss)["orders"][0]
            return row["batch"], row["steps"]["ship"]["state"], row["steps"]["ship"]["late"]

        self.assertEqual(ship(0, 3), (1, "now", True))
        self.assertEqual(ship(0, 400), (2, "now", False))
        self.assertEqual(ship(1, 100), (None, "done", False))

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
        self.assertEqual([(row["name"], Decimal(row["amount"]), row["orders"]) for row in board["suppliers"]],
                         [("一号工厂有限公司", Decimal("10002"), 2)])

    def test_only_own_orders_and_only_with_permission(self):
        mine = self.person("业务甲", OWN_ORDER)
        self.make(self.boss, "T1")
        self.make(mine, "T2")
        board = self.board(mine)
        self.assertEqual(([row["order_no"] for row in board["orders"]], board["active"]["count"], board["scope"]), (["T2"], 1, "OWN"))
        self.assertEqual(self.board(self.boss)["scope"], "ALL")
        self.assertEqual(self.person("只管供应商", SUPPLIER).get(f"{ROOT}orders/workbench/").status_code, 403)
