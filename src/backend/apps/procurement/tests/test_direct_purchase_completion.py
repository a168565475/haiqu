"""先收货后补采购：沿用原质检和退货，不生成第二批入库。"""
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from apps.finance.purchase_payable_models import PurchasePayableLine
from apps.inventory.models import MaterialInbound, PublicStockBalance
from apps.inventory.tests import test_inventory_api as inventory_fixture
from apps.inventory.tests.test_direct_receiving import DirectReceivingApi, ROOT

from ..api.serializers import PurchaseOrderListSerializer
from ..models import PurchaseOrder, PurchaseReturn, Supplier
from ..selectors import purchase_orders_with_context
from . import test_catalog_pipe_weight_flow as pipe_fixture
from . import test_purchase_groups as group_fixture
from .test_multi_product_purchase import MultiProductPurchaseFixture


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class DirectPurchaseCompletionTests(DirectReceivingApi, MultiProductPurchaseFixture, APITestCase):
    confirm_quality = inventory_fixture.MaterialInventoryApiTests.confirm_quality

    def setUp(self):
        super().setUp()
        self.user.user_permissions.add(*Permission.objects.filter(
            codename__in=["confirm_purchasereturn", "complete_purchasereturn"],
        ))
        self.supplier.supplier_categories = ["HARDWARE"]
        self.supplier.save(update_fields=["supplier_categories"])

    def direct(self, quantity, supplier=None):
        page = self.lines()
        payload = self.request_body(page, received_quantity=quantity)
        if supplier:
            payload["items"][0]["supplier_id"] = str(supplier.pk)
        return self.post_receipt(page, payload)

    def order(self, batch):
        result = self.client.get(f"/api/v1/purchase-orders/{batch['id']}/details/")
        self.assertEqual(result.status_code, 200, result.data)
        return result.data["data"]

    def close(self, batch, expected, remark=""):
        url = f"/api/v1/purchase-orders/{batch['id']}/"
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200, detail.data)
        result = self.client.post(url + "complete/", {"remark": remark}, format="json", HTTP_IF_MATCH=detail["ETag"])
        self.assertEqual(result.status_code, expected, result.data)

    def test_one_receipt_updates_both_later_batches_without_extra_queries_per_order(self):
        receipt = self.direct("300")
        self.create_group()
        first, second = self.batch("100"), self.batch("200")
        for batch in (first, second):
            completion = self.order(batch)["completion"]
            self.assertFalse(completion["can_complete"])
            self.assertEqual(completion["inbound_status"], "PENDING_QUALITY")
        self.assertIn("待品质确认", self.detail().data["data"]["completion"]["blocked_reason"])
        self.close(first, 409)
        reviewed = self.confirm_quality(receipt)
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        orders = list(purchase_orders_with_context(PurchaseOrder.objects.filter(purchase_group_id=self.group_id)))
        self.assertEqual(len(orders), 2)
        with CaptureQueriesContext(connection) as single:
            PurchaseOrderListSerializer(orders[:1], many=True).data
        with CaptureQueriesContext(connection) as page:
            rows = PurchaseOrderListSerializer(orders, many=True).data
        self.assertEqual(len(single), len(page))
        self.assertTrue(all(row["completion"]["can_complete"] for row in rows))
        self.assertEqual([row["display_status"] for row in self.detail().data["data"]["batches"]], ["COMPLETED"] * 2)
        for batch in (first, second):
            detail = self.order(batch)
            self.assertEqual(detail["display_status"], "COMPLETED")
            self.assertEqual(detail["completion"]["inbound_status"], "COMPLETED")
            self.close(batch, 200)
        group = self.detail()
        self.assertTrue(group.data["data"]["completion"]["can_complete"])
        closed = self.client.post(f"/api/v1/purchase-groups/{self.group_id}/complete/", {"remark": "本次采购结束"},
                                  format="json", HTTP_IF_MATCH=group["ETag"])
        self.assertEqual(closed.status_code, 200, closed.data)
        self.assertEqual(MaterialInbound.objects.count(), 1)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 300)
        self.assertEqual(PurchasePayableLine.objects.get().accepted_quantity, 300)

    def test_return_blocks_closing_until_finished_and_is_not_subtracted_twice(self):
        receipt = self.direct("300")
        self.create_group()
        batch = self.batch("250")
        reviewed = self.confirm_quality(receipt, return_quantity="50")
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        record = PurchaseReturn.objects.get()
        for status, action in (("QUALITY_GENERATED", "confirm"), ("PROCUREMENT_CONFIRMED", "complete")):
            detail = self.order(batch)
            self.assertEqual(detail["completion"]["return_status"], status)
            self.assertFalse(detail["completion"]["can_complete"])
            self.assertFalse(self.detail().data["data"]["completion"]["can_complete"])
            self.assertNotEqual(detail["display_status"], "COMPLETED")
            self.close(batch, 409, "尚有退货")
            url = f"/api/v1/purchase-returns/{record.pk}/"
            result = self.client.post(url + action + "/", {}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"])
            self.assertEqual(result.status_code, 200, result.data)
        detail = self.order(batch)
        self.assertEqual(Decimal(detail["lines"][0]["accepted_quantity"]), 250)
        self.assertEqual(detail["completion"]["inbound_status"], "COMPLETED")
        self.assertEqual(detail["completion"]["return_completed_count"], 1)
        self.assertEqual(detail["display_status"], "COMPLETED")
        self.close(batch, 400)
        self.close(batch, 200, "退货已办完")
        self.assertEqual(PurchaseReturn.objects.count(), 1)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 250)

    def test_direct_return_filter_matches_order_completion(self):
        receipt = self.direct("300")
        self.create_group()
        batch = self.batch("250")
        reviewed = self.confirm_quality(receipt, return_quantity="50")
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        record = PurchaseReturn.objects.get()
        for status, action in (("QUALITY_GENERATED", "confirm"), ("PROCUREMENT_CONFIRMED", "complete"), ("COMPLETED", None)):
            with self.subTest(status=status):
                detail = self.order(batch)
                self.assertEqual(detail["completion"]["return_status"], status)
                self.assertEqual([row["id"] for row in detail["returns"]], [str(record.pk)])
                params = {"purchase_order_id": batch["id"], "purchase_scope": "STANDARD"}
                rows = self.client.get("/api/v1/purchase-returns/", params).data["data"]
                self.assertEqual(rows, detail["returns"])
                self.assertEqual(len(rows[0]["lines"]), 1)
                self.assertEqual(rows[0]["status"], status)
                stats = self.client.get("/api/v1/purchase-returns/stats/", params).data["data"]
                self.assertEqual((stats["total"], stats[status]), (1, 1))
                for criterion in ("NONE", "QUALITY_GENERATED", "PROCUREMENT_CONFIRMED", "COMPLETED", "MISSING"):
                    response = self.client.get("/api/v1/purchase-orders/", {"return_status": criterion})
                    self.assertEqual(response.status_code, 200, response.data)
                    ids = {str(item["id"]) for item in response.data["data"]}
                    self.assertEqual(str(batch["id"]) in ids, criterion == status, criterion)
            if action:
                url = f"/api/v1/purchase-returns/{record.pk}/"
                result = self.client.post(url + action + "/", {}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"])
                self.assertEqual(result.status_code, 200, result.data)

    def test_direct_return_does_not_match_another_supplier_or_uncredited_batch(self):
        other = Supplier.objects.create(supplier_number="GYS90102", supplier_type="MATERIAL",
            supplier_categories=["HARDWARE"], supplier_name="其他供应商", payment_cycle="MONTHLY")
        for supplier in (other, self.supplier):
            receipt = self.direct("100", supplier)
            self.assertEqual(self.confirm_quality(receipt, return_quantity="10").status_code, 200)
        self.create_group()
        first, second = self.batch("90"), self.batch("100")
        root = "/api/v1/purchase-returns/"
        params = {"purchase_order_id": first["id"]}
        rows = self.client.get(root, params).data["data"]
        self.assertEqual([str(row["supplier_id"]) for row in rows], [str(self.supplier.pk)])
        self.assertEqual(self.client.get(root, {**params, "supplier_id": other.pk}).data["data"], [])
        self.assertEqual(self.client.get(root, {"purchase_order_id": second["id"]}).data["data"], [])
        self.assertEqual(self.order(second)["returns"], [])
        self.assertEqual(self.client.get(root + "stats/", {"purchase_order_id": second["id"]}).data["data"]["total"], 0)

    def test_unrelated_supplier_does_not_authorize_completion(self):
        other = Supplier.objects.create(supplier_number="GYS90101", supplier_type="MATERIAL",
            supplier_categories=["HARDWARE"], supplier_name="另一家材料商", payment_cycle="MONTHLY")
        receipt = self.direct("100", other)
        self.assertEqual(self.confirm_quality(receipt).status_code, 200)
        self.create_group()
        batch = self.batch("100")
        self.assertFalse(self.order(batch)["completion"]["can_complete"])
        self.close(batch, 409)


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class DirectPipeCompletionTests(DirectReceivingApi, APITestCase):
    make_task = pipe_fixture.CatalogPipeWeightFlowTests.make_task
    make_product_line = pipe_fixture.CatalogPipeWeightFlowTests.make_product_line
    make_bom = pipe_fixture.CatalogPipeWeightFlowTests.make_bom
    setUp = pipe_fixture.CatalogPipeWeightFlowTests.setUp
    get_source = pipe_fixture.CatalogPipeWeightFlowTests.get_source
    detail = pipe_fixture.CatalogPipeWeightFlowTests.detail
    batch_payload = pipe_fixture.CatalogPipeWeightFlowTests.batch_payload
    batch = group_fixture.PurchaseGroupApiTests.batch

    def test_completed_roots_are_not_compared_to_purchase_weight(self):
        page = self.lines("TUBE")
        receipt = self.post_receipt(page, self.request_body(page, section="TUBE", received_bar_count=4))
        source = self.get_source(self.task).data["data"]
        group = self.client.post("/api/v1/purchase-groups/", {
            "production_task_id": str(self.task.pk), "bom_id": str(self.bom.pk), "source_revision": source["source_revision"],
        }, format="json")
        self.assertEqual(group.status_code, 201, group.data)
        self.group_id = group.data["data"]["id"]
        self.line_id = group.data["data"]["progress"]["lines"][0]["id"]
        batch = self.batch("9.9998")
        record = receipt.data["data"]
        checked = self.client.post(ROOT + f"quality-batches/{record['id']}/confirm/", {"items": [{
            "line_id": record["lines"][0]["id"], "expected_received_quantity": 4, "return_bar_count": 0,
        }]}, format="json")
        self.assertEqual(checked.status_code, 200, checked.data)
        response = self.client.get(f"/api/v1/purchase-orders/{batch['id']}/details/")
        self.assertEqual(response.status_code, 200, response.data)
        detail = response.data["data"]
        self.assertEqual(detail["completion"]["inbound_status"], "COMPLETED")
        self.assertEqual(detail["display_status"], "COMPLETED")
        self.assertTrue(detail["completion"]["can_complete"])
        self.assertEqual(detail["lines"][0]["accepted_bar_count"], 4)
