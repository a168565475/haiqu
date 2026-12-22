from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleActionGrant
from apps.finance.models import FinanceAccount, SupplierOffset
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier, SupplierPaymentTerm

from .test_supplier_ledger import SupplierLedgerFixture


class ApClosureFixture(SupplierLedgerFixture):
    api = "/api/v1/finance/"

    def setUp(self):
        super().setUp()
        self.grant("finance", "view_supplierledger", "view_supplierpayment", "add_supplierpaymentapplication",
                   "add_supplierpayment", "view_purchasepayable", "add_purchasepayable",
                   "change_purchasepayable", "confirm_purchasepayable")
        self.account = FinanceAccount.objects.create(
            account_type="银行", code="GUARD-TEST", category="基本户", name="测试付款账户", account_number="000020",
            currency=self.currency, created_by_employee=self.employee, updated_by_employee=self.employee,
        )

    def ok(self, response, status=201):
        self.assertEqual(response.status_code, status, response.data)
        return response.data["data"]

    def conflict(self, response, code):
        self.assertEqual(response.status_code, 409, response.data)
        self.assertIn(code, str(response.data))

    def warehouse_bill(self, index=1, day=date(2026, 10, 31)):
        payable, _, _ = self.receive(index, day=day, count=1)
        url, etag = self.price(payable)
        return payable, url, etag

    def confirmed_warehouse(self, day=date(2026, 10, 31)):
        payable, url, etag = self.warehouse_bill(day=day)
        self.ok(self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=etag), 200)
        return str(payable.pk)

    def manual(self, *, document="", confirm=True, item="钢管 1", day="2026-10-31"):
        return self.client.post(self.api + "manual-payables/", {
            "request_key": str(uuid4()), "supplier_id": str(self.supplier.pk), "business_date": day,
            "document_number": document, "confirm": confirm,
            "lines": [{"line_number": 1, "item_name": item, "quantity": "125", "unit": "KG", "unit_price": "4"}],
        }, format="json")

    def adjust(self, amount):
        return self.ok(self.client.post(self.api + "payable-adjustments/", {
            "supplier_id": str(self.supplier.pk), "business_date": "2026-11-03", "amount": amount,
            "reason_kind": "DEDUCTION", "reason": "质量扣款",
        }, format="json"))

    def opening(self, amount="1000.00", direction="PAYABLE", cut_off="2026-09-30"):
        return self.ok(self.client.post(self.api + "opening-payables/", {
            "supplier_id": str(self.supplier.pk), "direction": direction, "cut_off_date": cut_off, "amount": amount,
        }, format="json"))

    def apply(self, *lines):
        return self.client.post(self.api + "supplier-payment-applications/", {
            "supplier_id": str(self.supplier.pk), "applied_on": "2026-11-06", "payee": "测试收款人",
            "lines": [{"payable_id": pk, "amount": amount} for pk, amount in lines],
        }, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()))

    def pay(self, amount, application, **extra):
        options = self.ok(self.client.get(self.api + "supplier-payments/payment-options/"), 200)
        account = next(row for row in options["accounts"] if row["id"] == str(self.account.pk))
        return self.client.post(self.api + "supplier-payments/", {
            "supplier_id": str(self.supplier.pk), "application_id": application, "account_id": account["id"],
            "nature": "GOODS", "paid_on": "2026-11-10", "payee": "测试收款人", "amount": amount, "voucher": "GUARD", **extra,
        }, format="json", HTTP_IF_MATCH=account["etag"], HTTP_IDEMPOTENCY_KEY=str(uuid4()))

    def eligible(self):
        months = self.ok(self.client.get(self.api + "supplier-payment-applications/eligible-payables/",
                                         {"supplier_id": str(self.supplier.pk)}), 200)
        return {row["id"]: Decimal(row["requestable_amount"]) for month in months for row in month["payables"]}

    def cover(self, manual_id):
        url = f"{self.api}manual-payables/{manual_id}/"
        row, = self.ok(self.client.get(url + "reconciliation/"), 200)
        self.ok(self.client.post(url + "reconcile/", {
            "manual_line_id": row["manual_line_id"], "warehouse_line_id": row["warehouse_line_id"],
            "warehouse_etag": row["warehouse_etag"], "decision": "COVER", "quantity": "125", "amount": "500",
        }, format="json", HTTP_IF_MATCH=row["manual_etag"]), 200)


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class ApClosureGuardTests(ApClosureFixture, APITestCase):
    def test_deductions_cap_both_application_and_later_payment(self):
        payable = self.confirmed_warehouse()
        self.adjust("-100.00")
        self.conflict(self.apply((payable, "500.00")), "PARTY_NET_AMOUNT_EXCEEDED")
        application = self.ok(self.apply((payable, "400.00")))["id"]
        self.adjust("-50.00")
        self.conflict(self.pay("400.00", application), "PARTY_NET_AMOUNT_EXCEEDED")
        self.ok(self.pay("350.00", application))

    def test_covered_manual_payable_cannot_be_paid_a_second_time(self):
        manual = self.ok(self.manual(document="CLRK-LEDGER-1"))["id"]
        payable, url, _ = self.warehouse_bill()
        self.cover(manual)
        etag = self.client.get(url)["ETag"]
        self.ok(self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=etag), 200)
        self.assertEqual(self.eligible(), {str(payable.pk): Decimal("500.00")})
        self.conflict(self.apply((manual, "500.00")), "APPLICATION")
        self.ok(self.apply((str(payable.pk), "500.00")))
        detail = self.ok(self.client.get(f"{self.api}manual-payables/{manual}/"), 200)
        self.assertEqual((detail["payment_status"], detail["paid_amount"], detail["remaining_amount"]),
                         ("PAID", "0.00", "0.00"))

    def test_warehouse_bill_found_after_manual_was_paid_is_not_payable_again(self):
        manual = self.ok(self.manual(document="CLRK-LEDGER-1"))["id"]
        application = self.ok(self.apply((manual, "500.00")))["id"]
        self.ok(self.pay("500.00", application, auto_offset=True))
        payable, url, _ = self.warehouse_bill()
        self.cover(manual)
        etag = self.client.get(url)["ETag"]
        self.ok(self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=etag), 200)
        self.conflict(self.apply((str(payable.pk), "500.00")), "PARTY_NET_AMOUNT_EXCEEDED")

    def test_one_step_confirm_follows_role_grants(self):
        confirm = Permission.objects.get(content_type__app_label="finance", codename="confirm_purchasepayable")
        # 只留角色授权，不留 Django 组权限。
        self.role.auth_group.permissions.remove(confirm)
        self.assertEqual(self.ok(self.manual())["status"], "CONFIRMED")
        RoleActionGrant.objects.filter(role=self.role, permission=confirm).delete()
        self.assertEqual(self.manual().status_code, 403)
        self.assertEqual(self.ok(self.manual(confirm=False))["status"], "DRAFT")

    def test_opening_in_an_application_cannot_be_voided(self):
        opening = self.opening()
        application = self.ok(self.apply((opening["id"], "600.00")))["id"]
        url = f"{self.api}opening-payables/{opening['id']}/"
        void = lambda: self.client.post(url + "void/", {"reason": "录错"}, format="json",
                                        HTTP_IF_MATCH=self.client.get(url)["ETag"])
        self.conflict(void(), "OPENING_HAS_APPLICATION")
        self.grant("finance", "withdraw_supplierpaymentapplication")
        target = f"{self.api}supplier-payment-applications/{application}/"
        self.ok(self.client.post(target + "withdraw/", {"reason": "重做"}, format="json",
                                 HTTP_IF_MATCH=self.client.get(target)["ETag"]), 200)
        self.assertEqual(self.ok(void(), 200)["status"], "VOID")

    def test_ledger_detail_adds_up_to_monthly_totals(self):
        self.opening()
        self.opening("80.00", "PREPAYMENT")
        self.ok(self.manual(item="打包带"))
        self.confirmed_warehouse()
        self.adjust("-100.00")
        for month, expected in (("2026-09", "1000.00"), ("2026-10", "1000.00"), ("2026-11", "-100.00")):
            summary, = self.get_data(month=month, supplier_id=self.supplier.pk)["data"]
            rows = self.get_data("entries/", month=month, supplier_id=self.supplier.pk)["data"]
            self.assertEqual(sum(Decimal(row["amount"] or 0) for row in rows), Decimal(expected))
            self.assertEqual(Decimal(summary["current_amount"]), Decimal(expected))
        self.assertEqual({row["entry_kind"] for row in rows}, {"ADJUSTMENT"})

    def test_every_payable_kind_is_offered_for_manual_offset_and_due_details(self):
        self.grant("finance", "add_supplieroffset")
        SupplierPaymentTerm.objects.create(supplier=self.supplier, months=1, effective_month=date(2026, 12, 1),
                                           basis="测试账期", recorded_by_employee=self.employee)
        ids = {self.opening()["id"], self.ok(self.manual(item="打包带", day="2026-12-01"))["id"],
               self.confirmed_warehouse(date(2026, 12, 1))}
        application = self.ok(self.apply(*((pk, "100.00") for pk in sorted(ids))))["id"]
        payment = self.ok(self.pay("300.00", application))["id"]
        options = self.ok(self.client.get(self.root + "offset-payables/", {"payment_id": payment}), 200)
        self.assertEqual({row["id"] for row in options}, ids)
        query = {"month": "2027-06", "supplier_id": str(self.supplier.pk)}
        summary, = self.ok(self.client.get(self.api + "supplier-payments/due-payables/", query), 200)
        details = self.ok(self.client.get(self.api + "supplier-payments/due-payable-details/", query), 200)
        self.assertEqual({row["id"] for row in details}, ids)
        self.assertEqual(sum(Decimal(row["requestable_amount"]) for row in details), Decimal(summary["due_total"]))

    def test_backdated_payment_is_offset_no_earlier_than_confirmation(self):
        manual = self.ok(self.manual())["id"]
        application = self.ok(self.apply((manual, "500.00")))["id"]
        self.ok(self.pay("500.00", application, auto_offset=True))
        self.assertEqual(SupplierOffset.objects.get().business_date, timezone.localdate())

    def test_ledger_filters_by_party_type_and_balance_before_paging(self):
        factory = OutsourcingFactory.objects.create(
            factory_number="JG-GUARD", name="测试加工厂", payment_cycle="MONTHLY",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        settled = Supplier.objects.create(supplier_number="GYS98009", supplier_name="已结清供应商", supplier_type="MATERIAL")
        self.opening()
        for party, amount in (({"factory_id": str(factory.pk)}, "50.00"), ({"supplier_id": str(settled.pk)}, "30.00"),
                              ({"supplier_id": str(settled.pk)}, "-30.00")):
            self.ok(self.client.post(self.api + "payable-adjustments/", {
                **party, "business_date": "2026-10-20", "amount": amount, "reason_kind": "OTHER", "reason": "测试",
            }, format="json"))

        def names(**query):
            page = self.get_data(month="2026-10", **query)
            self.assertEqual(page["meta"]["total"], len(page["data"]))
            return {row["supplier_name"] for row in page["data"]}

        self.assertEqual(names(), {"原供应商名", "测试加工厂", "已结清供应商"})
        self.assertEqual(names(with_balance="true"), {"原供应商名", "测试加工厂"})
        self.assertEqual(names(party_type="SUPPLIER"), {"原供应商名", "已结清供应商"})
        self.assertEqual(names(party_type="FACTORY", with_balance="true"), {"测试加工厂"})
