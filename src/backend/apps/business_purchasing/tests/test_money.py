from datetime import timedelta
from io import BytesIO
from uuid import uuid4

from django.utils import timezone
from openpyxl import load_workbook

from apps.business_purchasing.models import BizApprover, BizOrder, BizPayment, BizSample, BizSupplier, BuyerCompany
from apps.core.api.concurrency import etag_for_instance

from .support import FINANCE, FOLLOWER, OWN_ORDER, PNG, ROOT, BusinessPurchasingCase

TODAY = str(timezone.localdate())


class MoneyCase(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.follower = self.person("跟单甲", FOLLOWER)
        self.boss = self.person("审批人", FOLLOWER)
        self.finance = self.person("财务", FINANCE)
        BizApprover.objects.create(employee=self.boss.employee)

    def apply(self, client, pk, kind="DEPOSIT", amount="1000.20", **extra):
        return self.post(client, f"orders/{pk}/payments/", {"kind": kind, "amount": amount, **extra})

    def act(self, client, payment, action, **data):
        etag = etag_for_instance(BizPayment.objects.get(pk=payment))
        return self.post(client, f"payments/{payment}/{action}/", data, etag=etag)

    def paid(self, pk, kind="DEPOSIT", amount="1000.20", paid_on=TODAY):
        done = self.apply(self.follower, pk, kind, amount)
        self.assertEqual(done.status_code, 200, done.data)
        payment = done.data["data"]["payments"][0]["id"]
        self.assertEqual(self.act(self.boss, payment, "approve").status_code, 200)
        done = self.act(self.finance, payment, "pay", paid_on=paid_on)
        self.assertEqual(done.status_code, 200, done.data)
        return payment

    def record(self, client, pk, kind, **data):
        return self.post(client, f"orders/{pk}/records/{kind}/", data)

    def row(self, pk):
        return next(row for row in self.follower.get(f"{ROOT}orders/").data["data"] if row["id"] == pk)


class OrderMoneyTests(MoneyCase):
    def test_whole_life_of_an_order(self):
        pk = self.signed(self.follower)
        self.assertEqual((self.row(pk)["balance"], self.row(pk)["owing"], self.row(pk)["invoice"], self.row(pk)["difference"]), ("4000.80", "5001.00", "MISSING", None))
        self.paid(pk)
        self.assertEqual((str(self.row(pk)["deposit_paid_on"]), self.row(pk)["owing"]), (TODAY, "4000.80"))
        for quantity in (300, 200):
            self.assertEqual(self.record(self.follower, pk, "shipment", shipped_on=TODAY, quantity=quantity).status_code, 200)
        self.assertEqual((self.row(pk)["shipped"], self.row(pk)["difference"]), (500, -3))
        self.record(self.follower, pk, "adjustment", happened_on=TODAY, amount="-1.00", reason="少 3 个")
        self.assertEqual((self.row(pk)["balance"], self.row(pk)["owing"]), ("3999.80", "3999.80"))
        self.record(self.follower, pk, "invoice", received_on=TODAY, amount="3000")
        self.assertEqual(self.row(pk)["invoice"], "PART")
        self.record(self.follower, pk, "invoice", received_on=TODAY, amount="2000")
        self.assertEqual(self.row(pk)["invoice"], "RECEIVED")
        self.paid(pk, "BALANCE", "3999.80")
        row = self.row(pk)
        self.assertEqual((row["owing"], row["balance"], str(row["balance_paid_on"])), ("0.00", "3999.80", TODAY))
        detail = self.order(self.follower, pk)
        self.assertEqual(detail["unfinished"], ["出货比数量少 3"])
        response = self.follower.get(f"{ROOT}orders/{pk}/")
        self.assertEqual(self.post(self.follower, f"orders/{pk}/complete/", etag=response["ETag"]).status_code, 200)
        self.assertEqual(self.record(self.follower, pk, "shipment", shipped_on=TODAY, quantity=1).status_code, 409)

    def test_cannot_apply_for_more_than_is_owed(self):
        pk = self.signed(self.follower)
        self.assertEqual(self.apply(self.follower, pk, "BALANCE", "5001.01").status_code, 400)
        self.assertEqual(self.apply(self.follower, pk, "BALANCE", "4000").status_code, 200)
        refused = self.apply(self.follower, pk, "BALANCE", "1001.01")
        self.assertIn("1,001.00", str(refused.data))
        self.assertIn("4,000.00 已经申请", str(refused.data))
        self.assertEqual(self.apply(self.follower, pk, "BALANCE", "1001").status_code, 200)
        self.assertEqual(self.apply(self.follower, pk, "DEPOSIT", "0").status_code, 400)

    def test_same_submission_twice_applies_once(self):
        pk, key = self.signed(self.follower), uuid4()
        for _ in range(2):
            self.assertEqual(self.post(self.follower, f"orders/{pk}/payments/", {"kind": "DEPOSIT", "amount": "100"}, key=key).status_code, 200)
        self.assertEqual(BizPayment.objects.count(), 1)

    def test_who_may_approve_and_pay(self):
        pk = self.signed(self.follower)
        payment = self.apply(self.boss, pk).data["data"]["payments"][0]["id"]
        self.assertEqual(self.act(self.follower, payment, "approve").status_code, 403)
        self.assertEqual(self.act(self.boss, payment, "approve").status_code, 403)
        root = self.person("超级管理员", superuser=True)
        self.assertEqual(self.act(root, payment, "reject").status_code, 400)
        self.assertEqual(self.act(self.finance, payment, "pay", paid_on=TODAY).status_code, 409)
        self.assertEqual(self.act(root, payment, "approve").status_code, 200)
        self.assertEqual(self.act(root, payment, "approve").status_code, 409)
        self.assertEqual(self.act(self.follower, payment, "pay", paid_on=TODAY).status_code, 403)
        tomorrow = str(timezone.localdate() + timedelta(days=1))
        self.assertEqual(self.act(self.finance, payment, "pay", paid_on=tomorrow).status_code, 400)
        self.assertEqual(self.act(self.finance, payment, "pay", paid_on=TODAY).status_code, 200)
        self.assertEqual(self.act(self.follower, payment, "withdraw").status_code, 409)

    def test_own_scope_does_not_see_other_payments(self):
        self.apply(self.follower, self.signed(self.follower))
        sales = self.person("业务乙", OWN_ORDER)
        payment = self.apply(sales, self.signed(sales, order_no="T2")).data["data"]["payments"][0]
        self.assertEqual([row["source_no"] for row in sales.get(f"{ROOT}payments/").data["data"]], ["T2"])
        self.assertEqual(sales.get(f"{ROOT}payments/").data["counts"]["PENDING"], 1)
        self.assertEqual(self.boss.get(f"{ROOT}payments/").data["counts"]["PENDING"], 2)
        self.assertEqual(payment["payee"], {"holder": "", "bank": "", "number": "****3333"})
        self.assertEqual(self.boss.get(f"{ROOT}payments/").data["data"][0]["payee"]["number"], "0000111122223333")
        self.assertEqual(self.person("外人", {"view_bizsupplier": "MODULE"}).get(f"{ROOT}payments/").status_code, 403)

    def test_rejected_can_be_applied_again(self):
        pk = self.signed(self.follower)
        payment = self.apply(self.follower, pk).data["data"]["payments"][0]["id"]
        self.assertEqual(self.act(self.boss, payment, "reject", reason="金额不对").status_code, 200)
        self.assertEqual(self.boss.get(f"{ROOT}payments/?status=CLOSED").data["data"][0]["reason"], "金额不对")
        self.assertEqual(self.apply(self.follower, pk).status_code, 200)

    def test_missing_account_is_filled_while_applying(self):
        BizSupplier.objects.update(account_holder="", account_bank="", account_number="")
        pk = self.signed(self.follower)
        self.assertIn("account", str(self.apply(self.follower, pk).data))
        account = {"holder": "一号", "bank": "测试银行", "number": "9999000011112222"}
        self.assertEqual(self.apply(self.follower, pk, account=account).status_code, 200)
        self.assertEqual(BizSupplier.objects.get().account_number, "9999000011112222")
        self.assertEqual(self.apply(self.follower, pk, amount="1", account=account).status_code, 400)

    def test_undo_a_wrong_payment(self):
        pk = self.signed(self.follower)
        payment = self.paid(pk)
        self.assertEqual(self.act(self.finance, payment, "undo").status_code, 200)
        money = self.order(self.follower, pk)["money"]
        self.assertEqual((money["paid"], money["owing"], money["available"]), ("0.00", "5001.00", "4000.80"))
        self.assertEqual(self.act(self.finance, payment, "pay", paid_on=TODAY).status_code, 200)

    def test_cancelled_after_deposit_and_refunded(self):
        pk = self.signed(self.follower)
        waiting = self.apply(self.follower, pk).data["data"]["payments"][0]["id"]
        etag = self.follower.get(f"{ROOT}orders/{pk}/")["ETag"]
        self.assertEqual(self.post(self.follower, f"orders/{pk}/cancel/", {"reason": "客户不要了"}, etag=etag).status_code, 409)
        self.act(self.boss, waiting, "approve")
        self.act(self.finance, waiting, "pay", paid_on=TODAY)
        self.assertEqual(self.post(self.follower, f"orders/{pk}/cancel/", {"reason": "客户不要了"}, etag=etag).status_code, 200)
        self.assertEqual(self.record(self.follower, pk, "refund", happened_on=TODAY, amount="1000.20", reason="退定金").status_code, 404)
        self.assertEqual(self.record(self.finance, pk, "refund", happened_on=TODAY, amount="1000.20", reason="退定金").status_code, 200)
        money = self.order(self.follower, pk)["money"]
        self.assertEqual((money["payable"], money["paid"], money["refunded"], money["owing"]), ("0.00", "1000.20", "1000.20", "0.00"))

    def test_changing_the_order_while_a_payment_is_waiting(self):
        created = self.create_order(self.follower, signed_on="2026-01-01")
        pk = created.data["data"]["id"]
        self.post(self.follower, f"orders/{pk}/contracts/", etag=created["ETag"])
        BizOrder.objects.update(review="APPROVED")
        self.apply(self.follower, pk, "BALANCE", "5001")
        current = self.follower.get(f"{ROOT}orders/{pk}/")
        products = [{**product, "image_ids": [], "lines": [{**line, "color_image_id": None} for line in product["lines"]]} for product in current.data["data"]["products"]]
        products[0]["lines"][0]["quantity"] = 100
        self.assertEqual(self.save(self.follower, current, products=products).status_code, 409)
        other = BizSupplier.objects.create(full_name="二号工厂")
        self.assertEqual(self.save(self.follower, current, supplier=str(other.pk)).status_code, 409)
        self.assertEqual(self.save(self.follower, current, internal_note="可以改").status_code, 200)
        self.assertEqual(self.record(self.follower, pk, "adjustment", happened_on=TODAY, amount="-1", reason="扣").status_code, 400)

    def test_batches_need_a_batch_and_shipped_ones_stay(self):
        pk = self.signed(self.follower, delivery_kind="BATCHES", batches=[
            {"delivery_on": "2027-02-01", "quantities": {"a": 100, "b": 300, "c": 3}}, {"delivery_on": "2027-01-20", "quantities": {"a": 100}}])
        self.assertEqual(self.record(self.follower, pk, "shipment", shipped_on=TODAY, quantity=1).status_code, 400)
        batch = self.order(self.follower, pk)["batches"][0]["id"]
        done = self.record(self.follower, pk, "shipment", shipped_on=TODAY, quantity=3, batch=batch).data["data"]
        self.assertEqual((done["shipments"][0]["batch"], done["shipments"][0]["by"], done["batch_progress"][0]["shipped"]), (1, "跟单甲", 3))
        current = self.follower.get(f"{ROOT}orders/{pk}/")
        self.assertEqual(self.save(self.follower, current, batches=[]).status_code, 409)
        self.assertEqual(self.save(self.follower, current, delivery_kind="DATE", delivery_on="2027-02-01").status_code, 409)
        self.follower.delete(f"{ROOT}orders/{pk}/records/shipment/{done['shipments'][0]['id']}/")
        self.assertEqual(self.save(self.follower, current, delivery_kind="DATE", delivery_on="2027-02-01").status_code, 200)

    def test_untaxed_orders_have_no_invoice(self):
        pk = self.signed(self.follower, taxed=False)
        self.assertEqual(self.row(pk)["invoice"], "UNTAXED")
        self.assertEqual(self.record(self.follower, pk, "invoice", received_on=TODAY, amount="1").status_code, 400)

    def test_filters_and_export(self):
        paid, plain = self.signed(self.follower), self.signed(self.follower, order_no="T2", taxed=False)
        self.create_order(self.follower, order_no="草稿")
        self.paid(paid)

        def listed(query):
            return {row["id"] for row in self.follower.get(f"{ROOT}orders/?{query}").data["data"]}

        self.assertEqual(listed("payment=DEPOSIT_DUE"), {plain})
        self.assertEqual(listed("payment=OWING"), {paid, plain})
        self.assertEqual(listed("payment=SETTLED"), set())
        self.assertEqual(listed("invoice=MISSING"), {paid})
        self.assertEqual(listed("invoice=UNTAXED&payment=OWING"), {plain})
        sheet = load_workbook(BytesIO(self.follower.get(f"{ROOT}orders/export/?q=T26001").content)).active
        rows = list(sheet.values)
        self.assertEqual(len(rows), 2)
        found = dict(zip(rows[0], rows[1]))
        self.assertEqual((found["订单编号"], found["总金额"], found["定金金额"], found["余款金额"]), ("T26001", 5001, 1000.2, 4000.8))
        self.assertEqual(found["定金付款日期"].date().isoformat(), TODAY)

    def test_receipts_are_visible_to_the_people_on_the_order(self):
        pk = self.signed(self.follower)
        payment = self.apply(self.follower, pk).data["data"]["payments"][0]["id"]
        self.act(self.boss, payment, "approve")
        receipt = self.upload(self.finance, "回单.png", PNG).data["data"]
        self.act(self.finance, payment, "pay", paid_on=TODAY, file_ids=[receipt["id"]])
        self.assertEqual(self.follower.get(receipt["url"]).status_code, 200)
        self.assertEqual(self.person("业务乙", OWN_ORDER).get(receipt["url"]).status_code, 404)

    def test_approvers_are_set_in_settings(self):
        manager = self.person("主管", {"manage_bizsettings": "MODULE"})
        one, two, payer = (str(self.person(name).employee.pk) for name in ("初审", "终审", "付款"))
        wanted = {"steps": [[one], [], [two]], "payers": [payer]}
        self.assertEqual(self.post(manager, "approvers/", wanted, method="put").status_code, 200)
        self.assertEqual(manager.get(f"{ROOT}settings/").data["data"]["approvers"], {"steps": [[one], [two]], "payers": [payer]})
        self.assertEqual(self.post(self.follower, "approvers/", {"steps": [], "payers": []}, method="put").status_code, 403)


class ApprovalStepTests(MoneyCase):
    """王会计核对、定哪家付 → 老板 → 出纳付款；和客户在钉钉里走的一样。"""

    def setUp(self):
        super().setUp()
        BizApprover.objects.all().delete()
        self.first, self.last, self.cashier = self.person("会计"), self.person("老板"), self.person("出纳")
        for step, client in ((1, self.first), (2, self.last), (0, self.cashier)):
            BizApprover.objects.create(step=step, employee=client.employee)
        self.other = BuyerCompany.objects.create(full_name="乙公司", short_name="乙")
        self.pk = self.signed(self.follower)
        self.payment = self.apply(self.follower, self.pk).data["data"]["payments"][0]["id"]

    def line(self):
        payment = next(row for row in self.order(self.follower, self.pk)["payments"] if row["id"] == self.payment)
        return payment["status"], [(row["state"], row["who"]) for row in payment["steps"]]

    def titles(self, client):
        return [row["title"] for row in client.get("/api/v1/notifications/inbox/").data["data"]]

    def test_one_after_another(self):
        self.assertEqual(self.line(), ("PENDING", [("now", ["会计"]), ("later", ["老板"])]))
        self.assertEqual(self.order(self.follower, self.pk)["payments"][0]["cashiers"], ["出纳"])
        self.assertEqual((self.titles(self.first), self.titles(self.last)), (["T26001 的定金 1,000.20 等你审批"], []))
        self.assertEqual(self.act(self.last, self.payment, "approve").status_code, 403)
        done = self.act(self.first, self.payment, "approve", payer=str(self.other.pk))
        self.assertEqual((done.data["data"]["status"], done.data["data"]["payer"]["name"]), ("PENDING", "乙"))
        self.assertEqual(self.line(), ("PENDING", [("done", ["会计"]), ("now", ["老板"])]))
        self.assertEqual(self.act(self.first, self.payment, "approve").status_code, 403)
        self.assertEqual(self.titles(self.last), ["T26001 的定金 1,000.20 等你审批"])
        self.assertEqual(self.act(self.last, self.payment, "approve").data["data"]["status"], "APPROVED")
        self.assertEqual(self.titles(self.cashier), ["T26001 的定金 1,000.20 可以付款了"])
        # 选进付款名单就能登记，不用再开权限；看得到完整账号
        waiting = self.cashier.get(f"{ROOT}payments/?status=APPROVED").data["data"][0]
        self.assertEqual((waiting["allowed_actions"], waiting["payee"]["number"], waiting["payer"]["name"]), (["pay"], "0000111122223333", "乙"))
        self.assertEqual(self.act(self.cashier, self.payment, "pay", paid_on=TODAY, file_ids=[]).data["data"]["status"], "PAID")
        self.assertIn("T26001 的定金 1,000.20 已经付了", self.titles(self.follower))

    def test_my_todos_go_from_one_to_the_next(self):
        """“我的待办”里等我批的付款：只在轮到的那一级，批完到下一级；申请的人、付款的人没有。"""
        def todo(client):
            return next((row for row in client.get("/api/v1/my-todos/").data["data"]["groups"] if row["label"] == "等我批的付款"), None)

        found = todo(self.first)
        self.assertEqual((found["count"], found["path"], found["rows"]), (1, "/business-purchasing/payments", [
            {"number": "T26001", "title": "定金 1,000.20", "note": f"{self.follower.employee.display_name} 申请的", "path": "/business-purchasing/payments"}]))
        self.assertEqual([todo(client) for client in (self.last, self.cashier, self.follower)], [None] * 3)
        self.act(self.first, self.payment, "approve")
        self.assertEqual((todo(self.first), todo(self.last)["count"]), (None, 1))
        self.act(self.last, self.payment, "approve")
        self.assertIsNone(todo(self.last))

    def test_who_approves_can_open_the_contract(self):
        self.assertEqual(self.first.get(f"{ROOT}orders/{self.pk}/").status_code, 403)
        checker = self.person("只看自己的", {"view_bizorder": "OWN"})
        self.assertEqual(checker.get(f"{ROOT}orders/{self.pk}/").status_code, 404)
        BizApprover.objects.create(step=1, employee=checker.employee)
        self.assertEqual(self.order(checker, self.pk)["supplier"], str(self.supplier.pk))
        untouched = self.signed(self.follower, order_no="T26002")
        self.assertEqual(checker.get(f"{ROOT}orders/{untouched}/").status_code, 404)

    def test_sent_back_from_either_step(self):
        self.act(self.first, self.payment, "approve")
        self.assertEqual(self.act(self.last, self.payment, "reject", reason="金额不对").data["data"]["status"], "REJECTED")
        self.assertEqual(self.line(), ("REJECTED", [("done", ["会计"]), ("rejected", ["老板"])]))
        self.assertIn("T26001 的定金 1,000.20 被退回了", self.titles(self.follower))
        self.payment = self.apply(self.follower, self.pk).data["data"]["payments"][0]["id"]
        self.assertEqual(self.line()[1][0], ("now", ["会计"]))

    def test_pays_from_the_company_on_the_contract_unless_changed(self):
        done = self.act(self.first, self.payment, "approve")
        self.assertEqual(done.data["data"]["payer"]["id"], str(self.buyer.pk))

    def test_nobody_approves_their_own(self):
        BizPayment.objects.update(applied_by=self.first.employee)
        self.assertEqual(self.act(self.first, self.payment, "approve").status_code, 403)

    def test_fewer_steps_do_not_leave_one_stuck(self):
        self.act(self.first, self.payment, "approve")
        manager = self.person("主管", {"manage_bizsettings": "MODULE"})
        self.post(manager, "approvers/", {"steps": [[str(self.last.employee.pk)]], "payers": []}, method="put")
        self.assertEqual(self.act(self.last, self.payment, "approve").data["data"]["status"], "APPROVED")

    def test_sample_fees_go_straight_to_the_cashier(self):
        sample = BizSample.objects.create(sample_no="YP1", name="样椅", supplier=self.supplier, fee="50", purchaser=self.follower.employee, created_by=self.follower.employee)
        self.assertEqual(self.post(self.follower, f"samples/{sample.pk}/payments/", {}).status_code, 200)
        self.assertIn("YP1 的样品费 50.00 可以付款了", self.titles(self.cashier))
