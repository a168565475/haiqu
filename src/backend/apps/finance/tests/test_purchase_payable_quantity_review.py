from decimal import Decimal

from django.contrib.auth.models import Permission
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.inventory.models import MaterialInbound
from apps.inventory.tests import test_purchase_saved_material_receipts as saved_receipts
from apps.inventory.tests import test_pipe_root_receiving as root_receipts


ROOT = "/api/v1/finance/purchase-payables/"


class PayablePricing:
    def allow_pricing(self):
        self.user.user_permissions.add(*Permission.objects.filter(codename__in=[
            "view_purchasepayable", "change_purchasepayable", "confirm_purchasepayable",
        ]))
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))

    def detail(self, receipt):
        payable = MaterialInbound.objects.get(pk=receipt.data["data"]["id"]).purchase_payables.get()
        url = f"{ROOT}{payable.pk}/"
        response = self.client.get(url, HTTP_HOST="localhost")
        self.assertEqual(response.status_code, 200, response.data)
        return url, response

    def price(self, url, detail, basis=None, quantity=None):
        line = detail.data["data"]["lines"][0]
        changes = {"line_id": line["line_id"], "unit_price": "2", "price_unit_text": line["accepted_unit"]}
        if basis is not None:
            changes.update(settlement_basis=basis, selection_quantity=str(quantity))
        return self.client.patch(url + "pricing/", {
            "tax_mode": "含税", "freight_mode": "含运费", "lines": [changes],
        }, format="json", HTTP_HOST="localhost", HTTP_IF_MATCH=detail["ETag"])

    def confirm(self, url, priced):
        self.assertEqual(priced.status_code, 200, priced.data)
        confirmed = self.client.post(url + "confirm/", {}, format="json", HTTP_HOST="localhost", HTTP_IF_MATCH=priced["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        return confirmed.data["data"]


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class PurchasePayableQuantityReviewTests(PayablePricing, APITestCase):
    payload = saved_receipts.PurchaseSavedMaterialReceiptsTests.payload
    receive = saved_receipts.PurchaseSavedMaterialReceiptsTests.receive
    confirm_quality = saved_receipts.PurchaseSavedMaterialReceiptsTests.confirm_quality

    def setUp(self):
        saved_receipts.PurchaseSavedMaterialReceiptsTests.setUp(self)
        self.allow_pricing()
        self.purchase_line.actual_purchase_quantity = Decimal("1100")
        self.purchase_line.amount = Decimal("2200")
        self.purchase_line.material_attributes_snapshot = {
            "fields": [{"key": "hardware_color", "label": "颜色", "value": "黑色"}],
        }
        self.purchase_line.save(update_fields=["actual_purchase_quantity", "amount", "material_attributes_snapshot"])

    def test_matching_quantity_confirms_without_tax_or_freight_terms(self):
        receipt = self.receive(quantity="1100", expected="1100")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        self.assertEqual(self.confirm_quality(receipt).status_code, 200)
        url, detail = self.detail(receipt)
        line = detail.data["data"]["lines"][0]
        priced = self.client.patch(url + "pricing/", {
            "lines": [{"line_id": line["line_id"], "unit_price": "2", "price_unit_text": line["accepted_unit"]}],
        }, format="json", HTTP_HOST="localhost", HTTP_IF_MATCH=detail["ETag"])
        self.assertEqual(priced.status_code, 200, priced.data)
        self.assertEqual(priced.data["data"]["status"], "WAITING_FINANCE_CONFIRM")
        self.assertIsNone(priced.data["data"]["blocked_reason"])
        self.assertIsNone(priced.data["data"]["lines"][0]["blocked_reason"])

        final = self.confirm(url, priced)
        self.assertEqual(final["status"], "WAITING_PAYMENT")
        self.assertEqual(final["amount"], "2200.00")
        self.assertIsNone(final["tax_mode"])
        self.assertIsNone(final["freight_mode"])
        self.assertEqual(final["lines"][0]["quantity_review"]["settlement_basis"], "MATCHED")

    def test_overreceipt_options_save_agreement_without_changing_warehouse_and_search_by_task(self):
        receipt = self.receive(quantity="1120", expected="1100")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        self.assertEqual(self.confirm_quality(receipt).status_code, 200)
        url, detail = self.detail(receipt)
        draft = self.price(url, detail)
        self.assertEqual(draft.status_code, 200, draft.data)
        self.assertIsNone(draft.data["data"]["amount"])
        self.assertFalse(draft.data["data"]["can_confirm"])
        bad_choice = self.price(url, draft, "ORDER", "1120")
        self.assertEqual(bad_choice.status_code, 409, bad_choice.data)
        for basis, quantity, amount in [("ORDER", 1100, "2200.00"), ("ACCEPTED", 1120, "2240.00"), ("AGREED", 1110, "2220.00")]:
            draft = self.price(url, draft, basis, quantity)
            self.assertEqual(draft.status_code, 200, draft.data)
            self.assertEqual(draft.data["data"]["amount"], amount)
        final = self.confirm(url, draft)
        response = self.client.get(url, HTTP_HOST="localhost")
        line = response.data["data"]["lines"][0]
        review = line["quantity_review"]
        self.assertEqual((review["settlement_basis"], Decimal(review["selection_quantity"])), ("AGREED", 1110))
        self.assertEqual((Decimal(review["difference_quantity"]), line["amount"]), (20, "2220.00"))
        self.assertEqual(final["confirmed_by"]["name"], self.employee.display_name)
        source = MaterialInbound.objects.get(pk=receipt.data["data"]["id"]).lines.get()
        self.assertEqual((source.received_quantity, source.accepted_quantity), (1120, 1120))
        listing = self.client.get(ROOT + "lines/", {"q": self.task.task_number}, HTTP_HOST="localhost")
        self.assertEqual(listing.status_code, 200, listing.data)
        self.assertEqual([(row["production_task_number"], row["color"]) for row in listing.data["data"]],
                         [(self.task.task_number, "黑色")])

    def test_second_batch_can_confirm_first_and_split_locations_are_priced_once(self):
        first = self.receive(quantity="600", expected="1100")
        second_payload = self.payload(quantity="200", expected="500")
        second_payload["items"].append({**second_payload["items"][0],
            "location_id": self.second_location_id, "received_quantity": "320"})
        second = self.client.post("/api/v1/material-inventory/receivings/", second_payload, format="json")
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(self.confirm_quality(second).status_code, 200)
        url, detail = self.detail(second)
        row, = detail.data["data"]["lines"]
        review = row["quantity_review"]
        self.assertEqual([Decimal(review[key]) for key in (
            "order_quantity", "expected_quantity", "received_quantity", "order_limit", "accepted_quantity",
        )], [1100, 500, 520, 500, 520])
        self.assertEqual(len(row["receipt_sources"]), 2)
        self.assertEqual(self.confirm(url, self.price(url, detail, "ORDER", 500))["amount"], "1000.00")
        self.assertEqual(self.confirm_quality(first).status_code, 200)
        url, detail = self.detail(first)
        self.assertEqual(self.confirm(url, self.price(url, detail, "ORDER", 600))["amount"], "1200.00")

    def test_quality_return_clears_affected_selection_and_preserves_saved_price(self):
        receipt = self.receive(quantity="1120", expected="1100")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        url, detail = self.detail(receipt)
        draft = self.price(url, detail, "ACCEPTED", 1120)
        self.assertEqual(draft.status_code, 200, draft.data)
        self.assertFalse(draft.data["data"]["can_confirm"])
        self.assertEqual(self.confirm_quality(receipt, return_quantity="10").status_code, 200)
        url, detail = self.detail(receipt)
        line = detail.data["data"]["lines"][0]
        review = line["quantity_review"]
        self.assertEqual([Decimal(review[key]) for key in ("received_quantity", "return_quantity", "accepted_quantity")], [1120, 10, 1110])
        self.assertEqual(line["unit_price"], "2.0000")
        self.assertIsNone(review["selection_quantity"])
        self.assertIsNone(line["amount"])
        self.assertFalse(detail.data["data"]["can_confirm"])
        self.assertEqual(self.confirm(url, self.price(url, detail, "ACCEPTED", 1110))["amount"], "2220.00")

    def test_old_unconfirmed_batch_recovers_expected_quantity_and_keeps_earlier_confirmed_amount(self):
        first = self.receive(quantity="600", expected="1100")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(self.confirm_quality(first).status_code, 200)
        first_url, detail = self.detail(first)
        self.assertEqual(self.confirm(first_url, self.price(first_url, detail, "ACCEPTED", 600))["amount"], "1200.00")
        original = MaterialInbound.objects.get(pk=first.data["data"]["id"]).purchase_payables.get().lines.get()
        original.settlement_basis = ""
        original.settlement_quantity = None
        original.quantity_snapshot = {}
        original.save(update_fields=["settlement_basis", "settlement_quantity", "quantity_snapshot"])

        second = self.receive(quantity="520", expected="500")
        self.assertEqual(second.status_code, 201, second.data)
        source = MaterialInbound.objects.get(pk=second.data["data"]["id"]).lines.get()
        self.assertEqual(Decimal(source.calculation_snapshot.pop("purchase_receipt_expected_quantity")), 500)
        source.save(update_fields=["calculation_snapshot"])
        self.assertEqual(self.confirm_quality(second).status_code, 200)
        second_url, detail = self.detail(second)
        review = detail.data["data"]["lines"][0]["quantity_review"]
        self.assertEqual([Decimal(review[key]) for key in (
            "expected_quantity", "previously_settled_quantity", "order_limit", "accepted_option",
        )], [500, 600, 500, 520])
        self.assertEqual(self.confirm(second_url, self.price(second_url, detail, "ACCEPTED", 520))["amount"], "1040.00")
        original.refresh_from_db()
        self.assertEqual((original.accepted_quantity, original.amount), (Decimal("600"), Decimal("1200")))
        self.assertEqual(self.client.get(first_url, HTTP_HOST="localhost").data["data"]["amount"], "1200.00")

    def test_earlier_return_releases_order_capacity_and_invalidates_later_draft(self):
        first = self.receive(quantity="600", expected="1100")
        second = self.receive(quantity="520", expected="500")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(self.confirm_quality(second).status_code, 200)
        url, detail = self.detail(second)
        draft = self.price(url, detail, "ORDER", 500)
        self.assertEqual(draft.data["data"]["amount"], "1000.00")
        self.assertEqual(self.confirm_quality(first, return_quantity="50").status_code, 200)
        stale = self.client.post(url + "confirm/", {}, format="json", HTTP_HOST="localhost", HTTP_IF_MATCH=draft["ETag"])
        self.assertEqual(stale.status_code, 412, stale.data)
        _, detail = self.detail(second)
        review = detail.data["data"]["lines"][0]["quantity_review"]
        self.assertEqual((Decimal(review["expected_quantity"]), Decimal(review["order_limit"])), (500, 520))
        self.assertIsNone(review["selection_quantity"])
        self.assertEqual(self.confirm(url, self.price(url, detail, "ORDER", 520))["amount"], "1040.00")


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False)
class PurchasePayableRootQuantityReviewTests(PayablePricing, APITestCase):
    make_order = root_receipts.PipeRootReceivingTests.make_order
    setUp = root_receipts.PipeRootReceivingTests.setUp
    receive = root_receipts.PipeRootReceivingTests.receive
    inspect = root_receipts.PipeRootReceivingTests.inspect

    def test_selected_roots_use_order_ratio_and_cumulative_kilogram_rounding(self):
        self.allow_pricing()
        self.line.actual_purchase_quantity = self.line.actual_purchase_weight_kg = Decimal("10")
        self.line.actual_bar_count, self.line.actual_purchase_meters = 3, 18
        self.line.save()
        first = self.receive(1, 3)
        self.inspect(first, 0)
        url, detail = self.detail(first)
        confirmed = self.confirm(url, self.price(url, detail, "ORDER", 1))
        self.assertEqual(Decimal(confirmed["lines"][0]["settlement_quantity"]), Decimal("3.3333"))
        second = self.receive(3, 2, remark="多收一根")
        source = self.inspect(second, 0)
        url, detail = self.detail(second)
        bad = self.price(url, detail, "AGREED", "1.5")
        self.assertEqual(bad.status_code, 400, bad.data)
        priced = self.price(url, detail, "AGREED", 2)
        final = self.confirm(url, priced)["lines"][0]
        self.assertEqual(Decimal(final["settlement_quantity"]), Decimal("6.6667"))
        self.assertEqual(Decimal(final["quantity_review"]["selection_quantity"]), 2)
        self.assertEqual(final["quantity_review"]["receipt_unit"], "根")
        self.assertEqual(source.accepted_bar_count, 3)
