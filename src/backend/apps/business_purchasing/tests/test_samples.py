from io import BytesIO

from openpyxl import load_workbook

from apps.business_purchasing.models import BizSample, BizSupplier

from .support import OWN_ORDER, ROOT
from .test_money import TODAY, MoneyCase


class SampleTests(MoneyCase):
    def data(self, **changes):
        return {"sample_no": "ys001", "name": "躺椅", "supplier": str(self.supplier.pk), "quantity": 2, "fee": "300", "due_on": "2027-01-10", **changes}

    def create(self, client=None, **changes):
        done = self.post(client or self.follower, "samples/", self.data(**changes))
        self.assertEqual(done.status_code, 201, done.data)
        return done.data["data"]

    def edit(self, sample, **changes):
        current = self.follower.get(f"{ROOT}samples/{sample['id']}/")
        data = current.data["data"]
        body = {name: data[name] for name in ("sample_no", "name", "supplier", "quantity", "fee", "ordered_on", "due_on", "is_ordered", "refund",
                                              "refunded_on", "remark", "model_no", "coating", "packing", "specification", "print_note")}
        body["offset_order"] = data["offset_order"] and data["offset_order"]["id"]
        return self.post(self.follower, f"samples/{sample['id']}/", {**body, **changes}, etag=current["ETag"], method="put")

    def pay_fee(self, sample):
        done = self.post(self.follower, f"samples/{sample['id']}/payments/")
        self.assertEqual(done.status_code, 200, done.data)
        payment = str(BizSample.objects.get(pk=sample["id"]).payments.first().pk)
        self.act(self.boss, payment, "approve")
        self.assertEqual(self.act(self.finance, payment, "pay", paid_on=TODAY).status_code, 200)
        return payment

    def test_fee_then_order_then_refund_is_due(self):
        sample = self.create()
        self.assertEqual((sample["sample_no"], sample["allowed_actions"]), ("YS001", ["edit", "delete", "apply"]))
        self.assertEqual(self.edit(sample, refund="WAITING", is_ordered=True).status_code, 400)
        self.pay_fee(sample)
        self.assertEqual(self.post(self.follower, f"samples/{sample['id']}/payments/").status_code, 409)
        ordered = self.edit(sample, is_ordered=True).data["data"]
        self.assertEqual((str(ordered["fee_paid_on"]), ordered["refund"]), (TODAY, "WAITING"))
        self.assertEqual(self.edit(sample, is_ordered=False).data["data"]["refund"], "")
        self.assertEqual(self.edit(sample, is_ordered=True, refund="NOT_NEEDED").data["data"]["refund"], "NOT_NEEDED")
        done = self.edit(sample, refund="REFUNDED").data["data"]
        self.assertEqual((done["refund_label"], str(done["refunded_on"])), ("已退", TODAY))

    def test_ordered_before_the_fee_is_paid(self):
        sample = self.create(is_ordered=True)
        payment = self.pay_fee(sample)
        self.assertEqual(BizSample.objects.get().refund, "WAITING")
        self.assertEqual(self.act(self.finance, payment, "undo").status_code, 200)
        self.assertEqual(BizSample.objects.get().refund, "")

    def test_fee_is_taken_off_an_order_and_put_back(self):
        sample, order = self.create(), self.signed(self.follower)
        payment = self.pay_fee(sample)
        self.assertEqual([row["id"] for row in self.follower.get(f"{ROOT}samples/{sample['id']}/offset-orders/").data["data"]], [order])
        self.assertEqual(self.edit(sample, refund="OFFSET").status_code, 400)
        self.assertEqual(self.edit(sample, refund="OFFSET", offset_order=order).data["data"]["offset_order"]["order_no"], "T26001")
        detail = self.order(self.follower, order)
        self.assertEqual((detail["money"]["owing"], detail["adjustments"][0]["fixed"]), ("4701.00", True))
        self.assertEqual(self.follower.delete(f"{ROOT}orders/{order}/records/adjustment/{detail['adjustments'][0]['id']}/").status_code, 409)
        self.assertEqual(self.act(self.finance, payment, "undo").status_code, 409)
        self.assertEqual(self.edit(sample, remark="只改说明").status_code, 200)
        self.assertEqual(self.edit(sample, refund="WAITING", offset_order=None).status_code, 200)
        self.assertEqual(self.order(self.follower, order)["money"]["owing"], "5001.00")

    def test_fee_cannot_go_to_another_suppliers_order(self):
        sample, order = self.create(), self.signed(self.follower)
        self.pay_fee(sample)
        BizSample.objects.update(supplier=BizSupplier.objects.create(full_name="二号工厂"))
        self.assertEqual(self.edit(sample, refund="OFFSET", offset_order=order).status_code, 400)

    def test_fee_is_locked_once_applied(self):
        sample = self.create()
        self.post(self.follower, f"samples/{sample['id']}/payments/")
        self.assertEqual(self.edit(sample, fee="200").status_code, 409)
        self.assertEqual(self.edit(sample, remark="说明").status_code, 200)
        etag = self.follower.get(f"{ROOT}samples/{sample['id']}/")["ETag"]
        self.assertEqual(self.post(self.follower, f"samples/{sample['id']}/", etag=etag, method="delete").status_code, 204)

    def test_free_samples_and_missing_supplier(self):
        self.assertNotIn("apply", self.create(fee="0")["allowed_actions"])
        nobody = self.create(supplier=None)
        self.assertEqual(self.post(self.follower, f"samples/{nobody['id']}/payments/").status_code, 400)

    def test_own_scope_filters_and_export(self):
        sales = self.person("业务乙", OWN_ORDER)
        self.create(sales, sample_no="A1", is_ordered=True)
        self.create(sample_no="B1")
        self.assertEqual([row["sample_no"] for row in sales.get(f"{ROOT}samples/").data["data"]], ["A1"])
        self.assertEqual([row["sample_no"] for row in self.follower.get(f"{ROOT}samples/?ordered=OPEN").data["data"]], ["B1"])
        self.assertEqual(len(self.follower.get(f"{ROOT}samples/?fee=UNPAID").data["data"]), 2)
        rows = list(load_workbook(BytesIO(self.follower.get(f"{ROOT}samples/export/?ordered=YES").content)).active.values)
        self.assertEqual((rows[1][0], rows[1][6], rows[1][9]), ("A1", 300, "是"))

    def test_sheet_for_the_factory(self):
        image = self.upload(self.follower).data["data"]["id"]
        sample = self.create(ordered_on="2026-12-29", coating="黑色", packing="单个纸箱", specification="1. 材质：600D\n2. 尺寸：95*55", image_ids=[image])
        pdf = self.follower.get(f"{ROOT}samples/{sample['id']}/sheet/pdf/")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        sheet = load_workbook(BytesIO(self.follower.get(f"{ROOT}samples/{sample['id']}/sheet/xlsx/").content)).active
        self.assertEqual((sheet["A1"].value, sheet["A2"].value, sheet["B4"].value, sheet["D4"].value), ("样品生产任务单", "下单日期：2026年12月29日", "躺椅", "黑色"))
        self.assertIn("600D", sheet["C5"].value)
        long = self.create(specification="很长的规格说明。" * 600)
        self.assertEqual(self.follower.get(f"{ROOT}samples/{long['id']}/sheet/pdf/").status_code, 200)
