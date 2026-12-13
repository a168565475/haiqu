from datetime import date
from uuid import uuid4

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.finance.manual_payable_models import ManualPayable, ManualPayableLine
from apps.finance.purchase_payable_models import PurchasePayable
from apps.inventory.models import MaterialInbound
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import SupplierPaymentTerm
from .test_supplier_ledger import SupplierLedgerFixture


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class ManualPayableTests(SupplierLedgerFixture, APITestCase):
    url = "/api/v1/finance/manual-payables/"

    def setUp(self):
        super().setUp()
        self.factory = OutsourcingFactory.objects.create(
            name="手录测试加工厂", factory_number="JG-TEST-01", processing_type="丝印",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        self.payload = {
            "request_key": str(uuid4()), "supplier_id": str(self.supplier.pk), "business_date": "2026-12-07",
            "document_number": "纸单001", "lines": [
                {"line_number": 1, "item_name": "布料", "quantity": "2.5", "unit": "米", "unit_price": "1.222"},
                {"line_number": 2, "item_name": "织带", "quantity": "3", "unit": "米"},
            ],
        }

    def grant_finance(self):
        self.grant("finance", "view_purchasepayable", "add_purchasepayable", "change_purchasepayable",
                   "confirm_purchasepayable")

    def create(self, payload=None):
        response = self.client.post(self.url, self.payload if payload is None else payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response

    def test_idempotent_supplier_create_and_price_draft_without_touching_receipt(self):
        self.grant_finance()
        SupplierPaymentTerm.objects.create(supplier=self.supplier, months=3, effective_month=date(2026, 12, 1),
                                           basis="原表", recorded_by_employee=self.employee)
        original = self.create()
        row = original.data["data"]
        self.assertEqual((row["payment_term_months"], row["due_month"], row["status"]), (3, "2027-03-01", "DRAFT"))
        self.assertEqual(row["lines"][0]["amount"], "3.06")
        self.assertIsNone(row["amount"])
        replay = self.client.post(self.url, self.payload, format="json")
        self.assertEqual((replay.status_code, replay.data["data"]["id"]), (200, row["id"]))
        conflict = self.client.post(self.url, {**self.payload, "note": "另一单"}, format="json")
        self.assertEqual(conflict.status_code, 409)
        detail = self.url + str(row["id"]) + "/"
        self.assertEqual(self.client.get(detail)["ETag"], original["ETag"])
        self.assertEqual(self.client.post(detail + "confirm/", {}, format="json").status_code, 428)
        self.assertEqual(self.client.post(detail + "confirm/", {}, format="json",
                                          HTTP_IF_MATCH=original["ETag"]).status_code, 409)
        line_id = row["lines"][1]["id"]
        change = {"lines": [{"id": line_id, "unit_price": "2.00", "amount": "5.90"}]}
        priced = self.client.patch(detail, change, format="json", HTTP_IF_MATCH=original["ETag"])
        self.assertEqual(priced.status_code, 200, priced.data)
        self.assertEqual(priced.data["data"]["amount"], "8.96")
        self.assertEqual(priced.data["data"]["lines"][1]["id"], line_id)
        self.assertEqual(self.client.post(detail + "confirm/", {}, format="json",
                                          HTTP_IF_MATCH=original["ETag"]).status_code, 412)
        confirmed = self.client.post(detail + "confirm/", {}, format="json", HTTP_IF_MATCH=priced["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data["data"]["status"], "CONFIRMED")
        self.assertEqual(self.client.patch(detail, change, format="json",
                                          HTTP_IF_MATCH=confirmed["ETag"]).status_code, 409)
        self.assertEqual((ManualPayable.objects.count(), ManualPayableLine.objects.count()), (1, 2))
        self.assertFalse(MaterialInbound.objects.exists())
        self.assertFalse(PurchasePayable.objects.exists())

    def test_factory_original_amount_terms_and_active_choices(self):
        self.grant_finance()
        self.factory.payment_cycle = "THREE_MONTHS"
        self.factory.save(update_fields=["payment_cycle"])
        options = self.client.get(self.url + "options/")
        self.assertEqual(options.status_code, 200, options.data)
        self.assertIn(str(self.factory.pk), [str(o["id"]) for o in options.data["data"]["factories"]])
        self.payload.pop("supplier_id")
        self.payload.update(factory_id=str(self.factory.pk), document_number="")
        self.payload["lines"] = [{"line_number": 1, "task_number": "HT26205", "item_name": "丝印",
                                  "quantity": "7", "unit": "片", "amount": "10.00"}]
        row = self.create().data["data"]
        self.assertEqual((row["party_type"], row["amount"], row["due_month"]), ("FACTORY", "10.00", "2027-03-01"))
        historical = self.create({**self.payload, "request_key": str(uuid4()), "business_date": "2026-11-30"})
        self.assertIsNone(historical.data["data"]["due_month"])
        self.factory.status = "DISABLED"
        self.factory.save(update_fields=["status"])
        self.assertEqual(self.client.post(self.url, self.payload, format="json").status_code, 200)
        self.assertEqual(self.client.post(self.url, {**self.payload, "request_key": str(uuid4())},
                                          format="json").status_code, 404)

    def test_permissions_xor_line_validation_and_amount_bounds(self):
        self.assertEqual(self.client.get(self.url + "options/").status_code, 403)
        self.grant("finance", "view_purchasepayable")
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url, self.payload, format="json").status_code, 403)
        self.grant("finance", "add_purchasepayable")
        for invalid in [
            {**self.payload, "factory_id": str(self.factory.pk)}, {**self.payload, "supplier_id": None},
            {**self.payload, "lines": []}, {**self.payload, "lines": self.payload["lines"] * 2},
            {**self.payload, "lines": [{**self.payload["lines"][0], "quantity": "0"}]},
            {**self.payload, "lines": [{**self.payload["lines"][0], "quantity": "90000000000000",
                                        "unit_price": "90000000000000"}]},
        ]:
            with self.subTest(payload=invalid):
                self.assertEqual(self.client.post(self.url, invalid, format="json").status_code, 400)
        doc = self.create()
        url = self.url + str(doc.data["data"]["id"]) + "/confirm/"
        self.assertEqual(self.client.post(url, {}, format="json", HTTP_IF_MATCH=doc["ETag"]).status_code, 403)

    def test_searches_party_paper_number_finance_number_and_task_without_duplicating_headers(self):
        self.grant_finance()
        for line in self.payload["lines"]:
            line["task_number"] = "HT26205"
        first = self.create().data["data"]
        other_lines = [{**line, "task_number": "HT26206"} for line in self.payload["lines"]]
        self.create({**self.payload, "lines": other_lines, "request_key": str(uuid4()), "document_number": "纸单002"})
        for keyword in ["纸单001", first["number"].lower(), "ht26205"]:
            with self.subTest(keyword=keyword):
                res = self.client.get(self.url, {"q": keyword, "page_size": 1})
                self.assertEqual(res.status_code, 200, res.data)
                self.assertEqual(res.data["meta"]["total"], 1)
                self.assertEqual(res.data["data"][0]["id"], first["id"])
        results = [self.client.get(self.url, {"q": self.supplier.supplier_name, "page_size": 1, "page": page}).data
                   for page in (1, 2)]
        self.assertEqual(results[0]["meta"]["total_pages"], 2)
        self.assertNotEqual(results[0]["data"][0]["id"], results[1]["data"][0]["id"])
