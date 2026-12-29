"""包材按整单一口价：到齐才挂一笔，分批、多送都不重复收，少送按谈好的金额结。"""
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from apps.inventory.models import Warehouse, WarehouseZone
from apps.inventory.tests import test_inventory_api as inventory_fixture
from apps.procurement.models import PurchaseOrder, PurchaseReturn, PurchaseReturnStatus, SupplierPurchaseSheet
from apps.procurement.purchase_sheet_pdf import build_supplier_purchase_sheet_pdf
from apps.procurement.purchase_sheet_xlsx import build_supplier_purchase_sheet_xlsx
from apps.procurement.set_pricing import sheet_whole_order
from apps.procurement.tests import test_packaging_purchase as purchase_fixture
from apps.reference_data.models import ProductCategory

from ..purchase_payable_models import PurchasePayable

PACKAGING = purchase_fixture.PACKAGING
INVENTORY = "/api/v1/material-inventory/"
PAYABLES = "/api/v1/finance/purchase-payables/"


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=False)
class WholeOrderPayableTests(APITestCase):
    make_task = purchase_fixture.PackagingPurchaseTests.make_task
    make_product_line = purchase_fixture.PackagingPurchaseTests.make_product_line
    make_bom = purchase_fixture.PackagingPurchaseTests.make_bom
    grant_packaging = purchase_fixture.PackagingPurchaseTests.grant_packaging
    prepare = purchase_fixture.PackagingPurchaseTests.prepare
    confirm_quality = inventory_fixture.MaterialInventoryApiTests.confirm_quality

    def setUp(self):
        purchase_fixture.PackagingPurchaseTests.setUp(self)
        self.grant_packaging()
        category, _ = ProductCategory.objects.get_or_create(item_type="MATERIAL", category_name="包材")
        self.inventory_material.category = category
        self.inventory_material.save(update_fields=["category"])
        warehouse = Warehouse.objects.create(warehouse_number="WHOLE-WH", warehouse_name="包材仓", warehouse_type="MATERIAL")
        self.zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name="包材区")
        self.groups = self.prepare()
        self.fields = {"group_ids": [group["id"] for group in self.groups], "batch_session_id": str(uuid4())}

    def line(self, group=0, *, price="180", quantity="500", **pricing):
        line_id = self.groups[group]["progress"]["lines"][0]["id"]
        return {"purchase_group_line_id": line_id, "actual_purchase_quantity": quantity, "unit_price": None,
                "supplier_id": str(self.supplier.pk),
                "delivery_date": (timezone.localdate() + timedelta(days=10)).isoformat(),
                "set_pricing": {"anchor_id": line_id, "quantity": 1, "unit_price": price, "whole_order": True, **pricing}}

    def buy(self, *lines, status=200):
        page = self.client.get(PACKAGING + "batch-page/", self.fields)
        batch = {"batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": list(lines)}
        result = self.client.post(PACKAGING + "confirm-page/", {**self.fields, "batch": batch, "publish_sheets": False},
                                  format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(result.status_code, status, result.data)
        if status == 200:
            # 采购之后的收货、核价用全权账号，专看钱怎么算。
            type(self.user).objects.filter(pk=self.user.pk).update(is_superuser=True)
            self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        return result

    def receive(self, quantity, remaining, returned="0", remark=""):
        line = self.order.lines.get()
        received = self.client.post(INVENTORY + "receivings/", {
            "material_section": "PACKAGING", "client_request_id": str(uuid4()), "items": [{
                "purchase_order_line_id": str(line.pk), "zone_id": str(self.zone.pk),
                "received_quantity": quantity, "expected_remaining_quantity": remaining, "remark": remark}]}, format="json")
        self.assertEqual(received.status_code, 201, received.data)
        checked = self.confirm_quality(received, return_quantity=returned)
        self.assertEqual(checked.status_code, 200, checked.data)

    def open(self):
        payable = PurchasePayable.objects.get()
        response = self.client.get(f"{PAYABLES}{payable.pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        return response

    def price(self, detail, price="180", **changes):
        data = detail.data["data"]
        reference = changes.pop("reference", None)
        body = {"lines": [{"line_id": data["lines"][0]["line_id"], "unit_price": price, "price_unit_text": "整单", **changes}]}
        if reference:
            body["short_delivery_reference"] = reference
        return self.client.patch(f"{PAYABLES}{data['id']}/pricing/", body, format="json", HTTP_IF_MATCH=detail["ETag"])

    def confirm(self, priced):
        return self.client.post(f"{PAYABLES}{priced.data['data']['id']}/confirm/", {}, format="json", HTTP_IF_MATCH=priced["ETag"])

    def test_order_keeps_quantity_and_charges_the_total_once(self):
        self.buy(self.line(price="120.01"), self.line(1, price="59.99", quantity="800"))
        first, second = PurchaseOrder.objects.order_by("production_task_number_snapshot")
        for order, amount, quantity in ((first, "120.01", 500), (second, "59.99", 800)):
            line = order.lines.get()
            self.assertEqual((order.total_amount, line.amount, line.unit_price, line.actual_purchase_quantity),
                             (Decimal(amount), Decimal(amount), None, quantity))

    def test_split_deliveries_make_one_payable_when_complete(self):
        self.buy(self.line())
        self.order = PurchaseOrder.objects.get()
        self.receive("200", "500")
        early = self.open()
        row = early.data["data"]["lines"][0]
        self.assertEqual((row["package"]["whole_order"], row["package"]["state"], early.data["data"]["amount"]),
                         (True, "WAITING_COMPONENTS", None))
        self.assertEqual(early.data["data"]["status_display"], "待到齐")
        self.assertEqual(self.confirm(self.price(early)).status_code, 409)
        self.receive("300", "300")
        detail = self.open()
        priced = self.price(detail)
        self.assertEqual(priced.status_code, 200, priced.data)
        self.assertEqual(priced.data["data"]["amount"], "180.00")
        confirmed = self.confirm(priced)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual((confirmed.data["data"]["status"], confirmed.data["data"]["amount"]), ("WAITING_PAYMENT", "180.00"))
        listed, = self.client.get(PAYABLES + "lines/", {"status": "WAITING_PAYMENT"}).data["data"]
        self.assertEqual((listed["package_summary"]["whole_order"], listed["package_summary"]["name"], listed["accepted_unit"]),
                         (True, "纸箱", "整单"))
        self.assertEqual(Decimal(listed["package_summary"]["components"][0]["accepted_quantity"]), 500)

    def test_extra_delivery_costs_nothing_and_needs_no_choice(self):
        self.buy(self.line())
        self.order = PurchaseOrder.objects.get()
        self.receive("520", "500", remark="供应商多送")
        detail = self.open()
        self.assertFalse(detail.data["data"]["lines"][0]["quantity_review"]["selection_required"])
        priced = self.price(detail)
        self.assertEqual(priced.data["data"]["amount"], "180.00")
        self.assertEqual(self.confirm(priced).status_code, 200)

    def test_returned_goods_do_not_count_as_complete(self):
        self.buy(self.line())
        self.order = PurchaseOrder.objects.get()
        self.receive("500", "500", returned="20")
        self.assertEqual(self.open().data["data"]["lines"][0]["package"]["state"], "WAITING_COMPONENTS")
        PurchaseReturn.objects.update(status=PurchaseReturnStatus.COMPLETED)
        self.receive("20", "20")
        self.assertEqual(self.price(self.open()).data["data"]["amount"], "180.00")

    def test_short_delivery_settles_the_agreed_amount_after_purchase_is_closed(self):
        self.buy(self.line())
        self.order = PurchaseOrder.objects.get()
        self.receive("400", "500")
        agreed = {"settlement_basis": "AGREED", "selection_quantity": "1", "reference": "对方确认不补"}
        self.assertEqual(self.price(self.open(), "150", **agreed).status_code, 409)
        url = f"{PACKAGING}{self.order.purchase_group_id}/"
        closed = self.client.post(url + "complete/", {"remark": "少 100 张不补"}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"])
        self.assertEqual(closed.status_code, 200, closed.data)
        wrong = self.price(self.open(), "150", **{**agreed, "selection_quantity": "2"})
        self.assertEqual(wrong.status_code, 409, wrong.data)
        priced = self.price(self.open(), "150", **agreed)
        self.assertEqual((priced.status_code, priced.data["data"]["amount"]), (200, "150.00"), priced.data)
        self.assertEqual(self.confirm(priced).status_code, 200)

    def test_rejects_totals_that_are_not_this_materials_own(self):
        other = self.groups[0]["progress"]["lines"][1]["id"]
        for changes in ({"anchor_id": other}, {"quantity": 2}, {"unit_price": "180.005"}, {"unit_price": "0"}):
            line = self.line()
            line["set_pricing"].update(changes)
            self.buy(line, status=400)
        self.buy({**self.line(), "unit_price": "1"}, status=400)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_supplier_sheet_prints_whole_order_with_the_quantity(self):
        priced = self.line(1, quantity="10")
        priced.update(unit_price="2", set_pricing=None)
        self.buy(self.line(), priced)
        sheet = next(row for row in SupplierPurchaseSheet.objects.all() if sheet_whole_order(row.content_snapshot["lines"][0]))
        line, = sheet.content_snapshot["lines"]
        self.assertEqual((Decimal(line["quantity"]), line["unit"], line["unit_price"], Decimal(line["amount"])), (500, "PCS", "", 180))
        self.assertEqual(Decimal(sheet.content_snapshot["total_amount"]), 180)
        url = f"/api/v1/supplier-purchase-sheets/{sheet.pk}/"
        # 打开再保存不能把整单价改掉
        saved = self.client.patch(url, {"content": sheet.content_snapshot}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"])
        self.assertEqual(saved.status_code, 200, saved.data)
        published = self.client.post(url + "publish/", {}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"])
        self.assertEqual(published.status_code, 200, published.data)
        sheet.refresh_from_db()
        self.assertEqual(sheet.total_amount, 180)
        book = load_workbook(BytesIO(build_supplier_purchase_sheet_xlsx(sheet)))
        cells = [cell.value for row in book.active.iter_rows() for cell in row if cell.value not in (None, "")]
        self.assertIn("整单", cells)
        self.assertTrue(any(isinstance(value, (int, float)) and value == 180 for value in cells), cells)
        self.assertTrue(build_supplier_purchase_sheet_pdf(sheet))
