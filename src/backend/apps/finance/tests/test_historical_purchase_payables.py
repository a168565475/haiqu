from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import resolve
from rest_framework.test import APITestCase

from apps.finance.historical_payable_models import HistoricalPurchasePayableLine
from apps.finance.supplier_ledger_selectors import month_summary
from apps.finance.supplier_settlement_selectors import payable_balances
from apps.outsourcing.models import OutsourcingFactory
from .test_supplier_ledger import SupplierLedgerFixture


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class HistoricalPurchasePayableTests(SupplierLedgerFixture, APITestCase):
    url = "/api/v1/finance/historical-payables/"

    def setUp(self):
        super().setUp()
        self.factory = OutsourcingFactory.objects.create(
            name="加工单位", factory_number="JG-HIST-01", processing_type="丝印",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )

    def make_line(self, row, **fields):
        values = dict(
            source_sha256="a" * 64, source_name="旧账.xlsx", source_sheet="原表", source_row=row,
            supplier=self.supplier, party_name="结算单位", business_date=date(2026, 11, 19),
            amount=Decimal(".004000000000000001"), document_number="送货27", task_number="HT123",
            source_data={"quantity": "1.25", "balance_basis": "AA", "unit_price": None},
        )
        return HistoricalPurchasePayableLine.objects.create(**(values | fields))

    def test_matches_purchase_read_permission_and_exposes_only_list(self):
        self.make_line(4)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.grant("finance", "view_purchasepayable")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertNotIn("post", resolve(self.url).func.actions)
        self.assertNotIn("source_data", response.data["data"][0])
        self.assertEqual(self.client.get(self.url, {"page_size": 101}).status_code, 400)

    def test_outsource_history_only_includes_factory_lines_with_its_own_view_permission(self):
        self.make_line(4)
        row = self.make_line(8, supplier=None, factory=self.factory, amount=Decimal("27.135"))
        url = self.url + "factories/"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.grant("finance", "view_outsourcepayable")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([line["id"] for line in response.data["data"]], [str(row.pk)])
        self.assertEqual(response.data["meta"]["amount_total"], "27.14")
        self.assertEqual(response.data["meta"]["total"], 1)
        self.assertEqual(response.data["meta"]["party_count"], 1)

    def test_totals_use_filtered_rows_and_original_precision_across_pages(self):
        self.make_line(4)
        self.make_line(8, source_sheet="另一原表", supplier=None, factory=self.factory, document_number="另外29")
        self.grant("finance", "view_purchasepayable")
        for keyword in ("结算单位", "ht123"):
            page = self.client.get(self.url, {"q": keyword, "page": 2, "page_size": 1}).data
            self.assertEqual(page["meta"], {"page": 2, "page_size": 1, "total": 2, "total_pages": 2,
                                             "amount_total": "0.01", "party_count": 2})
            self.assertEqual(page["data"][0]["amount"], "0.004000000000000001")
        detail = self.client.get(self.url, {"q": "送货27"}).data
        self.assertEqual(detail["meta"]["total"], 1)
        self.assertEqual(detail["meta"]["amount_total"], "0.00")
        self.assertEqual(detail["data"][0]["price_basis"], "AA")
        self.assertEqual(detail["data"][0]["quantity"], "1.25")
        self.assertIsNone(detail["data"][0]["unit_price"])
        self.assertEqual(self.client.get(self.url, {"q": "未知"}).data["meta"]["party_count"], 0)

    def test_one_original_row_once_and_no_current_debt_or_payment_candidate(self):
        self.make_line(4, amount=Decimal("50000.00"))
        self.make_line(5, supplier=None, factory=self.factory, amount=Decimal("20000.00"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_line(4)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_line(6, factory=self.factory)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_line(7, supplier=None)
        self.assertFalse(payable_balances(self.supplier.pk).exists())
        self.assertFalse(payable_balances(factory_id=self.factory.pk).exists())
        self.assertFalse(month_summary(date(2026, 11, 1), date(2026, 11, 30), supplier_id=self.supplier.pk).exists())
        self.assertFalse(month_summary(date(2026, 11, 1), date(2026, 11, 30), factory_id=self.factory.pk).exists())
