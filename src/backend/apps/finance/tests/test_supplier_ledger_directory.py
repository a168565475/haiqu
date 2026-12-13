import json
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.test import override_settings
from django.urls import resolve
from rest_framework.test import APITestCase

from .test_supplier_ledger import SupplierLedgerFixture


def receipt(row, **fields):
    return {"source_row": row, "business_date": None, "invoice_date": None, "payment_date": None,
            "goods": None, "invoiced": None, "paid": None, **fields}


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class LedgerDirectoryTests(SupplierLedgerFixture, APITestCase):
    directory = "/api/v1/finance/supplier-ledger/directory/"

    def setUp(self):
        super().setUp()
        self.rows = [
            receipt(4, business_date="2025-02-07", goods="3", document_number="old"),
            receipt(5, business_date="2026-08-07", goods="0", invoice_date="2026-09-04", invoiced="20",
                    document_number="纸-11", task_number="HT123", specification="20×30"),
            receipt(6, business_date="2027-12-31", payment_date="2026-08-07",
                    source_payment_date="2027-12-31", paid="397000", note="核实实付日"),
        ]
        archive = BytesIO()
        with ZipFile(archive, "w") as z:
            rows = [{"code": "A002", "name": "同名厂", "party_type": None, "party_number": None,
                     "source_row": 5, "row_count": 1},
                    {"code": "A001", "name": "同名厂", "party_type": "SUPPLIER",
                     "years": {"2026": {"invoiced":"0", "dated_invoiced":"20"}},
                     "party_number": self.supplier.supplier_number, "source_row": 4, "row_count": len(self.rows)}]
            self.totals = {"payable": "120.10", "settlements": {
                "2026-11": {"requested": "4", "source_paid": "4", "planned": "0", "paid": "4"},
                "2026-12": {"requested": "12", "source_paid": "12", "planned": "12", "paid": "0"},
            }}
            z.writestr("manifest.json", json.dumps({"schema_version": 1, "source_name": "原表.xlsx",
                       "source_sha256": "a" * 64, "rows": rows, "reserved_codes": ["A098"], "totals": self.totals}))
            z.writestr("A001.json", json.dumps(self.rows))
            z.writestr("A002.json", json.dumps([receipt(99, business_date="2025-12-01", goods="1")]))
        data = archive.getvalue()
        self.zip_reader = self.enterContext(patch("apps.finance.ledger_directory.ZipFile",
                                                 side_effect=lambda _path: ZipFile(BytesIO(data))))

    def test_requires_ledger_permission_and_keeps_separate_equal_names(self):
        for path in (self.directory, self.directory + "A001/entries/"):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.zip_reader.assert_not_called()
        self.grant("finance", "view_supplierledger")
        summary = self.client.get(self.directory)
        self.assertEqual(summary.status_code, 200, summary.data)
        self.assertEqual(summary["Cache-Control"], "private, no-store")
        first, second = summary.json()["data"]
        self.assertEqual((first["code"], first["party_id"]), ("A001", str(self.supplier.pk)))
        self.assertEqual((second["code"], second["party_id"]), ("A002", None))
        self.assertEqual(summary.data["meta"]["reserved_codes"], ["A098"])
        self.assertEqual(summary.data["meta"]["totals"], self.totals)
        self.assertEqual(self.client.get(self.directory + "A098/entries/").status_code, 404)
        other = self.client.get(self.directory + "A002/entries/").data
        self.assertEqual([r["source_row"] for r in other["data"]], [99])
        self.assertEqual(other["meta"]["name"], "同名厂")

    def test_drilldown_uses_individual_event_dates_and_keeps_real_zeroes(self):
        self.grant("finance", "view_supplierledger")
        path = self.directory + "A001/entries/"
        for query, expected in [
            ({}, [4, 5, 6]), ({"year": 2026, "month": 8, "kind": "goods"}, [5]),
            ({"year": 2026, "month": 9, "kind": "invoice"}, [5]),
            ({"year": 2026, "month": 8, "kind": "payment"}, [6]),
            ({"year": 2027, "kind": "payment"}, []), ({"year": 2026, "kind": "balance"}, [4, 5, 6]),
            ({"q": "ht123"}, [5]), ({"q": "20×30"}, [5]),
        ]:
            with self.subTest(query=query):
                resp = self.client.get(path, query)
                self.assertEqual(resp.status_code, 200, resp.data)
                self.assertEqual([r["source_row"] for r in resp.data["data"]], expected)
                self.assertEqual(resp.data["meta"]["total"], len(expected))
                if query.get("kind") == "invoice":
                    self.assertEqual((resp.data["meta"]["directory_invoiced"], resp.data["meta"]["detail_invoiced"]), ("0", "20"))
        for params in ({"month": 12}, {"year": "20xx"}, {"kind": "typo"}, {"page_size": 120}):
            self.assertEqual(self.client.get(path, params).status_code, 400)
        self.assertNotIn("post", resolve(path).func.actions)

    def test_missing_or_corrupt_archive_reports_unavailable(self):
        self.grant("finance", "view_supplierledger")
        for error in (FileNotFoundError(), KeyError("manifest.json")):
            self.zip_reader.side_effect = error
            resp = self.client.get(self.directory)
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp.data["error"]["code"], "LEDGER_DIRECTORY_UNAVAILABLE")
