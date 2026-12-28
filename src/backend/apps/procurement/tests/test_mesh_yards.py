"""网布按码买、按码收，BOM 和库存按米。"""
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomSectionType
from apps.finance.purchase_payable_models import PurchasePayableLine
from apps.inventory.models import MaterialInboundLine, PublicStockBalance
from apps.inventory.tests import test_inventory_api as inventory_fixture
from apps.material_catalog import mesh_yards
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.material_issues.requirements import inventory_source_quantity
from apps.reference_data.models import ProductionUnit

from ..mesh_yard_conversion import ConversionStopped, build_plan, convert_purchases
from ..models import PurchaseGroupLine, PurchaseOrder, PurchaseOrderLine, PurchaseReturnLine, SupplierPurchaseSheet
from ..tracking_selectors import coverage_rows
from . import test_task_ordering as ordering
from .test_multi_product_purchase import MultiProductPurchaseFixture


def selected(name, **changes):
    return {"name": name, "template_key": "AUXILIARY_GENERAL", "processing_state": "RAW", "unit_name": "米", **changes}


class MeshRuleTests(SimpleTestCase):
    def test_only_rolls_of_mesh_are_bought_in_yards(self):
        for name in ("网布", "粗孔网布", "六角网", "三明治网", "加厚-摇篮网"):
            self.assertTrue(mesh_yards.is_mesh(selected(name)), name)
        for other in (selected("网带"), selected("松紧带"), selected("网布", unit_name="片"), {}, None,
                      selected("侧袋网布", template_key="FABRIC_SEMI"), selected("网布", processing_state="PROCESSED")):
            self.assertFalse(mesh_yards.is_mesh(other), other)

    def test_one_yard_is_shorter_than_a_meter_and_converts_back(self):
        self.assertEqual(mesh_yards.yards(300), Decimal("328.0840"))
        self.assertEqual(mesh_yards.meters(100), Decimal("91.4400"))
        for value in ("27.03", "300", "17.784", "0.0001", "941.76"):
            self.assertEqual(mesh_yards.meters(mesh_yards.yards(Decimal(value))), Decimal(value))
        self.assertEqual(mesh_yards.purchase_need(selected("松紧带"), Decimal(5), "米"), (Decimal(5), "米"))
        self.assertEqual(mesh_yards.stock_quantity(Decimal(5), "米"), 5)


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class MeshPurchaseTests(MultiProductPurchaseFixture, APITestCase):
    ok = ordering.TaskOrderingTests.ok
    open = ordering.TaskOrderingTests.open
    post = ordering.TaskOrderingTests.post
    terms = ordering.TaskOrderingTests.terms
    place = ordering.TaskOrderingTests.place
    confirm_quality = inventory_fixture.MaterialInventoryApiTests.confirm_quality

    def setUp(self):
        super().setUp()
        type(self.red_bom).objects.update(confirmed_at=timezone.now())
        self.url = f"/api/v1/purchase-task-orders/{self.task.pk}/"
        self.supplier.supplier_categories = ["HARDWARE", "FABRIC", "AUXILIARY"]
        self.supplier.save(update_fields=["supplier_categories"])
        catalog = MaterialCatalog.objects.create(category_key="FABRIC", template_key="AUXILIARY_GENERAL", name="网布")
        unit, _ = ProductionUnit.objects.get_or_create(unit_name="米", catalog_owner=None, defaults={"unit_code": "MESH-M"})
        catalog.allowed_units.create(scope="BASE", unit=unit)
        catalog.attribute_values.create(scope="BASE", field_key="specification", value="粗孔")
        snapshot = build_material_snapshot(catalog=catalog, scope="BASE", processing_state="RAW",
            attributes={"specification": "粗孔"}, unit_id=unit.pk, required_fields=["specification"])
        self.catalog, self.mesh = catalog, []
        for bom, quantity in ((self.red_bom, "240"), (self.blue_bom, "60")):
            section = bom.sections.create(line_number=2, section_type=BomSectionType.FABRIC, title="面料类")
            self.mesh.append(section.lines.create(line_number=1, material_catalog=catalog, material_selection_snapshot=snapshot,
                part_name="网布", specification="粗孔", unit="米", total_purchase_quantity=quantity))

    def mesh_line(self, page=None):
        return next(line for line in (page or self.open())["lines"] if line["source_snapshot"]["part_name_snapshot"] == "网布")

    def order_mesh(self, quantity="328.084"):
        self.ok(self.place([self.terms(self.mesh_line(), actual_purchase_quantity=quantity, unit_price="1.11")]))
        return PurchaseOrderLine.objects.get(material_catalog=self.catalog)

    def receive_mesh(self, line, quantity):
        PurchaseOrder.objects.filter(pk=line.purchase_order_id).update(status="PURCHASING")
        eligible = self.client.get("/api/v1/material-inventory/eligible-lines/", {"purchase_order_id": str(line.purchase_order_id)})
        row, = self.ok(eligible)
        self.assertEqual(row["unit"], "码")
        response = self.client.post("/api/v1/material-inventory/receipts/", {"inbound_date": timezone.localdate().isoformat(), "items": [{
            "purchase_order_line_id": str(line.pk), "zone_id": str(self.zone.pk), "received_quantity": quantity,
            "expected_remaining_quantity": row["remaining_quantity"]}]}, format="json")
        self.ok(response, 201)
        return response

    def test_bom_meters_become_yards_for_the_buyer_only(self):
        line = self.mesh_line()
        self.assertEqual((line["source_unit_text"], Decimal(line["required_quantity"])), ("码", Decimal("328.0840")))
        self.assertEqual(line["blocked_reason"], "")
        need = inventory_source_quantity(self.mesh[0], self.red_bom)
        self.assertEqual((need[0], need[3]), (240, "米"))

    def test_price_is_per_yard_and_receipt_goes_into_stock_in_meters(self):
        line = self.order_mesh()
        self.assertEqual((line.source_unit_text, line.amount), ("码", Decimal("364.1732")))
        item = next(row for row in SupplierPurchaseSheet.objects.get().content_snapshot["lines"] if row["part_name"] == "网布")
        self.assertEqual((item["unit"], Decimal(item["quantity"]), Decimal(item["amount"])), ("码", Decimal("328.084"), line.amount))
        covered = next(row for row in coverage_rows(task_ids=[self.task.pk]) if row["material_name"] == "网布")
        self.assertEqual((covered["source_reliable"], Decimal(covered["remaining_quantity"])), (True, 0), covered["verification_notes"])

        receipt = self.receive_mesh(line, "100")
        balance = PublicStockBalance.objects.get()
        self.assertEqual((balance.quantity, balance.identity_snapshot["unit_name"]), (Decimal("91.44"), "米"))
        payable = PurchasePayableLine.objects.get()
        self.assertEqual((payable.accepted_quantity, payable.source_unit_text_snapshot), (100, "码"))
        self.ok(self.confirm_quality(receipt, return_quantity="10"))
        balance.refresh_from_db()
        self.assertEqual(balance.quantity, Decimal("82.296"))
        self.assertEqual(PurchaseReturnLine.objects.get().quantity, 10)

    # ---- 以前按米记的折成码 ----
    def old_way(self):
        """照改之前的样子留下按米的单据。"""
        return patch.object(mesh_yards, "is_mesh", return_value=False)

    def stop_unless(self, text):
        with self.assertRaisesRegex(ConversionStopped, text):
            convert_purchases(fingerprint=build_plan()["fingerprint"], operator_code=self.employee.employee_code)

    def convert(self):
        return convert_purchases(fingerprint=build_plan()["fingerprint"], operator_code=self.employee.employee_code)

    def test_ordered_mesh_is_converted_with_price_kept_and_stock_untouched(self):
        with self.old_way():
            line = self.order_mesh("300")
            self.assertEqual((line.source_unit_text, line.amount), ("米", 333))
            PurchaseOrder.objects.filter(pk=line.purchase_order_id).update(status="PURCHASING")
            for quantity, left in (("120", "300"), ("180", "180")):
                self.ok(self.client.post("/api/v1/material-inventory/receipts/", {"inbound_date": timezone.localdate().isoformat(), "items": [{
                    "purchase_order_line_id": str(line.pk), "zone_id": str(self.zone.pk), "received_quantity": quantity,
                    "expected_remaining_quantity": left}]}, format="json"), 201)
        stock = PublicStockBalance.objects.get().quantity
        row = next(row for row in build_plan()["rows"] if row["kind"] == "采购单")
        self.assertEqual((row["meters"], row["yards"], row["amount_before"], row["amount_after"]), ("300", "328.084", "333", "364.1732"))

        self.assertEqual(self.convert(), {"purchase_lines": 1, "waiting_lines": 1, "receipts": 2, "payables": 2})
        line.refresh_from_db()
        self.assertEqual((line.source_unit_text, line.actual_purchase_quantity, line.required_quantity, line.unit_price, line.amount),
                         ("码", Decimal("328.0840"), Decimal("328.0840"), Decimal("1.11"), Decimal("364.1732")))
        self.assertEqual(line.purchase_order.total_amount, line.amount)
        sheet = SupplierPurchaseSheet.objects.get()
        self.assertEqual((sheet.total_amount, sheet.content_snapshot["lines"][0]["unit"]), (line.amount, "码"))
        self.assertEqual(sum(row.accepted_quantity for row in MaterialInboundLine.objects.all()), line.actual_purchase_quantity)
        self.assertEqual({row.source_unit_text_snapshot for row in PurchasePayableLine.objects.all()}, {"码"})
        self.assertEqual({row.quantity_snapshot["receipt_unit"] for row in PurchasePayableLine.objects.all()}, {"码"})
        self.assertEqual(sum(row.accepted_quantity for row in PurchasePayableLine.objects.all()), line.actual_purchase_quantity)
        self.assertEqual({row.reference_amount for row in PurchasePayableLine.objects.all()}, {line.amount})
        self.assertEqual(PublicStockBalance.objects.get().quantity, stock)
        page = self.open()
        self.assertTrue(self.mesh_line(page)["is_ordered"], "折算后不能又变成要买")
        self.assertEqual(PurchaseGroupLine.objects.filter(source_unit_text="码").count(), 1)
        self.assertIsNone(self.convert(), "再跑一次没有要改的")

    def test_filled_but_not_ordered_mesh_keeps_what_was_filled(self):
        with self.old_way():
            self.ok(self.post("save", {"lines": [self.terms(self.mesh_line(), actual_purchase_quantity="300", unit_price="1.11")]}))
        self.convert()
        line = self.mesh_line()
        self.assertEqual(Decimal(line["terms"]["actual_purchase_quantity"]), Decimal("328.084"))
        self.assertEqual((Decimal(line["terms"]["unit_price"]), line["terms"]["supplier_id"]), (Decimal("1.11"), str(self.supplier.pk)))

    def test_nothing_changes_when_finance_has_priced_it_or_the_list_is_stale(self):
        with self.old_way():
            line = self.order_mesh("300")
            PurchaseOrder.objects.filter(pk=line.purchase_order_id).update(status="PURCHASING")
            self.ok(self.client.post("/api/v1/material-inventory/receipts/", {"inbound_date": timezone.localdate().isoformat(), "items": [{
                "purchase_order_line_id": str(line.pk), "zone_id": str(self.zone.pk), "received_quantity": "300",
                "expected_remaining_quantity": "300"}]}, format="json"), 201)
        with self.assertRaisesRegex(ConversionStopped, "指纹"):
            convert_purchases(fingerprint="旧清单", operator_code=self.employee.employee_code)
        PurchasePayableLine.objects.update(unit_price="1.11")
        self.stop_unless("财务已经核过价")
        line.refresh_from_db()
        self.assertEqual(line.source_unit_text, "米")
