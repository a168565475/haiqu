import csv
import tempfile
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from uuid import uuid4

from django.core.management import CommandError, call_command
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.finance.models import OpeningBalancePayable
from apps.finance.purchase_payable_models import PurchasePayable
from apps.procurement.models import Supplier

from .test_ap_closure_guards import ApClosureFixture

CUT_OFF = date(2026, 10, 31)
NEXT_DAY = date(2026, 11, 1)


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"],
                   FINANCE_PAYABLE_CUT_OFF_DATE=CUT_OFF)
class PayableCutOffTests(ApClosureFixture, APITestCase):
    """切账日及以前的往来已经算在期初余额里，ERP 不能再记一次。"""

    def confirm(self, url, etag):
        return self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=etag)

    def adjustment(self, day):
        return self.client.post(self.api + "payable-adjustments/", {
            "supplier_id": str(self.supplier.pk), "business_date": day, "amount": "-10.00",
            "reason_kind": "DEDUCTION", "reason": "质量扣款",
        }, format="json")

    def prepay(self, day):
        options = self.ok(self.client.get(self.api + "supplier-payments/payment-options/"), 200)
        account = next(row for row in options["accounts"] if row["id"] == str(self.account.pk))
        return self.client.post(self.api + "supplier-payments/", {
            "supplier_id": str(self.supplier.pk), "account_id": account["id"], "nature": "PREPAYMENT",
            "paid_on": day, "payee": "测试收款人", "amount": "10.00", "voucher": "CUT-OFF",
        }, format="json", HTTP_IF_MATCH=account["etag"], HTTP_IDEMPOTENCY_KEY=str(uuid4()))

    def run_import(self, rows, *flags, day="2026-10-31"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "opening.csv"
            with path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow(["party_type", "party_number", "balance", "source_code", "note"])
                writer.writerows(rows)
            out = StringIO()
            call_command("import_opening_payables", str(path), "--cut-off-date", day,
                         "--operator-code", self.employee.employee_code, *flags, stdout=out)
            return out.getvalue()

    def test_receipt_on_cut_off_day_cannot_be_confirmed(self):
        _, url, etag = self.warehouse_bill(day=CUT_OFF)
        detail = self.ok(self.client.get(url), 200)
        self.assertFalse(detail["can_price"] or detail["can_confirm"])
        self.assertIn("2026-10-31", detail["blocked_reason"])
        row, = self.ok(self.client.get(self.api + "purchase-payables/lines/"), 200)
        self.assertTrue(row["covered_by_opening"])
        self.conflict(self.confirm(url, etag), "COVERED_BY_OPENING")
        self.assertEqual(self.eligible(), {})

    def test_receipt_after_cut_off_day_is_confirmed_as_usual(self):
        _, url, etag = self.warehouse_bill(day=NEXT_DAY)
        detail = self.ok(self.client.get(url), 200)
        self.assertTrue(detail["can_confirm"])
        self.assertIsNone(detail["blocked_reason"])
        self.ok(self.confirm(url, etag), 200)

    def test_manual_adjustment_and_payment_dated_before_cut_off_are_refused(self):
        self.conflict(self.manual(day="2026-10-31"), "COVERED_BY_OPENING")
        self.conflict(self.manual(day="2026-10-31", confirm=False), "COVERED_BY_OPENING")
        self.conflict(self.adjustment("2026-10-31"), "COVERED_BY_OPENING")
        self.conflict(self.prepay("2026-10-31"), "COVERED_BY_OPENING")
        self.ok(self.manual(day="2026-11-01"))
        self.ok(self.adjustment("2026-11-01"))
        self.ok(self.prepay("2026-11-01"))

    def test_manual_draft_recorded_before_the_rule_cannot_be_confirmed(self):
        with override_settings(FINANCE_PAYABLE_CUT_OFF_DATE=None):
            draft = self.ok(self.manual(day="2026-10-31", confirm=False))
        url = f"{self.api}manual-payables/{draft['id']}/"
        self.conflict(self.confirm(url, self.client.get(url)["ETag"]), "COVERED_BY_OPENING")

    @override_settings(FINANCE_PAYABLE_CUT_OFF_DATE=None)
    def test_recorded_opening_blocks_older_receipts_of_every_supplier(self):
        other = Supplier.objects.create(supplier_number="GYS98002", supplier_name="期初为零的供应商", supplier_type="MATERIAL")
        payable, _, _ = self.receive(2, day=CUT_OFF, supplier=other, count=1)
        url, etag = self.price(payable)
        self.opening(cut_off="2026-10-31")
        self.conflict(self.confirm(url, etag), "COVERED_BY_OPENING")

    def test_opening_must_use_the_agreed_cut_off_day(self):
        response = self.client.post(self.api + "opening-payables/", {
            "supplier_id": str(self.supplier.pk), "cut_off_date": "2026-11-30", "amount": "1000.00",
        }, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.ok(self.client.post(self.api + "opening-payables/", {
            "supplier_id": str(self.supplier.pk), "cut_off_date": "2026-10-31", "amount": "1000.00",
        }, format="json"))

    def test_opening_is_refused_when_older_records_already_count(self):
        with override_settings(FINANCE_PAYABLE_CUT_OFF_DATE=None):
            number = PurchasePayable.objects.get(pk=self.confirmed_warehouse()).number
        response = self.client.post(self.api + "opening-payables/", {
            "supplier_id": str(self.supplier.pk), "cut_off_date": "2026-10-31", "amount": "1000.00",
        }, format="json")
        self.conflict(response, "OLDER_RECORDS_COUNTED")
        self.assertIn(number, str(response.data))
        self.assertFalse(OpeningBalancePayable.objects.exists())

    def test_import_lists_every_kind_of_older_record_and_writes_nothing(self):
        with override_settings(FINANCE_PAYABLE_CUT_OFF_DATE=None):
            self.confirmed_warehouse()
            self.ok(self.manual(day="2026-10-30"))
            self.ok(self.adjustment("2026-10-30"))
            self.ok(self.prepay("2026-10-30"))
        rows = [["SUPPLIER", self.supplier.supplier_number, "1000", "A001", ""]]
        report = self.run_import(rows)
        for kind in ("采购应付", "手录应付", "调账", "付款"):
            self.assertIn(kind, report)
        with self.assertRaisesMessage(CommandError, "4 笔"):
            self.run_import(rows, "--apply")
        self.assertFalse(OpeningBalancePayable.objects.exists())

    def test_import_closes_older_unconfirmed_receipts_and_keeps_newer_ones(self):
        old, _, _ = self.receive(1, day=CUT_OFF, count=1)
        new, _, _ = self.receive(2, day=NEXT_DAY, count=1)
        rows = [["SUPPLIER", self.supplier.supplier_number, "1000", "A001", ""]]
        self.assertIn(old.number, self.run_import(rows))
        old.refresh_from_db()
        self.assertEqual(old.status, "WAITING_PRICE")

        self.run_import(rows, "--apply")
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual((old.status, new.status), ("VOID", "WAITING_PRICE"))
        self.assertIn("期初余额", old.void_reason)
        self.assertEqual(old.voided_by_employee, self.employee)
        summary, = self.get_data(month="2026-10", supplier_id=self.supplier.pk)["data"]
        self.assertEqual((Decimal(summary["closing_amount"]), summary["pending_count"]), (Decimal("1000.00"), 0))

        self.run_import(rows, "--apply")
        self.assertEqual(OpeningBalancePayable.objects.count(), 1)

    def test_import_keeps_a_package_that_is_still_incomplete(self):
        payable, _, _ = self.receive(1, day=CUT_OFF, count=1)
        payable.set_anchor_line = payable.lines.get().purchase_order_line
        payable.set_snapshot = {"state": "WAITING_COMPONENTS", "completed_receipt_date": None}
        payable.save(update_fields=["set_anchor_line", "set_snapshot"])
        report = self.run_import([["SUPPLIER", self.supplier.supplier_number, "1000", "A001", ""]], "--apply")
        payable.refresh_from_db()
        self.assertEqual(payable.status, "WAITING_PRICE")
        self.assertIn(f"保留待核对: 2026-10-31 {payable.number}", report)

    def test_import_refuses_a_party_listed_twice_and_a_different_day(self):
        row = ["SUPPLIER", self.supplier.supplier_number, "1000", "A001", ""]
        with self.assertRaisesMessage(CommandError, "重复"):
            self.run_import([row, ["SUPPLIER", self.supplier.supplier_number, "200", "A002", ""]])
        with self.assertRaisesMessage(CommandError, "2026-10-31"):
            self.run_import([row], day="2026-11-30")
