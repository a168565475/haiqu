from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db import OperationalError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.core.api.concurrency import etag_for_instance
from apps.finance.manual_payable_services import confirm_manual, create_manual
from apps.finance.models import FinanceAccount
from apps.finance.outsource_payable_models import OutsourcePayable
from apps.finance.supplier_ledger_selectors import factory_month_summary
from apps.finance.supplier_settlement_selectors import factory_linked_payment_capacity, lock_payables, outsource_payable_balances
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier
from .test_supplier_ledger import SupplierLedgerFixture
from . import test_outsource_payable_services as outsource_fixtures


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class SupplierSettlementTests(SupplierLedgerFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.grant("finance", "view_supplierledger", "view_purchasepayable", "change_purchasepayable", "confirm_purchasepayable",
                   "add_supplierpayment", "add_supplieroffset", "void_supplierpayment", "void_supplieroffset")
        self.account = FinanceAccount.objects.create(
            account_type="银行", code="LEDGER-TEST", category="基本户", name="测试付款账户", account_number="000001",
            currency=self.currency, created_by_employee=self.employee, updated_by_employee=self.employee,
        )

    def confirmed(self, index, *, confirm_day=2, **kwargs):
        payable, _, _ = self.receive(index, **kwargs)
        url, etag = self.price(payable)
        with patch("apps.finance.purchase_payable_services.timezone", wraps=timezone) as clock:
            clock.now.return_value = datetime(2026, 11, confirm_day, 10, tzinfo=ZoneInfo("Asia/Shanghai"))
            result = self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(result.status_code, 200, result.data)
        return payable

    def payment(self, *, amount="300.00", nature="PREPAYMENT", request_id=None, replaces=None, factory=None):
        source = self.get_data("payment-options/")["data"]
        account = next(item for item in source["accounts"] if item["id"] == str(self.account.pk))
        data = {"supplier_id": str(self.supplier.pk), "nature": nature, "paid_on": "2026-11-05",
                "account_id": str(self.account.pk), "payee": "测试收款人", "amount": amount, "voucher": "TEST-20261105"}
        if factory is not None:
            del data["supplier_id"]
            data["factory_id"] = str(factory.pk)
        if replaces:
            data["replaces_id"] = replaces
        with patch("apps.finance.supplier_settlement_serializers.timezone", wraps=timezone) as clock:
            clock.localdate.return_value = date(2026, 12, 31)
            return self.client.post(self.root + "payments/", data, format="json",
                                    HTTP_IF_MATCH=account["etag"], HTTP_IDEMPOTENCY_KEY=str(request_id or uuid4()))

    def offset(self, payment_id, allocations, *, day="2026-12-03", key=None, etag=None, replaces=None):
        if not etag:
            etag = self.client.get(self.root + f"payments/{payment_id}/")["ETag"]
        data = {"payment_id": payment_id, "offset_on": day,
                "allocations": [{"payable_id": str(payable.pk), "amount": amount} for payable, amount in allocations]}
        if replaces:
            data["replaces_id"] = replaces
        return self.client.post(self.root + "offsets/", data, format="json",
                                HTTP_IF_MATCH=etag, HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))

    def correction(self, path):
        resource = self.client.get(self.root + path)
        self.assertEqual(resource.status_code, 200, resource.data)
        return self.client.post(self.root + path + "void/", {"reason": "原单录入错误"}, format="json",
                                HTTP_IF_MATCH=resource["ETag"])

    def test_ledger_registration_options_only_list_suppliers_with_history(self):
        self.grant("finance", "view_supplierpayment")
        payable_supplier = Supplier.objects.create(supplier_number="GYS98002", supplier_name="有应付的供应商",
                                                   supplier_type="MATERIAL")
        unused_supplier = Supplier.objects.create(supplier_number="GYS98003", supplier_name="仅有档案的供应商",
                                                  supplier_type="MATERIAL")
        self.receive(1, supplier=payable_supplier, count=1)
        payment = self.payment()
        self.assertEqual(payment.status_code, 201, payment.data)
        expected = {str(self.supplier.pk), str(payable_supplier.pk)}
        self.assertEqual({row["id"] for row in self.get_data("suppliers/")["data"]}, expected)
        for path, supplier_ids in (
            (self.root + "payment-options/", expected),
            ("/api/v1/finance/supplier-payments/payment-options/", expected | {str(unused_supplier.pk)}),
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual({row["id"] for row in response.data["data"]["suppliers"]}, supplier_ids)

    def test_monthly_worked_example_replay_and_corrections(self):
        payable = self.confirmed(1)
        payment_key = uuid4()
        created = self.payment(request_id=payment_key)
        self.assertEqual(created.status_code, 201, created.data)
        payment = created.data["data"]["id"]
        self.assertEqual(self.payment(request_id=payment_key).status_code, 200)
        self.assertEqual(self.payment(amount="301.00", request_id=payment_key).status_code, 409)
        offset_key = uuid4()
        epoch = created["ETag"]
        offset = self.offset(payment, [(payable, "300.00")], key=offset_key, etag=epoch)
        self.assertEqual(offset.status_code, 201, offset.data)
        offset_id = offset.data["data"]["id"]
        self.assertEqual(self.offset(payment, [(payable, "300.00")], key=offset_key, etag=epoch).status_code, 200)
        self.assertEqual(self.offset(payment, [(payable, "1.00")], etag=epoch).status_code, 412)
        fields = ("opening_amount", "current_amount", "paid_amount", "offset_amount", "closing_amount", "unused_prepayment")
        for month, values in {
            "2026-10": ("0.00", "1000.00", "0.00", "0.00", "1000.00", "0.00"),
            "2026-11": ("1000.00", "0.00", "300.00", "0.00", "1000.00", "300.00"),
            "2026-12": ("1000.00", "0.00", "0.00", "300.00", "700.00", "0.00"),
        }.items():
            summary = self.get_data(month=month)["data"][0]
            self.assertEqual(tuple(summary[field] for field in fields), values)
        self.assertEqual(self.get_data("entries/", month="2026-11", supplier_id=self.supplier.pk)["data"][0]["paid_amount"], "300.00")
        self.assertEqual(self.correction(f"payments/{payment}/").status_code, 409)
        corrected_offset = self.correction(f"offsets/{offset_id}/")
        self.assertEqual(corrected_offset.status_code, 200, corrected_offset.data)
        self.assertEqual(self.get_data(month="2026-12")["data"][0]["closing_amount"], "1000.00")
        new_offset = self.offset(payment, [(payable, "100.00")], replaces=offset_id)
        self.assertEqual(new_offset.status_code, 201, new_offset.data)
        self.assertEqual(new_offset.data["data"]["replaces_id"], offset_id)
        self.assertEqual(self.get_data(month="2026-12")["data"][0]["closing_amount"], "900.00")
        self.assertEqual(self.correction(f"offsets/{new_offset.data['data']['id']}/").status_code, 200)
        corrected_payment = self.correction(f"payments/{payment}/")
        self.assertEqual(corrected_payment.status_code, 200, corrected_payment.data)
        self.assertEqual(corrected_payment.data["data"]["void_reason"], "原单录入错误")
        self.assertEqual(self.get_data(month="2026-11")["data"][0]["unused_prepayment"], "0.00")
        replaced = self.payment(amount="250.00", replaces=payment)
        self.assertEqual(replaced.status_code, 201, replaced.data)
        self.assertEqual(replaced.data["data"]["replaces_id"], payment)
        self.assertEqual(self.payment(amount="251.00", replaces=payment).status_code, 409)
        self.assertEqual(AuditLog.objects.filter(object_type="SUPPLIER_PAYMENT", object_id=payment, action="VOID").count(), 1)

    def test_partial_multiple_sources_scope_and_over_allocation(self):
        first = self.confirmed(1, count=1)
        second = self.confirmed(2, count=1, confirm_day=10)
        other = Supplier.objects.create(supplier_number="GYS98002", supplier_name="其他供应商", supplier_type="MATERIAL")
        external = self.confirmed(3, supplier=other, count=1)
        created = self.payment(amount="900.00", nature="GOODS")
        self.assertEqual(created.status_code, 201, created.data)
        payment = created.data["data"]["id"]
        self.assertEqual(self.offset(payment, [(external, "1.00")]).status_code, 409)
        self.assertEqual(self.offset(payment, [(first, "501.00")]).status_code, 409)
        self.assertEqual(self.offset(payment, [(first, "1.00")], day="2026-11-04").status_code, 409)
        self.assertEqual(self.offset(payment, [(first, "300.00"), (second, "200.00")]).status_code, 201)
        self.assertEqual(self.offset(payment, [(first, "201.00")]).status_code, 409)
        early = self.offset(payment, [(second, "1.00")], day="2026-11-07")
        self.assertEqual((early.status_code, early.data["error"]["code"]), (409, "OFFSET_DATE_INVALID"))
        self.assertEqual(self.offset(payment, [(first, "200.00")]).status_code, 201)
        self.assertEqual(self.offset(payment, [(second, "201.00")]).status_code, 409)
        december = self.get_data("entries/", month="2026-12", supplier_id=self.supplier.pk)["data"]
        self.assertEqual(len(december), 3)
        self.assertEqual(self.get_data(month="2026-12", supplier_id=self.supplier.pk)["data"][0]["unused_prepayment"], "0.00")
        self.client.force_authenticate(self.cashier)
        self.assertEqual(self.client.post(self.root + "payments/", {}, format="json").status_code, 403)
        self.assertEqual(self.client.post(self.root + "offsets/", {}, format="json").status_code, 403)
        self.assertEqual(self.client.post(self.root + f"payments/{payment}/void/", {}, format="json").status_code, 403)

    def test_factory_offset_tracks_source_and_caps_credit_after_original_has_been_paid(self):
        factory = OutsourcingFactory.objects.create(
            factory_number="SETTLE-FACTORY", name=self.supplier.supplier_name,
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        confirmed_at = datetime(2026, 11, 2, 10, tzinfo=ZoneInfo("Asia/Shanghai"))

        def payable(number, amount, original=None):
            return OutsourcePayable.objects.create(
                number=number, source_kind="DIRECT", source_id=original.source_id if original else uuid4(),
                source_line_id=original.source_line_id if original else uuid4(), order_id=uuid4(),
                factory=factory, factory_name=factory.name, business_date=date(2026, 10, 31),
                business_month=date(2026, 10, 1), quantity=amount, unit="件", price_unit="PIECE", unit_price=1,
                amount=amount, status="WAITING_PAYMENT", confirmed_at=confirmed_at, confirmed_by_employee=self.employee,
                revision=1 if original else 0, adjustment_of=original,
            )

        original = payable("WFYF-U3-01", 192)
        other = payable("WFYF-U3-02", 70)
        options = self.get_data("payment-options/")["data"]
        self.assertIn((str(factory.pk), "FACTORY"), [(row["id"], row["party_type"]) for row in options["suppliers"]])
        registered = self.payment(amount="300", nature="GOODS", factory=factory)
        self.assertEqual(registered.status_code, 201, registered.data)
        payment = registered.data["data"]["id"]
        self.assertIsNone(registered.data["data"]["supplier_id"])
        self.assertEqual(registered.data["data"]["factory_id"], str(factory.pk))
        purchase = self.confirmed(1)
        self.assertEqual(self.offset(payment, [(purchase, "1")]).status_code, 409)
        offset = self.offset(payment, [(original, "100")])
        self.assertEqual(offset.status_code, 201, offset.data)
        allocation = offset.data["data"]["allocations"][0]
        self.assertEqual((allocation["payable_kind"], allocation["payable_id"]), ("OUTSOURCE", str(original.pk)))

        def candidates():
            return {row["number"]: row["available_amount"] for row in
                    self.get_data("offset-payables/", payment_id=payment)["data"]}

        self.assertEqual(candidates(), {original.number: "92.00", other.number: "70.00"})
        payable("WFYF-U3-03", -120, original)
        self.assertEqual(candidates(), {other.number: "42.00"})
        self.assertEqual(self.offset(payment, [(other, "43")]).status_code, 409)
        self.assertEqual(self.offset(payment, [(original, "1")]).status_code, 409)
        self.assertEqual(self.offset(payment, [(other, "42")]).status_code, 201)
        self.assertEqual(candidates(), {})
        corrected = self.correction(f"offsets/{offset.data['data']['id']}/")
        self.assertEqual(corrected.status_code, 200, corrected.data)
        self.assertEqual(candidates(), {original.number: "72.00", other.number: "28.00"})
        self.assertTrue(AuditLog.objects.filter(object_id=payment, context_type="FACTORY", context_id=factory.pk).exists())


class OutsourceSettlementFixture:
    setUp = outsource_fixtures.OutsourcePayableTests.setUp
    sync = outsource_fixtures.OutsourcePayableTests.sync
    request = outsource_fixtures.OutsourcePayableTests.request
    price = outsource_fixtures.OutsourcePayableTests.price
    confirm = outsource_fixtures.OutsourcePayableTests.confirm


class OutsourceManualSettlementTests(OutsourceSettlementFixture, TestCase):
    def test_partial_and_full_reversal_then_same_month_rebooking_keep_prior_manual_amount_once(self):
        original = self.sync(quantity=50)
        manual, _ = create_manual(self.request(original), {
            "factory_id": self.factory.pk, "request_key": uuid4(), "document_number": original.source_number,
            "business_date": original.business_date, "note": "", "lines": [{
                "line_number": 1, "item_name": original.part_name, "unit": "片", "quantity": Decimal(20), "unit_price": Decimal(2),
            }],
        })
        manual = confirm_manual(self.request(manual), manual.pk)
        line = manual.lines.get()
        original = self.confirm(self.price(original, unit_price=Decimal(2), manual_reviews=[{
            "id": line.pk, "manual_etag": etag_for_instance(manual), "decision": "COVER", "quantity": Decimal(20),
            "amount": Decimal(40),
        }]))
        self.assertEqual((manual.amount, original.amount), (40, 60))
        original_head, original_source = self.head, self.row.copy()
        self.head = uuid4()
        other = self.sync(source_line_id=uuid4(), source_number="QC02", order_number="WF02", production_task_number="HT02",
                          business_date=date(2026, 12, 15), quantity=50)
        other = self.confirm(self.price(other, unit_price=Decimal(2)))
        self.head, self.row = original_head, original_source

        def check(expected, ledger):
            rows = outsource_payable_balances(self.factory.pk).filter(available_amount__gt=0)
            self.assertEqual(dict(rows.values_list("pk", "available_amount")), expected)
            self.assertEqual(factory_linked_payment_capacity(self.factory.pk), sum(expected.values()))
            summary = factory_month_summary(date(2026, 12, 1), date(2026, 12, 31), self.factory.pk).get()
            self.assertEqual(summary["closing_amount"], ledger)

        check({original.pk: 60, other.pk: 100}, 200)
        self.confirm(self.sync(quantity=30))
        check({original.pk: 20, other.pk: 100}, 160)
        self.confirm(self.sync(quantity=10))
        check({other.pk: 100}, 120)
        self.confirm(self.sync(quantity=0))
        check({other.pk: 100}, 100)
        rebooked = self.confirm(self.sync(quantity=50))
        self.assertEqual(rebooked.manual_coverage_amount, 40)
        check({rebooked.pk: 60, other.pk: 100}, 200)


class OutsourceSettlementLockTests(OutsourceSettlementFixture, TransactionTestCase):
    def test_reversal_owns_the_factory_balance_while_another_source_is_being_selected(self):
        original = self.confirm(self.price(self.sync(), unit_price=Decimal("2")))
        self.sync(business_date=date(2027, 1, 1))
        reversal = original.adjustments.get(quantity__lt=0)
        rebooked = original.adjustments.get(quantity__gt=0)
        self.head = uuid4()
        other = self.sync(source_line_id=uuid4(), business_date=date(2026, 12, 15), quantity=10)
        other = self.confirm(self.price(other, unit_price=Decimal("2")))

        def lock_other_source():
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL lock_timeout = '500ms'")
                    lock_payables([other.pk], factory_id=self.factory.pk)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
            self.confirm(reversal)
            with self.assertRaises(OperationalError) as error:
                pool.submit(lock_other_source).result(timeout=15)
            self.assertEqual(error.exception.__cause__.sqlstate, "55P03")
        self.confirm(self.price(rebooked, unit_price=Decimal("2")))
        balances = outsource_payable_balances(self.factory.pk).filter(available_amount__gt=0)
        self.assertEqual(dict(balances.values_list("pk", "available_amount")), {other.pk: 20, rebooked.pk: 192})
