from datetime import date, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.models import MaterialInboundLine
from apps.procurement.models import PurchaseOrderLine
from apps.procurement.tests import test_purchase_groups as procurement

from ..payable_cut_off import pending_payables
from ..purchase_payable_models import PurchasePayable, PurchasePayableLine, PurchasePayableStatus


ROOT = "/api/v1/finance/purchase-payables/"
LEDGER = "/api/v1/finance/supplier-ledger/"
APPLICATIONS = "/api/v1/finance/supplier-payment-applications/eligible-payables/"
DUE = "/api/v1/finance/supplier-payments/due-payable-details/"


class PackageFixture:
    make_task = procurement.PurchaseGroupApiTests.make_task
    make_product_line = procurement.PurchaseGroupApiTests.make_product_line
    make_bom = procurement.PurchaseGroupApiTests.make_bom
    get_source = procurement.PurchaseGroupApiTests.get_source
    detail = procurement.PurchaseGroupApiTests.detail
    extra_set_component = procurement.PurchaseGroupApiTests.extra_set_component
    batch_payload = procurement.PurchaseGroupApiTests.batch_payload

    def setUp(self):
        procurement.PurchaseGroupApiTests.setUp(self)
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="finance", codename__in=[
            "view_purchasepayable", "change_purchasepayable", "confirm_purchasepayable", "view_supplierledger",
            "view_supplierpayment", "add_supplierpaymentapplication",
        ]))
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))

    def make_package(self, *, ordinary=False):
        child = self.extra_set_component("套餐部件")
        loose = self.extra_set_component("独立五金") if ordinary else None
        payload = self.batch_payload("1100")
        anchor = payload["lines"][0]
        anchor.update(unit_price=None, set_pricing={"anchor_id": self.line_id, "quantity": 1100, "unit_price": "1"})
        payload["lines"].append({**anchor, "purchase_group_line_id": child, "actual_purchase_quantity": "2200"})
        if loose:
            payload["lines"].append({**anchor, "purchase_group_line_id": loose, "actual_purchase_quantity": "5",
                                     "unit_price": "2", "set_pricing": None})
        draft = self.client.post(f"/api/v1/purchase-groups/{self.group_id}/batches/", payload,
                                 format="json", HTTP_IF_MATCH=self.detail()["ETag"])
        self.assertEqual(draft.status_code, 201, draft.data)
        self.order_url = f"/api/v1/purchase-orders/{draft.data['data']['id']}/"
        submitted = self.client.post(self.order_url + "confirm/", {}, format="json")
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.order = submitted.data["data"]
        options = self.client.get(self.order_url + "sheet-options/").data["data"]["templates"]
        sheets = self.client.post(self.order_url + "generate-sheets/", {"assignments": [{
            "supplier_id": str(self.supplier.pk), "template_version_id": options[0]["version_id"],
        }]}, format="json")
        self.assertEqual(sheets.status_code, 201, sheets.data)
        for sheet in sheets.data["data"]:
            url = f"/api/v1/supplier-purchase-sheets/{sheet['id']}/"
            published = self.client.post(url + "publish/", {}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"])
            self.assertEqual(published.status_code, 200, published.data)
        supplier_url = f"/api/v1/suppliers/{self.supplier.pk}/"
        term = self.client.patch(supplier_url, {"payment_term": {
            "months": 1, "effective_month": "2026-10", "basis": "隔离采购账期条款",
        }}, format="json", HTTP_IF_MATCH=self.client.get(supplier_url)["ETag"])
        self.assertEqual(term.status_code, 200, term.data)

    def receive_package(self, day, items):
        remaining = self.client.get("/api/v1/material-inventory/eligible-lines/", {"purchase_order_id": self.order["id"]})
        self.assertEqual(remaining.status_code, 200, remaining.data)
        payload = {"inbound_date": day, "client_request_id": str(uuid4()), "items": [{
            "purchase_order_line_id": self.order["lines"][index]["id"], "zone_id": str(self.zone.pk),
            "expected_remaining_quantity": next(
                row["remaining_quantity"] for row in remaining.data["data"]
                if str(row["id"]) == str(self.order["lines"][index]["id"])
            ),
            "received_quantity": amount, "remark": "按实点收货",
        } for index, amount in items]}
        result = self.client.post("/api/v1/material-inventory/receipts/", payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        return result.data["data"], payload

    def inspect_package(self, batch, returned="0"):
        response = self.client.post(f"/api/v1/material-inventory/quality-batches/{batch['id']}/confirm/", {
            "items": [{"line_id": row["id"], "expected_received_quantity": row["received_quantity"],
                       "return_quantity": returned, "quality_remark": "隔离质检"} for row in batch["lines"]],
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def rows(self, url, **params):
        response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def open_payable(self, *, set_line=True):
        lines = self.rows(ROOT + "lines/", q=self.task.task_number)
        matches = [row for row in lines if bool(row["package"]) == set_line]
        self.assertEqual(len(matches), 1, lines)
        url = f"{ROOT}{matches[0]['payable_id']}/"
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200, detail.data)
        return url, detail

    def price(self, url, detail, price="1", *, choice=None, quantity=None, reference=None):
        line = detail.data["data"]["lines"][0]
        fields = {"line_id": line["line_id"], "unit_price": price, "price_unit_text": line["accepted_unit"]}
        if choice:
            fields.update(settlement_basis=choice, selection_quantity=str(quantity))
        pricing = {"lines": [fields], "tax_mode": "含税", "freight_mode": "含运费"}
        if reference is not None:
            pricing["short_delivery_reference"] = reference
        return self.client.patch(url + "pricing/", pricing, format="json", HTTP_IF_MATCH=detail["ETag"])

    def confirm_payable(self, url, priced):
        return self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=priced["ETag"])


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class PurchasePayablePackageTests(PackageFixture, APITestCase):
    def test_cross_month_package_and_independent_material_share_one_confirmed_amount(self):
        self.make_package(ordinary=True)
        first, _ = self.receive_package("2026-10-27", [(0, "1100"), (2, "5")])
        self.inspect_package(first)
        set_url, early = self.open_payable()
        self.assertEqual(early.data["data"]["lines"][0]["package"]["state"], "WAITING_COMPONENTS")
        saved = self.price(set_url, early)
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertIsNone(saved.data["data"]["amount"])
        self.assertEqual(self.confirm_payable(set_url, saved).status_code, 409)
        early_id = saved.data["data"]["id"]
        self.assertEqual([row["amount"] for row in self.rows(LEDGER + "entries/", month="2026-10", supplier_id=self.supplier.pk)
                          if row["payable_id"] == early_id], [None])
        self.assertEqual(self.rows(APPLICATIONS, supplier_id=self.supplier.pk), [])
        ordinary_url, ordinary = self.open_payable(set_line=False)
        ordinary = self.confirm_payable(ordinary_url, self.price(ordinary_url, ordinary, "2"))
        self.assertEqual(ordinary.status_code, 200, ordinary.data)
        self.assertEqual(ordinary.data["data"]["amount"], "10.00")

        final_batch, replay = self.receive_package("2026-11-05", [(1, "2220")])
        self.assertEqual(self.open_payable()[1].data["data"]["lines"][0]["package"]["state"], "WAITING_QUALITY")
        self.inspect_package(final_batch)
        repeated = self.client.post("/api/v1/material-inventory/receipts/", replay, format="json")
        self.assertEqual(str(repeated.data["data"]["id"]), str(final_batch["id"]))
        url, complete = self.open_payable()
        self.assertEqual(url, set_url)
        for lookup in ({"inbound_id": first["id"]}, {"q": first["inbound_number"]}):
            sources = self.rows(ROOT + "lines/", **lookup)
            self.assertIn(early_id, [row["payable_id"] for row in sources if row["package"]])
        self.assertEqual(self.price(url, complete, choice="ACCEPTED", quantity=1110).status_code, 409)
        priced = self.price(url, complete, choice="ORDER", quantity=1100)
        self.assertEqual(priced.status_code, 200, priced.data)
        with patch("apps.finance.purchase_payable_services.timezone", wraps=timezone) as clock:
            clock.now.return_value = datetime(2026, 12, 4, 9, tzinfo=ZoneInfo("Asia/Shanghai"))
            confirmed = self.confirm_payable(url, priced)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        invoice = confirmed.data["data"]
        self.assertEqual((invoice["amount"], invoice["inbound_date"], invoice["due_month"]), ("1100.00", "2026-11-05", "2026-12"))
        self.assertTrue(invoice["confirmed_at"].startswith("2026-12-04"))
        package_row, = self.rows(ROOT + "lines/", q="套餐部件")
        self.assertEqual((package_row["payable_id"], package_row["amount"], package_row["status_display"]),
                         (invoice["id"], "1100.00", "待付款"))
        self.assertEqual(package_row["package_summary"]["reference_amount"], "1100.00")
        self.assertEqual(len(package_row["package_summary"]["components"]), 2)
        PurchaseOrderLine.objects.filter(pk=self.order["lines"][1]["id"]).update(section_title_snapshot="辅料类")
        filtered_row, = self.rows(ROOT + "lines/", q=self.task.task_number, material_section="AUXILIARY")
        self.assertEqual(filtered_row["payable_id"], invoice["id"])
        self.assertEqual([part["name"] for part in filtered_row["package_summary"]["components"]], ["套餐部件"])
        self.assertEqual(
            [part["id"] for part in filtered_row["package_summary"]["full_components"]],
            [part["id"] for part in package_row["package_summary"]["components"]],
        )
        self.assertEqual(filtered_row["package_summary"]["anchor_component_id"], package_row["package_summary"]["anchor_component_id"])
        october = self.rows(LEDGER + "entries/", month="2026-10", supplier_id=self.supplier.pk)
        november = self.rows(LEDGER + "entries/", month="2026-11", supplier_id=self.supplier.pk)
        self.assertNotIn(invoice["id"], [entry["payable_id"] for entry in october])
        self.assertEqual([(entry["payable_id"], entry["amount"]) for entry in november], [(invoice["id"], "1100.00")])
        selected = self.rows(APPLICATIONS, supplier_id=self.supplier.pk, due_through_month="2026-12")
        self.assertEqual([(month["month"], row["requestable_amount"]) for month in selected
                          for row in month["payables"] if row["id"] == invoice["id"]], [("2026-11", "1100.00")])
        for month in ("2026-10", "2026-11"):
            self.assertNotIn(invoice["id"], [row["id"] for row in self.rows(DUE, month=month, supplier_id=self.supplier.pk)])
        self.assertEqual([row["confirmed_amount"] for row in self.rows(DUE, month="2026-12", supplier_id=self.supplier.pk)
                          if row["id"] == invoice["id"]], ["1100.00"])
        with patch("apps.finance.supplier_payment_application_serializers.timezone", wraps=timezone) as clock:
            clock.localdate.return_value = date(2026, 12, 4)
            application = self.client.post("/api/v1/finance/supplier-payment-applications/", {
                "supplier_id": str(self.supplier.pk), "applied_on": "2026-12-04", "payee": "隔离供应商",
                "lines": [{"payable_id": invoice["id"], "amount": "1100.00"}],
            }, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(application.status_code, 201, application.data)
        payment_line = application.data["data"]["lines"][0]
        self.assertEqual((payment_line["payable_id"], payment_line["month"], payment_line["confirmed_amount"]),
                         (invoice["id"], "2026-11", "1100.00"))

    def test_short_delivery_requires_procurement_completion_and_supplier_reference(self):
        self.make_package()
        first, _ = self.receive_package("2026-10-27", [(0, "1100")])
        self.inspect_package(first)
        short, _ = self.receive_package("2026-11-04", [(1, "2000")])
        self.inspect_package(short)
        url, payable = self.open_payable()
        self.assertEqual(self.price(url, payable, choice="AGREED", quantity=1000, reference="交货确认单 Q-1").status_code, 409)

        closed = self.client.post(self.order_url + "complete/", {"remark": "供应商签认最终交货"},
                                  format="json", HTTP_IF_MATCH=self.client.get(self.order_url)["ETag"])
        self.assertEqual(closed.status_code, 200, closed.data)
        url, payable = self.open_payable()
        self.assertIsNone(payable.data["data"]["amount"])
        self.assertEqual(self.price(url, payable, choice="AGREED", quantity=1000).status_code, 409)
        priced = self.price(url, payable, choice="AGREED", quantity=1000, reference="交货确认单 Q-1")
        self.assertEqual(priced.status_code, 200, priced.data)
        confirmed = self.confirm_payable(url, priced)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        row = confirmed.data["data"]["lines"][0]
        self.assertEqual((row["amount"], row["package"]["short_delivery_reference"]), ("1000.00", "交货确认单 Q-1"))
        self.assertIn("供应商签认最终交货", row["package"]["purchase_completion"]["remark"])

    def test_quality_return_does_not_complete_package(self):
        self.make_package()
        first, _ = self.receive_package("2026-10-29", [(0, "1100")])
        self.inspect_package(first)
        last, _ = self.receive_package("2026-11-01", [(1, "2200")])
        self.inspect_package(last, returned="100")
        url, pending = self.open_payable()
        row = pending.data["data"]["lines"][0]
        self.assertEqual(row["package"]["state"], "WAITING_COMPONENTS")
        self.assertIsNone(pending.data["data"]["due_month"])
        self.assertIn("100.0000", [source["missing_quantity"] for source in row["package"]["components"]])
        self.assertEqual(self.confirm_payable(url, self.price(url, pending)).status_code, 409)

    def legacy_package_payable(self, *, confirmed):
        self.make_package()
        with patch("apps.finance.purchase_payable_services.refresh_package_payables", return_value=[]):
            first, _ = self.receive_package("2026-10-27", [(0, "1100")])
            self.inspect_package(first)
        receipt = MaterialInboundLine.objects.get(pk=first["lines"][0]["id"])
        values = {"status": PurchasePayableStatus.WAITING_PAYMENT, "amount": "100.00", "confirmed_at": timezone.now(),
                  "confirmed_by_employee": self.employee} if confirmed else {}
        legacy = PurchasePayable.objects.create(number="AP-LEGACY-PACKAGE", material_inbound=receipt.inbound,
                                                supplier=self.supplier, currency_code_snapshot="CNY", **values)
        PurchasePayableLine.objects.create(
            payable=legacy, material_inbound_line=receipt, purchase_order_line=receipt.purchase_order_line,
            source_unit_text_snapshot=receipt.source_unit_text_snapshot,
            accepted_quantity=receipt.accepted_quantity, settlement_quantity=receipt.accepted_quantity if confirmed else None,
            amount="100.00" if confirmed else None,
        )
        return legacy

    def test_group_old_unconfirmed_sources_without_changing_receipts(self):
        legacy = self.legacy_package_payable(confirmed=False)
        url = f"{ROOT}{legacy.pk}/"
        original = self.client.get(url)
        self.assertTrue(original.data["data"]["can_sync_packages"])
        self.assertEqual(self.price(url, original).status_code, 409)
        grouped = self.client.patch(url + "pricing/", {"lines": [], "sync_packages": True}, format="json",
                                    HTTP_IF_MATCH=original["ETag"])
        self.assertEqual(grouped.status_code, 200, grouped.data)
        self.assertNotEqual(grouped.data["data"]["id"], original.data["data"]["id"])
        self.assertEqual(grouped.data["data"]["lines"][0]["package"]["state"], "WAITING_COMPONENTS")
        self.assertTrue(legacy.lines.get().batch_detail)
        self.assertEqual(self.rows(APPLICATIONS, supplier_id=self.supplier.pk), [])

    def test_prices_only_the_selected_legacy_package_and_confirms_it_once(self):
        legacy = self.legacy_package_payable(confirmed=False)
        with patch("apps.finance.purchase_payable_services.refresh_package_payables", return_value=[]):
            second, _ = self.receive_package("2026-11-05", [(1, "2220")])
            self.inspect_package(second)

        row, = self.rows(ROOT + "lines/", q=self.task.task_number)
        summary = row["package_summary"]
        self.assertEqual(summary["legacy_pricing"], {
            "state": "READY", "has_difference": True, "can_close_short": False,
        })
        self.assertFalse(PurchasePayable.objects.filter(set_anchor_line__isnull=False).exists())

        url = f"{ROOT}{legacy.pk}/"
        source = self.client.get(url)
        payload = {
            "package_anchor_id": summary["anchor_component_id"],
            "lines": [{"line_id": row["line_id"], "unit_price": "1.25", "price_unit_text": "套",
                       "settlement_basis": "ORDER", "selection_quantity": "1100"}],
        }
        wrong_anchor = self.client.patch(url + "pricing/", {
            **payload, "package_anchor_id": self.order["lines"][1]["id"],
        }, format="json", HTTP_IF_MATCH=source["ETag"])
        self.assertEqual(wrong_anchor.status_code, 409, wrong_anchor.data)
        self.assertFalse(legacy.lines.get().batch_detail)

        saved = self.client.patch(url + "pricing/", payload, format="json", HTTP_IF_MATCH=source["ETag"])
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertNotEqual(saved.data["source_etag"], source["ETag"])
        grouped = saved.data["data"]
        self.assertNotEqual(grouped["id"], str(legacy.pk))
        self.assertEqual((grouped["status"], grouped["amount"]), ("WAITING_FINANCE_CONFIRM", "1375.00"))
        self.assertEqual(grouped["lines"][0]["quantity_review"]["settlement_basis"], "ORDER")
        self.assertTrue(legacy.lines.get().batch_detail)
        late_retry = self.client.patch(url + "pricing/", payload, format="json", HTTP_IF_MATCH=source["ETag"])
        self.assertEqual(late_retry.status_code, 412, late_retry.data)

        confirmed = self.confirm_payable(f"{ROOT}{grouped['id']}/", saved)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data["data"]["status"], "WAITING_PAYMENT")
        self.assertEqual(PurchasePayable.objects.filter(status=PurchasePayableStatus.WAITING_PAYMENT).count(), 1)

    def test_old_package_is_closed_only_when_complete_by_cut_off_day(self):
        legacy = self.legacy_package_payable(confirmed=False)
        cut_off = legacy.material_inbound.inbound_date
        self.assertEqual(pending_payables(cut_off), ([], [legacy]))
        with patch("apps.finance.purchase_payable_services.refresh_package_payables", return_value=[]):
            batch, _ = self.receive_package((cut_off + timedelta(days=1)).isoformat(), [(1, "2200")])
            self.inspect_package(batch)
        self.assertIn(legacy, pending_payables(cut_off)[1])
        self.assertFalse(self.legacy_row(legacy, cut_off)["covered_by_opening"])

    def test_old_package_complete_by_cut_off_day_is_closed(self):
        legacy = self.legacy_package_payable(confirmed=False)
        cut_off = legacy.material_inbound.inbound_date
        with patch("apps.finance.purchase_payable_services.refresh_package_payables", return_value=[]):
            batch, _ = self.receive_package(cut_off.isoformat(), [(1, "2200")])
            self.inspect_package(batch)
        self.assertIn(legacy, pending_payables(cut_off)[0])
        self.assertTrue(self.legacy_row(legacy, cut_off)["covered_by_opening"])

    def legacy_row(self, legacy, cut_off):
        with override_settings(FINANCE_PAYABLE_CUT_OFF_DATE=cut_off):
            return next(row for row in self.rows(ROOT + "lines/") if row["payable_id"] == str(legacy.pk))

    def test_legacy_package_list_groups_before_pagination_and_finds_unreceived_component(self):
        legacy = self.legacy_package_payable(confirmed=False)
        rows = self.rows(ROOT + "lines/", q="套餐部件")
        self.assertEqual([row["payable_id"] for row in rows], [str(legacy.pk)])
        with patch("apps.finance.purchase_payable_services.refresh_package_payables", return_value=[]):
            second, _ = self.receive_package("2026-10-28", [(1, "1000")])
            self.inspect_package(second)
        receipt = MaterialInboundLine.objects.get(pk=second["lines"][0]["id"])
        other = PurchasePayable.objects.create(number="AP-LEGACY-SECOND", material_inbound=receipt.inbound,
                                               supplier=self.supplier, currency_code_snapshot="CNY")
        PurchasePayableLine.objects.create(
            payable=other, material_inbound_line=receipt, purchase_order_line=receipt.purchase_order_line,
            source_unit_text_snapshot=receipt.source_unit_text_snapshot, accepted_quantity=receipt.accepted_quantity,
        )

        for query in (self.task.task_number, "套餐部件"):
            response = self.client.get(ROOT + "lines/", {"q": query, "page_size": 1})
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["meta"]["total"], 1)
            row, = response.data["data"]
            self.assertEqual(row["status_display"], "待归并")
            self.assertIsNone(row["amount"])
            summary = row["package_summary"]
            self.assertEqual((summary["order_quantity"], summary["reference_unit_price"], summary["reference_amount"]),
                             ("1100", "1.0000", "1100.00"))
            self.assertEqual(len(summary["components"]), 2)
            self.assertEqual(summary["anchor_component_id"], str(self.order["lines"][0]["id"]))
            component = next(part for part in summary["components"] if part["name"] == "套餐部件")
            self.assertEqual(component["purchase_material"]["part_name_snapshot"], "套餐部件")
            self.assertEqual(component["batches"][0]["inbound_number"], second["inbound_number"])

        self.assertFalse(PurchasePayable.objects.filter(set_anchor_line__isnull=False).exists())
        self.assertIsNone(legacy.lines.get().unit_price)
        PurchaseOrderLine.objects.filter(pk=self.order["lines"][1]["id"]).update(section_title_snapshot="辅料类")
        filtered_row, = self.rows(ROOT + "lines/", q=self.task.task_number, material_section="AUXILIARY")
        self.assertEqual(filtered_row["status_display"], "待归并")
        self.assertEqual([part["name"] for part in filtered_row["package_summary"]["components"]], ["套餐部件"])
        self.assertEqual(len(filtered_row["package_summary"]["full_components"]), 2)
        self.assertEqual(self.rows(ROOT + "lines/", material_section="PACKAGING"), [])

    def test_existing_confirmed_source_prevents_new_package_charge(self):
        legacy = self.legacy_package_payable(confirmed=True)
        final, _ = self.receive_package("2026-11-05", [(1, "2200")])
        self.inspect_package(final)
        url = f"{ROOT}{legacy.pk}/"
        old = self.client.get(url).data["data"]
        self.assertEqual((old["amount"], old["lines"][0]["settlement_quantity"]), ("100.00", "1100.0000"))
        _, package = self.open_payable()
        self.assertFalse(package.data["data"]["can_price"])
        self.assertTrue(package.data["data"]["lines"][0]["package"]["historical_payable"])
        self.assertEqual(package.data["data"]["lines"][0]["package"]["state"], "NEEDS_REVIEW")
        available = self.rows(APPLICATIONS, supplier_id=self.supplier.pk)
        self.assertEqual([(row["id"], row["requestable_amount"]) for month in available for row in month["payables"]],
                         [(old["id"], "100.00")])
