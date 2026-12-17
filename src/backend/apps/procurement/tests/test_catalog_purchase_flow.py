from decimal import Decimal
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.material_flow_calculations import pipe_plan
from apps.boms.models import BomSectionType
from apps.inventory.models import PublicStockBalance, MaterialInboundLine, Warehouse, WarehouseZone
from apps.material_catalog.models import MaterialCatalog
from apps.reference_data.models import ProductionUnit
from ..models import PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, PurchaseQuantityParseStatus, PurchaseReturnLine
from . import test_purchase_order_api as order_tests
from . import test_purchase_groups as group_tests


class CatalogPurchaseFlowTests(APITestCase):
    make_task = order_tests.PurchaseOrderApiTests.make_task
    make_product_line = order_tests.PurchaseOrderApiTests.make_product_line
    make_bom = order_tests.PurchaseOrderApiTests.make_bom
    get_source = order_tests.PurchaseOrderApiTests.get_source
    create_payload = staticmethod(order_tests.PurchaseOrderApiTests.create_payload)
    receive = group_tests.PurchaseGroupApiTests.receive
    detail = group_tests.PurchaseGroupApiTests.detail
    batch_payload = group_tests.PurchaseGroupApiTests.batch_payload

    def setUp(self):
        order_tests.PurchaseOrderApiTests.setUp(self)
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label__in=["inventory", "production_tasks"]))
        self.task = self.make_task("CATALOG")
        self.product_line = self.make_product_line(self.task)
        self.bom, self.bom_line = self.make_bom(self.product_line, section_type=BomSectionType.PROFILE)
        self.root, _ = ProductionUnit.objects.get_or_create(unit_name="根", defaults={"unit_code": "PURCHASEROOT"})
        self.catalog = MaterialCatalog.objects.create(category_key="TUBE", template_key="TUBE", name="采购新管材")
        self.saved = {"schema_version": 1, "catalog_id": str(self.catalog.pk), "catalog_version": self.catalog.updated_at.isoformat(),
            "category_key": "TUBE", "template_key": "TUBE", "name": self.catalog.name, "scope": "BASE", "processing_state": "RAW",
            "processing_stage": "RAW", "completed_craft": None, "semi_kind": None,
            "attributes": {"material": "铁", "shape": "圆管", "section_size": "20", "thickness": "1"},
            "unit_id": str(self.root.pk), "unit_name": "根", "display_name": "采购新管材 / 根"}
        plan = pipe_plan(cutting_length_mm=500, pieces_per_product=2, pieces_per_bar=6, order_quantity=10)
        for field in ("cutting_length_mm", "pieces_per_product", "pieces_per_bar", "raw_bar_length_m", "suggested_bar_count", "suggested_purchase_meters"):
            setattr(self.bom_line, field, plan[field])
        self.bom_line.raw_values = {"pipe_plan_version": 3}
        self.bom_line.material_catalog = self.catalog
        self.bom_line.material_selection_snapshot = self.saved
        self.bom_line.material_quantity = None
        self.bom_line.unit = "根"
        self.bom_line.save()
        warehouse = Warehouse.objects.create(warehouse_number="CATALOG-PUR-WH", warehouse_name="新原料仓", warehouse_type="MATERIAL")
        self.zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name="原料区")

    def create_legacy_meter_order(self, bars=4):
        """d06fc673 起新建管材采购只能按 KG；这里直接写入一张旧米制采购单，只验证旧单读取、显示和收货。"""
        from ..pipe_purchase import pipe_source_snapshot, purchase_pipe_values
        self.bom_line.refresh_from_db()
        values = purchase_pipe_values(pipe_source_snapshot(self.bom_line), {"actual_bar_count": bars})
        meters = values["actual_purchase_meters"]
        order = PurchaseOrder.objects.create(
            order_number="CGDD-LEGACY-METER", production_task=self.task,
            production_task_number_snapshot=self.task.task_number, sales_order_number_snapshot=self.task.order_number,
            customer_name_snapshot="旧米制采购客户", source_revision="legacy", currency=self.cny,
            currency_code_snapshot=self.cny.code, status=PurchaseOrderStatus.PURCHASING, created_by_employee=self.employee,
        )
        product = self.product_line
        line = PurchaseOrderLine.objects.create(
            purchase_order=order, line_number=1, bom=self.bom, bom_line=self.bom_line,
            source_bom_line_id_snapshot=self.bom_line.pk, product_line_id_snapshot=product.pk,
            bom_number_snapshot=self.bom.bom_number, product_number_snapshot=product.product_number_snapshot,
            product_code_snapshot=product.product_code_snapshot, product_name_snapshot=product.product_name_snapshot,
            product_specification_snapshot=product.specification_snapshot, section_type_snapshot=BomSectionType.PROFILE,
            section_title_snapshot=self.bom_line.section.title, category_snapshot="管材", part_name_snapshot=self.catalog.name,
            material_catalog=self.catalog, material_selection_snapshot=self.saved,
            required_quantity=values["suggested_purchase_meters"], source_quantity_field="suggested_purchase_meters",
            source_quantity_text=str(values["suggested_purchase_meters"]), source_unit_text="米",
            quantity_parse_status=PurchaseQuantityParseStatus.READY, supplier=self.supplier,
            supplier_number_snapshot=self.supplier.supplier_number, supplier_name_snapshot=self.supplier.supplier_name,
            supplier_type_snapshot=self.supplier.supplier_type, supplier_categories_snapshot=list(self.supplier.supplier_categories),
            actual_purchase_quantity=meters, unit_price=Decimal("2"), amount=meters * 2, **values,
        )
        return {"id": str(order.pk), "lines": [{"id": str(line.pk)}]}

    def use_weight_purchase(self, unit_weight="2.5000"):
        # d06fc673 起新建管材采购须有已确认的长料单重，按 KG 采购。
        total = Decimal(unit_weight) * self.bom_line.suggested_bar_count
        self.bom_line.raw_values.update(long_material_unit_weight_kg=unit_weight,
                                        long_material_total_weight_kg=format(total.quantize(Decimal("0.0001")), "f"))
        self.bom_line.save(update_fields=["raw_values"])
        return total

    def create_weight_order(self, weight):
        source = self.get_source(self.task)
        self.assertEqual(source.status_code, 200, source.data)
        data = source.data["data"]
        self.assertEqual(data["lines"][0]["source_unit_text"], "KG")
        self.assertEqual(Decimal(data["lines"][0]["required_quantity"]), Decimal(weight))
        payload = self.create_payload(self.task, data, supplier_id=str(self.supplier.pk), delivery_date=str(timezone.localdate()),
            actual_purchase_quantity=weight, unit_price="2")
        payload["currency_id"] = str(self.cny.pk)
        response = self.client.post("/api/v1/purchase-orders/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        confirmed = self.client.post(f"/api/v1/purchase-orders/{response.data['data']['id']}/confirm/", {}, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        return confirmed.data["data"]

    def test_legacy_meter_order_receiving_quality_return_and_display_keep_root_meter_flow(self):
        # 旧米制采购单（d06fc673 之前建立）仍按根米读取、收货、质检退货和追溯显示。
        batch = self.create_legacy_meter_order()
        purchase = PurchaseOrder.objects.get(pk=batch["id"]).lines.get()
        self.assertEqual(purchase.source_unit_text, "米")
        self.assertEqual(purchase.actual_purchase_quantity, Decimal("12.20"))
        self.assertEqual(purchase.actual_purchase_meters, Decimal("12.20"))
        self.assertEqual(purchase.amount, Decimal("24.40"))
        self.catalog.name = "目录改名不回填采购"
        self.catalog.save()
        self.receive(batch, "12.20", returned="3.05", bar_count=4, return_bar_count=1)
        line = MaterialInboundLine.objects.get()
        self.assertEqual(line.material_selection_snapshot, self.saved)
        self.assertIsNone(line.raw_material_information_id)
        self.assertEqual(line.measurement_kind, "PIPE")
        self.assertEqual(line.accepted_quantity, Decimal("9.15"))
        balance = PublicStockBalance.objects.get()
        self.assertEqual((balance.quantity, balance.meter_quantity, balance.raw_bar_length_m), (3, Decimal("9.15"), Decimal("3.05")))
        self.assertEqual(PurchaseReturnLine.objects.get().quantity, Decimal("3.05"))
        from ..selectors import purchase_return_amount
        self.assertEqual(purchase_return_amount(PurchaseReturnLine.objects.get().return_order), "6.1000")
        self.assertEqual((line.received_bar_count, line.return_bar_count, line.accepted_bar_count), (4, 1, 3))
        detail = self.client.get(f"/api/v1/purchase-orders/{batch['id']}/details/").data["data"]["lines"][0]
        self.assertEqual((detail["received_bar_count"], detail["return_bar_count"], detail["accepted_bar_count"]), (4, 1, 3))
        trace = self.client.get(f"/api/v1/material-inventory/{self.catalog.pk}/order-purchases/", {"identity_key": balance.identity_key})
        self.assertEqual(trace.status_code, 200, trace.data)
        self.assertEqual(len(trace.data["data"]), 1)
        self.assertEqual(trace.data["data"][0]["unit"], "米")
        self.assertEqual(Decimal(trace.data["data"][0]["actual_inbound_quantity"]), Decimal("9.15"))

    def test_group_batch_progress_keeps_original_weight_quantity(self):
        # d06fc673 起新建管材采购按 KG（长料单重 × 根数），总单进度按 KG 计算。
        total = self.use_weight_purchase()
        source = self.get_source(self.task).data["data"]
        created = self.client.post("/api/v1/purchase-groups/", {"production_task_id": str(self.task.pk), "bom_id": str(self.bom.pk),
            "source_revision": source["source_revision"]}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.group_id = created.data["data"]["id"]
        self.line_id = created.data["data"]["progress"]["lines"][0]["id"]
        response = self.client.post(f"/api/v1/purchase-groups/{self.group_id}/batches/", self.batch_payload(format(total, "f")),
            format="json", HTTP_IF_MATCH=self.detail()["ETag"])
        self.assertEqual(response.status_code, 201, response.data)
        batch = response.data["data"]
        purchase = PurchaseOrder.objects.get(pk=batch["id"]).lines.get()
        self.assertEqual(purchase.material_selection_snapshot, self.saved)
        self.assertEqual((purchase.source_unit_text, purchase.actual_purchase_quantity, purchase.actual_bar_count), ("KG", total, 4))
        self.assertEqual(purchase.amount, total * 2)
        confirmed = self.client.post(f"/api/v1/purchase-orders/{batch['id']}/confirm/", {}, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.receive_roots(confirmed.data["data"], 4)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 4)
        progress = self.detail().data["data"]["progress"]["lines"][0]
        self.assertEqual(Decimal(progress["accepted_quantity"]), total)
        self.assertEqual(progress["progress_percent"], "100.0000")

    def test_historical_pipe_attribute_length_is_preserved(self):
        self.saved["attributes"]["length"] = "旧选料原长 3050 mm"
        self.bom_line.material_selection_snapshot = self.saved
        self.bom_line.save(update_fields=["material_selection_snapshot"])
        total = self.use_weight_purchase()
        batch = self.create_weight_order(format(total, "f"))
        self.receive_roots(batch, 4)
        self.assertEqual(PurchaseOrder.objects.get(pk=batch["id"]).lines.get().material_selection_snapshot, self.saved)
        self.assertEqual(MaterialInboundLine.objects.get().material_selection_snapshot, self.saved)
        self.assertEqual(PublicStockBalance.objects.get().raw_bar_length_m, Decimal("3.05"))
        self.bom_line.refresh_from_db()
        self.assertEqual(self.bom_line.material_selection_snapshot, self.saved)

    def receive_roots(self, batch, roots, returned_roots=0):
        """KG 采购按实收根数入库并质检（同 test_catalog_pipe_weight_flow）。"""
        current = self.client.get(f"/api/v1/purchase-orders/{batch['id']}/").data["data"]
        if current["status"] == "SUBMITTED":
            options = self.client.get(f"/api/v1/purchase-orders/{batch['id']}/sheet-options/")
            generated = self.client.post(f"/api/v1/purchase-orders/{batch['id']}/generate-sheets/", {"assignments": [{
                "supplier_id": str(self.supplier.pk), "template_version_id": options.data["data"]["templates"][0]["version_id"],
            }]}, format="json")
            self.assertEqual(generated.status_code, 201, generated.data)
            for sheet in generated.data["data"]:
                detail = self.client.get(f"/api/v1/supplier-purchase-sheets/{sheet['id']}/")
                published = self.client.post(f"/api/v1/supplier-purchase-sheets/{sheet['id']}/publish/", {},
                    format="json", HTTP_IF_MATCH=detail["ETag"])
                self.assertEqual(published.status_code, 200, published.data)
        row = self.client.get("/api/v1/material-inventory/eligible-lines/", {"purchase_order_id": batch["id"]}).data["data"][0]
        receipt = self.client.post("/api/v1/material-inventory/receipts/", {"items": [{
            "purchase_order_line_id": batch["lines"][0]["id"], "zone_id": str(self.zone.pk),
            "expected_remaining_quantity": row["remaining_quantity"], "received_bar_count": roots}]}, format="json")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        data = receipt.data["data"]
        result = self.client.post(f"/api/v1/material-inventory/quality-batches/{data['id']}/confirm/", {"items": [{
            "line_id": line["id"], "expected_received_quantity": line["received_bar_count"], "return_bar_count": returned_roots,
            "quality_remark": "批次检验"} for line in data["lines"]]}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        return receipt

    def test_legacy_meter_order_rejects_missing_excess_and_wrong_length_receipts(self):
        batch = self.create_legacy_meter_order()
        self.receive(batch, "3.05", bar_count=1, confirm=False)
        row = self.client.get("/api/v1/material-inventory/eligible-lines/", {"purchase_order_id": batch["id"]}).data["data"][0]
        self.assertEqual(row["remaining_bar_count"], 3)
        original_count = MaterialInboundLine.objects.count()
        for extra in [{}, {"received_bar_count": 4}, {"received_bar_count": "1.5"}, {"received_bar_count": 1, "raw_bar_length_m": "6"}]:
            response = self.client.post("/api/v1/material-inventory/receivings/", {"items": [{
                "purchase_order_line_id": row["id"], "zone_id": str(self.zone.pk),
                "expected_remaining_quantity": row["remaining_quantity"], **extra}]}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertEqual(MaterialInboundLine.objects.count(), original_count)

    def test_legacy_meter_order_invalid_return_roots_roll_back_and_return_states_complete(self):
        batch = self.create_legacy_meter_order()
        receipt = self.receive(batch, "12.20", bar_count=4, confirm=False).data["data"]
        row = receipt["lines"][0]
        url = f"/api/v1/material-inventory/quality-batches/{receipt['id']}/confirm/"
        for extra in [{}, {"return_bar_count": 5}, {"return_bar_count": "1.5"}]:
            response = self.client.post(url, {"items": [{"line_id": row["id"], "expected_received_quantity": "12.20", **extra}]}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            # f17e0299 起收货先入账；质检失败不改动已入账的 4 根。
            self.assertEqual(PublicStockBalance.objects.get().quantity, 4)
            self.assertFalse(PurchaseReturnLine.objects.exists())
        response = self.client.post(url, {"items": [{"line_id": row["id"], "expected_received_quantity": "12.20",
            "return_bar_count": 1, "quality_remark": "1 根不合格"}]}, format="json")  # f17e0299 起退货须填原因。
        self.assertEqual(response.status_code, 200, response.data)
        record = PurchaseReturnLine.objects.get().return_order
        for action in ["confirm", "complete"]:
            detail = self.client.get(f"/api/v1/purchase-returns/{record.pk}/")
            self.assertEqual(detail.data["data"]["return_amount"], "6.1000")
            advanced = self.client.post(f"/api/v1/purchase-returns/{record.pk}/{action}/", {}, format="json", HTTP_IF_MATCH=detail["ETag"])
            self.assertEqual(advanced.status_code, 200, advanced.data)
        remaining = self.client.get("/api/v1/material-inventory/eligible-lines/", {"purchase_order_id": batch["id"]}).data["data"][0]
        self.assertEqual((remaining["remaining_bar_count"], Decimal(remaining["remaining_quantity"])), (1, Decimal("3.05")))
