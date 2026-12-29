from apps.audit.models import AuditLog
from apps.business_purchasing.models import (
    BizContractVersion, BizOrder, BizPayment, BizSample, BizShipment, BizSupplier, BuyerCompany,
)

from .support import OWN_ORDER, ROOT, SUPPLIER
from .test_money import TODAY, MoneyCase


class DeletionTests(MoneyCase):
    def remove(self, client, path):
        found = client.get(f"{ROOT}{path}")
        return self.post(client, path, etag=found["ETag"], method="delete")

    def test_order_goes_with_everything_on_it(self):
        pk = self.signed(self.follower)
        self.apply(self.follower, pk)
        self.record(self.follower, pk, "shipment", shipped_on=TODAY, quantity=5)
        self.record(self.follower, pk, "invoice", received_on=TODAY, amount="10")
        self.assertIn("delete", self.order(self.follower, pk)["allowed_actions"])
        self.assertEqual(self.remove(self.follower, f"orders/{pk}/").status_code, 204)
        for model in (BizOrder, BizPayment, BizShipment, BizContractVersion):
            self.assertFalse(model.objects.exists(), model)
        log = AuditLog.objects.get(object_type="BIZ_ORDER", action="DELETE")
        self.assertEqual((log.before_data["order_no"], log.before_data["shipments"][0]["quantity"], log.before_data["payments"][0]["amount"]), ("T26001", 5, "1000.20"))

    def test_batches_that_shipped(self):
        pk = self.signed(self.follower, delivery_kind="BATCHES", batches=[{"delivery_on": "2027-02-01", "quantities": {"a": 200, "b": 300, "c": 3}}])
        batch = self.order(self.follower, pk)["batches"][0]["id"]
        self.record(self.follower, pk, "shipment", shipped_on=TODAY, quantity=3, batch=batch)
        self.assertEqual(self.remove(self.follower, f"orders/{pk}/").status_code, 204)

    def test_paid_order_needs_finance_or_superuser(self):
        pk = self.signed(self.follower)
        self.paid(pk)
        self.assertNotIn("delete", self.order(self.follower, pk)["allowed_actions"])
        self.assertEqual(self.remove(self.follower, f"orders/{pk}/").status_code, 403)
        self.assertEqual(self.remove(self.person("超级管理员", superuser=True), f"orders/{pk}/").status_code, 204)

    def test_finished_and_cancelled_orders_too(self):
        for change in ("complete", "cancel"):
            pk = self.signed(self.follower)
            etag = self.follower.get(f"{ROOT}orders/{pk}/")["ETag"]
            self.assertEqual(self.post(self.follower, f"orders/{pk}/{change}/", {"reason": "x"}, etag=etag).status_code, 200)
            self.assertEqual(self.remove(self.follower, f"orders/{pk}/").status_code, 204)

    def test_other_peoples_orders_stay(self):
        pk = self.signed(self.follower)
        etag = self.follower.get(f"{ROOT}orders/{pk}/")["ETag"]
        self.assertEqual(self.post(self.person("业务乙", OWN_ORDER), f"orders/{pk}/", etag=etag, method="delete").status_code, 404)

    def test_sample_fee_taken_off_an_order(self):
        root, order = self.person("超级管理员", superuser=True), self.signed(self.follower)

        def offset_sample():
            data = {"sample_no": "YP1", "name": "躺椅", "supplier": str(self.supplier.pk), "fee": "300", "is_ordered": True}
            sample = self.post(self.follower, "samples/", data).data["data"]["id"]
            self.post(self.follower, f"samples/{sample}/payments/")
            payment = str(BizPayment.objects.get(sample=sample).pk)
            self.act(self.boss, payment, "approve")
            self.act(self.finance, payment, "pay", paid_on=TODAY)
            etag = self.follower.get(f"{ROOT}samples/{sample}/")["ETag"]
            saved = self.post(self.follower, f"samples/{sample}/", {**data, "refund": "OFFSET", "offset_order": order}, etag=etag, method="put")
            self.assertEqual(saved.status_code, 200, saved.data)
            return sample

        first = offset_sample()
        self.assertEqual(self.remove(self.follower, f"samples/{first}/").status_code, 403)
        self.assertEqual(self.remove(root, f"samples/{first}/").status_code, 204)
        self.assertEqual(self.order(self.follower, order)["money"]["owing"], "5001.00")
        second = offset_sample()
        self.assertEqual(self.remove(self.follower, f"orders/{order}/").status_code, 204)
        self.assertEqual(BizSample.objects.get(pk=second).refund, "WAITING")

    def test_suppliers_and_buyers_only_while_unused(self):
        keeper = self.person("采购", SUPPLIER)
        path = f"suppliers/{self.supplier.pk}/"
        order = self.signed(self.follower)
        self.assertIn("1 张订单", str(self.remove(keeper, path).data))
        manager = self.person("主管", {"manage_bizsettings": "MODULE"})

        def remove_buyer():
            etag = manager.get(f"{ROOT}settings/").data["data"]["buyers"][0]["etag"]
            return self.post(manager, f"buyers/{self.buyer.pk}/", etag=etag, method="delete").status_code

        self.assertEqual(remove_buyer(), 409)
        self.remove(self.follower, f"orders/{order}/")
        self.assertEqual((self.remove(keeper, path).status_code, remove_buyer()), (204, 204))
        self.assertFalse(BizSupplier.objects.exists() or BuyerCompany.objects.exists())
