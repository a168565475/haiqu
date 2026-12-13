from datetime import date
from uuid import uuid4

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.finance.manual_payable_models import ManualPayableCoverage
from apps.finance.tests.test_supplier_ledger import SupplierLedgerFixture


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class ManualPayableMatchingTests(SupplierLedgerFixture, APITestCase):
    manual_root = "/api/v1/finance/manual-payables/"

    def setUp(self):
        super().setUp()
        self.grant("finance", "view_supplierledger", "add_purchasepayable", "view_purchasepayable",
                   "confirm_purchasepayable", "change_purchasepayable")

    def manual(self, qty="125", *, day="2026-10-31", document="", item="钢管 1"):
        response = self.client.post(self.manual_root, {
            "request_key": str(uuid4()), "supplier_id": str(self.supplier.pk), "business_date": day,
            "document_number": document, "lines": [
                {"line_number": 1, "item_name": item, "quantity": qty, "unit": "KG", "unit_price": "4"}
            ],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return f"{self.manual_root}{response.data['data']['id']}/"

    def confirm(self, url, expected=200):
        etag = self.client.get(url)["ETag"]
        response = self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(response.status_code, expected, response.data)
        return response

    def candidates(self, url):
        response = self.client.get(url + "reconciliation/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def decide(self, manual_url, row, *, independent=False, qty="125", amount="500", expected=200):
        data = {"manual_line_id": row["manual_line_id"], "warehouse_line_id": row["warehouse_line_id"],
                "warehouse_etag": row["warehouse_etag"], "decision": "INDEPENDENT" if independent else "COVER"}
        if not independent:
            data.update(quantity=qty, amount=amount)
        response = self.client.post(manual_url + "reconcile/", data, format="json", HTTP_IF_MATCH=row["manual_etag"])
        self.assertEqual(response.status_code, expected, response.data)
        return response

    def test_finance_first_then_later_warehouse_full_match(self):
        manual = self.manual(document="CLRK-LEDGER-1")
        self.confirm(manual)
        payable, _, _ = self.receive(1, day=date(2026, 11, 1), count=1)
        warehouse = f"/api/v1/finance/purchase-payables/{payable.pk}/"
        pending, = self.candidates(warehouse)
        self.assertEqual(pending["manual_status"], "CONFIRMED")
        self.assertTrue(pending["needs_review"])
        self.assertIsNone(pending["warehouse_amount"])
        self.price(payable)
        self.confirm(warehouse, 409)
        row, = self.candidates(manual)
        self.decide(manual, row, amount="499", expected=400)
        self.decide(manual, row)
        self.decide(manual, row, expected=412)
        self.confirm(warehouse)
        posted, = self.candidates(warehouse)
        self.assertEqual(posted["decision"], "COVER")
        self.assertFalse(posted["needs_review"])
        repeated = self.decide(manual, posted)
        self.assertEqual(repeated["ETag"], posted["manual_etag"])
        self.decide(manual, posted, independent=True, expected=409)
        self.assertEqual(ManualPayableCoverage.objects.count(), 1)

    def test_warehouse_first_then_partial_match_or_independent(self):
        payable, _, _ = self.receive(1, count=1)
        warehouse, _ = self.price(payable)
        self.confirm(warehouse)
        manual = self.manual(qty="200")
        self.confirm(manual, 409)
        row, = self.candidates(manual)
        self.decide(manual, row, qty="126", amount="501", expected=400)
        separate = self.decide(manual, row, independent=True)
        revised = self.decide(manual, separate.data["data"][0], qty="125", amount="500")
        self.assertEqual(revised.data["data"][0]["decision"], "COVER")
        self.confirm(manual)
        second = self.manual(qty="50")
        second_row, = self.candidates(second)
        self.decide(second, second_row, qty="50", amount="200", expected=400)
        self.decide(second, second_row, independent=True)
        self.confirm(second)
        self.assertEqual(ManualPayableCoverage.objects.filter(decision="COVER").count(), 1)

    def test_same_party_date_and_amount_alone_does_not_block_independent_item(self):
        payable, _, _ = self.receive(1, count=1)
        warehouse, _ = self.price(payable)
        self.confirm(warehouse)
        manual = self.manual(item="办公用品")
        self.assertEqual(self.candidates(manual), [])
        self.confirm(manual)

    def test_repriced_candidate_and_stale_etags_require_fresh_review(self):
        manual = self.manual(qty="100")
        self.confirm(manual)
        payable, _, _ = self.receive(1, count=1)
        warehouse, previous_etag = self.price(payable)
        before, = self.candidates(manual)
        self.decide(manual, before, qty="100", amount="400")
        amount = self.client.patch(warehouse + "pricing/", {"lines": [{
            "line_id": str(payable.lines.get().pk), "unit_price": "6", "price_unit_text": "KG",
            "settlement_basis": "ACCEPTED", "selection_quantity": "125",
        }]}, format="json", HTTP_IF_MATCH=previous_etag)
        self.assertEqual(amount.status_code, 200, amount.data)
        fresh, = self.candidates(manual)
        self.assertTrue(fresh["needs_review"])
        self.decide(manual, {**fresh, "warehouse_etag": previous_etag}, qty="100", amount="400", expected=412)
        self.confirm(warehouse, 409)
        self.decide(manual, fresh, qty="100", amount="400")
        self.confirm(warehouse)
