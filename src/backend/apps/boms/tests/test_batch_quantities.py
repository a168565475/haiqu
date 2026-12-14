from copy import copy
from decimal import Decimal

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.reference_data.models import ProductColor
from apps.sales_orders.models import SalesOrder, SalesOrderDeliveryBatch, SalesOrderDeliveryBatchLine, SalesOrderLine
from ..models import Bom, BomLine, BomSection
from . import test_bom_api as fixtures


class BomBatchQuantityTests(APITestCase):
    tearDown = fixtures.BomApiTests.tearDown

    def setUp(self):
        fixtures.BomApiTests.setUp(self)
        self.product_line.color_name_snapshot = "卡其色"
        self.product_line.quantity = 200
        self.product_line.save()
        self.silver = copy(self.product_line)
        self.silver.pk = None
        self.silver.line_number = 2
        self.silver.color_name_snapshot = "银灰色"
        self.silver.save()
        self.task.delivery_batches.filter(line_number=1).update(note="黄秀#23号银灰色", quantity=200)
        self.task.delivery_batches.filter(line_number=2).update(note="黄秀#20号卡其色", quantity=200)

    def create_bom(self, product_line):
        response = self.client.post("/api/v1/boms/", {
            "production_task_product_id": str(product_line.pk), "creation_method": "BLANK",
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return Bom.objects.get(pk=response.data["data"]["id"])

    @override_settings(FILE_VIRUS_SCAN_ENABLED=False)
    def test_each_color_uses_only_its_batches_even_when_task_total_matches(self):
        self.task.delivery_batches.filter(line_number=1).update(quantity=190)
        self.task.delivery_batches.filter(line_number=2).update(quantity=210)
        options = self.client.get("/api/v1/boms/options/").data["data"]["production_task_products"]
        self.assertEqual({row["color_name"]: row["batch_quantity"] for row in options},
                         {"银灰色": 190, "卡其色": 210})
        preview = self.client.post("/api/v1/boms/preview-import/", {
            "production_task_product_id": str(self.silver.pk),
            "workbook": fixtures.BomApiTests.workbook_bytes(self),
        }, format="multipart")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["data"]["quantity"]["batch_quantity"], 190)
        for product, expected in ((self.silver, 190), (self.product_line, 210)):
            bom = self.create_bom(product)
            self.assertEqual(bom.batch_quantity, expected)
            detail = self.client.get(f"/api/v1/boms/{bom.pk}/").data["data"]
            self.assertEqual(detail["batch_quantity_breakdown"], [expected])
            self.assertEqual(Decimal(detail["quantity_difference"]), expected - 200)
            self.assertTrue(detail["quantity_requires_confirmation"])

    def test_existing_draft_with_whole_task_total_can_be_confirmed_without_reason(self):
        bom = self.create_bom(self.silver)
        section = BomSection.objects.create(bom=bom, line_number=2, title="五金件", section_type="ACCESSORY")
        BomLine.objects.create(section=section, line_number=1, part_name="铆钉", unit="个", unit_consumption="1",
                               raw_values={"unit_material_weight_kg": "0.00467"})
        color = ProductColor.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        Bom.objects.filter(pk=bom.pk).update(
            source_metadata={}, calculation_summary={}, batch_quantity=400, quantity_difference=200,
            line_count=1, section_count=2, product_color=color, product_information_confirmed_at=bom.created_at,
        )
        detail = self.client.get(f"/api/v1/boms/{bom.pk}/")
        listed = self.client.get("/api/v1/boms/").data["data"][0]
        for row in (detail.data["data"], listed):
            self.assertEqual(Decimal(row["batch_quantity"]), 200)
            self.assertEqual(row["batch_quantity_breakdown"], [200])
            self.assertEqual(Decimal(row["quantity_difference"]), 0)
            self.assertFalse(row["quantity_requires_confirmation"])
        self.assertEqual(Bom.objects.get(pk=bom.pk).batch_quantity, 400)
        confirmed = self.client.post(f"/api/v1/boms/{bom.pk}/verify/", {}, format="json", HTTP_IF_MATCH=detail["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        bom.refresh_from_db()
        self.assertEqual((bom.status, bom.batch_quantity, bom.quantity_difference), ("VERIFIED", 200, 0))

    def test_two_deliveries_for_one_color_and_an_unassigned_batch(self):
        self.task.delivery_batches.filter(line_number=1).update(quantity=80)
        last_batch = self.task.delivery_batches.create(line_number=3, quantity=120, note="银灰色",
                                                       delivery_date=self.task.delivery_date)
        silver_bom = self.create_bom(self.silver)
        silver = self.client.get(f"/api/v1/boms/{silver_bom.pk}/").data["data"]
        self.assertEqual(silver["batch_quantity_breakdown"], [80, 120])
        self.assertEqual(Decimal(silver["batch_quantity"]), 200)
        last_batch.note = "颜色待定"
        last_batch.save(update_fields=["note"])
        khaki_bom = self.create_bom(self.product_line)
        khaki = self.client.get(f"/api/v1/boms/{khaki_bom.pk}/").data["data"]
        self.assertIsNone(khaki["batch_quantity"])
        self.assertTrue(khaki["batch_quantity_unallocated"])

    def test_sales_batch_uses_actual_task_allocations_for_each_color(self):
        order = SalesOrder.objects.create(order_number="SALE-BOM-COLORS", source_type="DIRECT",
                                         customer_account=self.customer, salesperson=self.employee,
                                         order_date=self.task.order_date, currency_code="CNY")
        batch = SalesOrderDeliveryBatch.objects.create(sales_order=order, line_number=1, batch_number="01",
                                                      planned_delivery_date=self.task.delivery_date)
        self.task.sales_order = order
        self.task.sales_order_delivery_batch = batch
        self.task.save(update_fields=["sales_order", "sales_order_delivery_batch"])
        self.task.delivery_batches.filter(line_number=2).delete()
        self.task.delivery_batches.filter(line_number=1).update(note="来自销售交付批", quantity=400)
        for product, allocated in ((self.product_line, 110), (self.silver, 290)):
            sales_line = SalesOrderLine.objects.create(sales_order=order, line_number=product.line_number,
                product_name_snapshot=product.product_name_snapshot, unit_code_snapshot=product.unit_code,
                quantity=500, unit_price=1, line_total=500)
            product.sales_order_delivery_batch_line = SalesOrderDeliveryBatchLine.objects.create(
                delivery_batch=batch, sales_order_line=sales_line, quantity=500)
            product.quantity = allocated
            product.save(update_fields=["sales_order_delivery_batch_line", "quantity"])
        options = self.client.get("/api/v1/boms/options/", {"task_q": self.task.task_number})
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual({row["color_name"]: row["batch_quantity"] for row in options.data["data"]["production_task_products"]},
                         {"卡其色": 110, "银灰色": 290})
