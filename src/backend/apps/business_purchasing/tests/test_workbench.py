from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.business_purchasing.models import BizOrder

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

    def test_deliveries_nearest_first_and_undated_last(self):
        self.make(self.boss, "T3", delivery_on=str(self.today + timedelta(days=20)))
        self.make(self.boss, "T4", delivery_kind="AFTER_READY", delivery_days=45, delivery_on=None)
        self.make(self.boss, "T1")
        self.create_order(self.boss, order_no="T9")
        board = self.board(self.boss)
        self.assertEqual([row["order_no"] for row in board["deliveries"]], ["T1", "T3", "T4"])
        self.assertIsNone(board["deliveries"][-1]["delivery_on"])
        self.assertEqual(board["active"], {"count": 3, "amount": "15003.00"})
        self.assertEqual([row["order_no"] for row in board["drafts"]["rows"]], ["T9"])

    def test_batches_show_the_earliest_one_not_shipped(self):
        def day(offset):
            return str(self.today + timedelta(days=offset))

        order = self.make(self.boss, "T1", signed_on=day(-30), delivery_kind="BATCHES", batches=[
            {"delivery_on": day(-3), "quantities": {"a": 100, "b": 300, "c": 3}}, {"delivery_on": day(9), "quantities": {"a": 100}}]).data["data"]

        def ship(batch, quantity):
            done = self.post(self.boss, f"orders/{order['id']}/records/shipment/", {
                "shipped_on": day(0), "quantity": quantity, "batch": order["batches"][batch]["id"]})
            self.assertEqual(done.status_code, 200, done.data)
            return [(row["batch"], row["quantity"]) for row in self.board(self.boss)["deliveries"]]

        self.assertEqual(ship(0, 3), [(1, 400)])
        self.assertEqual(ship(0, 400), [(2, 100)])
        self.assertEqual(ship(1, 100), [])

    def test_money_and_invoices(self):
        order = self.make(self.boss, "T1").data["data"]["id"]
        BizOrder.objects.update(review="APPROVED")
        self.post(self.boss, f"orders/{order}/payments/", {"kind": "DEPOSIT", "amount": "1000.20"})
        self.post(self.boss, f"orders/{order}/records/shipment/", {"shipped_on": str(self.today - timedelta(days=4)), "quantity": 503})
        board = self.board(self.boss)
        self.assertEqual(board["payments"]["pending"], {"count": 1, "amount": "1000.20"})
        self.assertEqual((board["uninvoiced"]["count"], board["uninvoiced"]["rows"][0]["days"], board["deliveries"]), (1, 4, []))

    def test_who_is_each_order_waiting_for(self):
        order = self.make(self.boss, "T1")
        self.post(self.boss, "orders/", {"order_no": "T0", "purchaser": str(self.boss.employee.pk)})
        self.post(self.boss, "orders/", {"order_no": "T00"})
        board = self.board(self.boss)
        self.assertEqual([board[name]["count"] for name in ("no_supplier", "unsigned", "reviewing", "drafts")], [1, 1, 0, 1])
        self.assertEqual((board["unsigned"]["rows"][0]["days"], board["unsigned"]["rows"][0]["note"]), (0, ""))
        BizOrder.objects.filter(pk=order.data["data"]["id"]).update(order_no="T1A", updated_at=timezone.now() + timedelta(minutes=1))
        self.assertEqual(self.board(self.boss)["unsigned"]["rows"][0]["note"], "合同改过，要重出")
        BizOrder.objects.filter(order_no="T1A").update(order_no="T1", review="REJECTED")
        self.assertEqual(self.board(self.boss)["unsigned"]["rows"][0]["note"], "审核退回")
        BizOrder.objects.filter(order_no="T1").update(review="PENDING", review_sent_at=timezone.now())
        self.assertEqual([self.board(self.boss)[name]["count"] for name in ("unsigned", "reviewing")], [0, 1])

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
        self.assertEqual(([row["order_no"] for row in board["deliveries"]], board["active"]["count"], board["own_only"]), (["T2"], 1, True))
        self.assertFalse(self.board(self.boss)["own_only"])
        self.assertEqual(self.person("只管供应商", SUPPLIER).get(f"{ROOT}orders/workbench/").status_code, 403)
