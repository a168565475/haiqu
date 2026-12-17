"""仓管按生产任务单直接收货，和后续普通采购共用到货事实。"""
from decimal import Decimal
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import MaterialSectionGrant
from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.boms.models import BomSectionType
from apps.finance.purchase_payable_models import PurchasePayable, PurchasePayableLine
from apps.finance.tests.test_purchase_payable_quantity_review import PayablePricing
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.procurement.models import PurchaseOrder, PurchaseReturn, Supplier
from apps.procurement.tests import test_catalog_pipe_weight_flow as pipe_fixture
from apps.procurement.tests import test_purchase_groups as group_fixture
from apps.procurement.tests import test_purchase_order_api as order_fixture
from apps.procurement.tests.test_multi_product_purchase import MultiProductPurchaseFixture
from apps.procurement.tracking_selectors import arrival_rows

from ..models import MaterialInbound, PublicStockBalance, PublicStockMovement
from . import test_inventory_api as inventory_fixture


ROOT = "/api/v1/material-inventory/"


class DirectReceivingApi:
    def lines(self, section="HARDWARE"):
        result = self.client.get(ROOT + "direct-lines/", {
            "production_task_id": str(self.task.pk), "material_section": section,
        })
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["data"]["task_number"], self.task.task_number)
        self.assertTrue(result["ETag"])
        return result

    def request_body(self, page, *, section="HARDWARE", **amounts):
        line, = page.data["data"]["lines"]
        return {
            "production_task_id": str(self.task.pk), "material_section": section,
            "client_request_id": str(uuid4()), "inbound_date": timezone.localdate().isoformat(), "remark": "",
            "items": [{"line_key": line["id"], "supplier_id": str(self.supplier.pk),
                       "zone_id": str(self.zone.pk), "remark": "", **amounts}],
        }

    def post_receipt(self, page, body, expected=201):
        response = self.client.post(ROOT + "direct-receivings/", body, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(response.status_code, expected, response.data)
        return response


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class DirectReceivingTests(DirectReceivingApi, MultiProductPurchaseFixture, ScopedActorMixin, APITestCase):
    confirm_quality = inventory_fixture.MaterialInventoryApiTests.confirm_quality

    def setUp(self):
        super().setUp()
        self.supplier.supplier_categories = self.disabled_supplier.supplier_categories = ["HARDWARE"]
        self.supplier.save(update_fields=["supplier_categories"])
        self.disabled_supplier.save(update_fields=["supplier_categories"])

    def test_merged_bom_over_receipt_replay_and_inspection_return(self):
        self.add_fabrics([("黑", "B1"), ("黑", "B2")])
        fabrics = self.lines("FABRIC").data["data"]["lines"]
        self.assertCountEqual([Decimal(row["demand_quantity"]) for row in fabrics], [400, 100])
        page = self.lines()
        line, = page.data["data"]["lines"]
        self.assertEqual(Decimal(line["demand_quantity"]), 2000)
        self.assertEqual(line["purchased_quantity"], "")
        self.assertEqual(Decimal(line["received_quantity"]), 0)
        body = self.request_body(page, received_quantity="2100")
        result = self.post_receipt(page, body)
        inbound = MaterialInbound.objects.get(pk=result.data["data"]["id"])
        self.assertEqual(inbound.status, "PENDING_QUALITY")
        self.assertEqual(inbound.purchase_order.status, "RECEIPT_ONLY")
        self.assertIsNone(inbound.purchase_order.purchase_group_id)
        self.assertIsNone(inbound.lines.get().purchase_order_line.actual_purchase_quantity)
        self.assertEqual(inbound.received_by_employee, self.employee)
        self.assertEqual(inbound.lines.get().material_catalog_id, self.hardware.pk)
        replayed = self.post_receipt(page, body, 200)
        self.assertEqual(replayed.data["data"]["id"], result.data["data"]["id"])
        self.post_receipt(page, {**body, "items": [{**body["items"][0], "received_quantity": "2101"}]}, 409)
        self.assertEqual(MaterialInbound.objects.count(), 1)
        self.assertEqual(PublicStockMovement.objects.get().quantity, 2100)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 2100)
        self.assertEqual(PurchasePayableLine.objects.get().accepted_quantity, 2100)
        self.assertEqual(PurchasePayable.objects.get().supplier, self.supplier)
        listing = self.client.get("/api/v1/purchase-orders/")
        self.assertEqual(listing.status_code, 200, listing.data)
        self.assertNotIn(str(inbound.purchase_order_id), {str(row["id"]) for row in listing.data["data"]})
        pending = self.client.get(ROOT + "purchase-receipt-records/", {"quality": "PENDING", "q": inbound.inbound_number})
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertEqual(pending.data["total"], 1)
        reviewed = self.confirm_quality(result, return_quantity="50")
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        self.assertEqual(self.confirm_quality(result, return_quantity="50").status_code, 409)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 2050)
        self.assertEqual(PublicStockMovement.objects.get(direction="OUT").quantity, 50)
        self.assertEqual(PurchasePayableLine.objects.get().accepted_quantity, 2050)
        returned = PurchaseReturn.objects.get(inbound=inbound)
        self.assertEqual((returned.supplier, returned.lines.get().quantity), (self.supplier, 50))

    def test_later_purchase_counts_confirmed_batches_only_and_offsets_original_receiving(self):
        page = self.lines()
        direct = self.post_receipt(page, self.request_body(page, received_quantity="300"))
        self.create_group()
        draft = self.batch("800", confirm=False)
        current, = self.lines().data["data"]["lines"]
        self.assertEqual(current["purchased_quantity"], "")
        self.assertEqual(Decimal(current["received_quantity"]), 300)
        confirmed = self.client.post(f"/api/v1/purchase-orders/{draft['id']}/confirm/", {}, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data["data"]["status"], "SUBMITTED")
        current, = self.lines().data["data"]["lines"]
        self.assertEqual(current["id"], page.data["data"]["lines"][0]["id"])
        self.assertEqual(str(current["supplier_id"]), str(self.supplier.pk))
        self.assertEqual((Decimal(current["purchased_quantity"]), Decimal(current["received_quantity"])), (800, 300))
        self.assertEqual(PublicStockMovement.objects.get().quantity, 300)
        self.assertEqual(PurchasePayableLine.objects.get().accepted_quantity, 300)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 300)
        pending, = arrival_rows(task_ids=[self.task.pk])
        self.assertEqual(tuple(Decimal(pending[key]) for key in (
            "received_quantity", "pending_quality_quantity", "accepted_quantity", "unreceived_quantity",
        )), (300, 300, 0, 500))
        progress, = self.detail().data["data"]["progress"]["lines"]
        self.assertEqual((Decimal(progress["accepted_quantity"]), Decimal(progress["in_progress_quantity"])), (0, 800))
        # 将原确认批次置于正常接收阶段，沿用仓库原接口核对待收及本次入库。
        PurchaseOrder.objects.filter(pk=draft["id"]).update(status="PURCHASING")
        eligible = self.client.get(ROOT + "eligible-lines/", {"purchase_order_id": draft["id"]})
        self.assertEqual(eligible.status_code, 200, eligible.data)
        original, = eligible.data["data"]
        self.assertEqual(Decimal(original["remaining_quantity"]), 500)
        listing = self.client.get(ROOT + "procurement-inbound-orders/")
        self.assertEqual(listing.status_code, 200, listing.data)
        listed, = listing.data["data"]
        self.assertEqual(listed["receiving_status"], "PARTIAL_RECEIVED")
        self.assertEqual(listed["pending_quality_count"], 1)
        self.assertEqual(Decimal(listed["received_quantity"]), 300)
        self.assertEqual(Decimal(listed["receipt_progress_percent"]), Decimal("37.5"))
        self.receive(confirmed.data["data"], "500")
        self.batch("200")
        updated, = self.lines().data["data"]["lines"]
        self.assertEqual((Decimal(updated["demand_quantity"]), Decimal(updated["purchased_quantity"]),
                          Decimal(updated["received_quantity"])), (2000, 1000, 800))
        self.assertEqual(PublicStockBalance.objects.get().quantity, 800)
        self.assertEqual(PurchasePayable.objects.count(), 2)
        reviewed = self.confirm_quality(direct, return_quantity="50")
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        # 500 普通入库加 250 合格直收，直收只分给第一批，质检退回的 50 不再重复扣减。
        tracked = arrival_rows(task_ids=[self.task.pk], include_history=True)
        self.assertCountEqual([tuple(Decimal(row[key]) for key in (
            "ordered_quantity", "received_quantity", "accepted_quantity", "pending_quality_quantity", "unreceived_quantity",
        )) for row in tracked], [(800, 750, 750, 0, 50), (200, 0, 0, 0, 200)])
        progress, = self.detail().data["data"]["progress"]["lines"]
        self.assertEqual(tuple(Decimal(progress[key]) for key in (
            "purchased_quantity", "accepted_quantity", "in_progress_quantity", "progress_percent",
        )), (1000, 750, 250, Decimal("37.5")))

    @override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
    def test_pricing_follows_received_quantity_without_a_purchase(self):
        page = self.lines()
        receipt = self.post_receipt(page, self.request_body(page, received_quantity="60"))
        self.assertEqual(self.confirm_quality(receipt).status_code, 200)
        PayablePricing.allow_pricing(self)
        url, detail = PayablePricing.detail(self, receipt)
        priced = PayablePricing.price(self, url, detail)
        final = PayablePricing.confirm(self, url, priced)
        self.assertEqual(final["status"], "WAITING_PAYMENT")
        self.assertEqual(final["amount"], "120.00")
        review = final["lines"][0]["quantity_review"]
        self.assertIsNone(review["order_quantity"])
        self.assertEqual(review["settlement_basis"], "ACCEPTED")

    def test_other_supplier_receipt_does_not_use_up_first_supplier_order(self):
        self.create_group()
        order = self.batch("50")
        PurchaseOrder.objects.filter(pk=order["id"]).update(status="PURCHASING")
        other = Supplier.objects.create(supplier_number="GYS90101", supplier_type="MATERIAL",
            supplier_categories=["HARDWARE"], supplier_name="第二家五金供应商", payment_cycle="MONTHLY")
        page = self.lines()
        body = self.request_body(page, received_quantity="90")
        body["items"][0]["supplier_id"] = str(other.pk)
        self.post_receipt(page, body)
        self.assertEqual(PurchasePayable.objects.get().supplier, other)
        eligible = self.client.get(ROOT + "eligible-lines/", {"purchase_order_id": order["id"]})
        self.assertEqual(eligible.status_code, 200, eligible.data)
        original, = eligible.data["data"]
        self.assertEqual(Decimal(original["remaining_quantity"]), 50)
        row, = arrival_rows(task_ids=[self.task.pk])
        self.assertEqual((Decimal(row["received_quantity"]), Decimal(row["unreceived_quantity"])), (0, 50))

    def test_disabled_supplier_and_stale_page_fail_without_stock_or_payables(self):
        page = self.lines()
        suppliers = {str(s["id"]) for s in page.data["data"]["suppliers"]}
        self.assertIn(str(self.supplier.pk), suppliers)
        self.assertNotIn(str(self.disabled_supplier.pk), suppliers)
        body = self.request_body(page, received_quantity="100")
        bad = {**body, "items": [{**body["items"][0], "supplier_id": str(self.disabled_supplier.pk)}]}
        self.post_receipt(page, bad, 400)
        self.red_screw.budget_quantity = "1700"
        self.red_screw.save(update_fields=["budget_quantity"])
        self.post_receipt(page, body, 412)
        self.assertFalse(MaterialInbound.objects.exists())
        self.assertFalse(PublicStockMovement.objects.exists())
        self.assertFalse(PurchasePayable.objects.exists())

    def test_weight_hardware_keeps_kilograms_for_payment_and_pieces_in_stock(self):
        self.task = self.make_task("DIRECT-RIVET")
        _, line = order_fixture.PurchaseOrderApiTests.make_catalog_hardware_bom(self, self.task, "铆钉")
        line.raw_values = {"unit_material_weight_kg": "0.025"}
        line.save(update_fields=["raw_values"])
        page = self.lines()
        self.post_receipt(page, self.request_body(page, received_weight_kg="0.725"))
        stock = PublicStockBalance.objects.get()
        self.assertEqual((stock.quantity, stock.weight_quantity), (29, Decimal("0.725")))
        self.assertEqual(PurchasePayableLine.objects.get().accepted_quantity, Decimal("0.725"))
        self.assertEqual(Decimal(self.lines().data["data"]["lines"][0]["received_quantity"]), Decimal("0.725"))

    def packaging_page(self):
        self.supplier.supplier_categories = ["PACKAGING"]
        self.supplier.save(update_fields=["supplier_categories"])
        carton = MaterialCatalog.objects.create(category_key="PACKAGING", template_key="CARTON", name="外箱")
        unit = self.inventory_material.unit
        carton.allowed_units.create(scope="BASE", unit=unit)
        carton.attribute_values.create(scope="BASE", field_key="size", value="40×30×20")
        material = build_material_snapshot(catalog=carton, scope="BASE", processing_state="RAW",
            attributes={"size": "40×30×20"}, unit_id=unit.pk, required_fields=["size"])
        for bom in (self.red_bom, self.blue_bom):
            section = bom.sections.create(line_number=2, section_type=BomSectionType.ACCESSORY, title="包材类")
            for number in (1, 2):
                section.lines.create(line_number=number, part_name="外箱", category="包材", unit=unit.unit_name,
                    material_catalog=carton, material_selection_snapshot=material,
                    raw_values={"units_per_box": "3", "purchase_required": number == 1})
        return self.lines("PACKAGING")

    def test_packaging_rounds_each_product_before_merging_and_excludes_external_supply(self):
        page = self.packaging_page()
        # 400 套与 100 套分别需要 134、34 箱，不能按合计 500 套取整成 167 箱。
        self.assertEqual(Decimal(page.data["data"]["lines"][0]["demand_quantity"]), 168)
        self.post_receipt(page, self.request_body(page, section="PACKAGING", received_quantity="170"))
        self.assertEqual(MaterialInbound.objects.get().material_section_key, "PACKAGING")
        self.assertEqual(PublicStockBalance.objects.get().quantity, 170)

    def packaging_return(self):
        page = self.packaging_page()
        receipt = self.post_receipt(page, self.request_body(page, section="PACKAGING", received_quantity="170"))
        reviewed = self.confirm_quality(receipt, return_quantity="2")
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        return PurchaseReturn.objects.get()

    def test_packaging_direct_return_requires_followed_packaging_role(self):
        record = self.packaging_return()
        root = "/api/v1/purchase-returns/"
        url = f"{root}{record.pk}/"
        with self.settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                           ACCESS_RESOURCE_SCOPES_ENABLED=True):
            self.scoped_actor()
            self.grant("procurement.manage_packagingpurchase", "FOLLOWED")
            self.make_task("OTHER-PACKAGING").followers.add(self.scope_employee)
            self.assertEqual(self.client.get(root).data["data"], [])
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.get(root + "filter-options/").data["data"]["suppliers"], [])
            self.task.followers.add(self.scope_employee)
            scope = {"purchase_scope": "PACKAGING"}
            row, = self.client.get(root, scope).data["data"]
            self.assertEqual((row["id"], row["purchase_scope"]), (str(record.pk), "PACKAGING"))
            self.assertEqual(self.client.get(root + "stats/", scope).data["data"]["QUALITY_GENERATED"], 1)
            self.assertEqual(self.client.get(root, {"purchase_scope": "STANDARD"}).data["data"], [])
            detail = self.client.get(url)
            confirmed = self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=detail["ETag"])
            self.assertEqual(confirmed.status_code, 200, confirmed.data)
            self.task.followers.remove(self.scope_employee)
            denied = self.client.post(url + "complete/", {}, format="json", HTTP_IF_MATCH=confirmed["ETag"])
            self.assertEqual(denied.status_code, 404, denied.data)
            self.task.followers.add(self.scope_employee)
            completed = self.client.post(url + "complete/", {}, format="json", HTTP_IF_MATCH=confirmed["ETag"])
            self.assertEqual(completed.status_code, 200, completed.data)
            self.assertEqual(completed.data["data"]["status"], "COMPLETED")

    def test_packaging_direct_return_excludes_ordinary_purchase_and_preserves_warehouse_sections(self):
        record = self.packaging_return()
        root = "/api/v1/purchase-returns/"
        url = f"{root}{record.pk}/"
        with self.settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                           ACCESS_RESOURCE_SCOPES_ENABLED=True):
            self.scoped_actor()
            self.grant("procurement.view_purchaseorder")
            self.grant("access_control.confirm_purchasereturn")
            self.assertEqual(self.client.get(root).data["data"], [])
            self.assertEqual(self.client.get(root + "stats/").data["data"]["total"], 0)
            self.assertEqual(self.client.get(url).status_code, 404)
            grant = self.grant("inventory.receive_material", "MATERIAL")
            sections = MaterialSectionGrant.objects.create(grant=grant, sections=["HARDWARE"])
            self.assertEqual(self.client.get(url).status_code, 404)
            sections.sections = ["PACKAGING"]
            sections.save(update_fields=["sections"])
            detail = self.client.get(url)
            self.assertEqual(detail.status_code, 200, detail.data)
            self.assertEqual(detail.data["data"]["purchase_scope"], "PACKAGING")
            denied = self.client.post(url + "confirm/", {}, format="json", HTTP_IF_MATCH=detail["ETag"])
            self.assertEqual(denied.status_code, 404, denied.data)
            record.refresh_from_db()
            self.assertEqual(record.status, "QUALITY_GENERATED")

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_assigned_receiver_sees_only_hardware_and_cannot_post_after_losing_it(self):
        self.add_fabrics([("红", "R"), ("蓝", "B")])
        self.scoped_actor()
        tasks = ROOT + "direct-tasks/"
        filters = {"search": self.task.task_number}
        self.assertEqual(self.client.get(tasks, filters).status_code, 403)
        grant = self.grant("inventory.receive_material", "MATERIAL")
        selection = MaterialSectionGrant.objects.create(grant=grant, sections=["HARDWARE"])
        result = self.client.get(tasks, filters)
        self.assertEqual(result.status_code, 200, result.data)
        task, = result.data["data"]
        self.assertEqual(str(task["id"]), str(self.task.pk))
        self.assertEqual(task["receiving_sections"], [{"id": "HARDWARE", "name": "五金"}])
        forbidden = self.client.get(ROOT + "direct-lines/", {
            "production_task_id": self.task.pk, "material_section": "FABRIC",
        })
        self.assertEqual(forbidden.status_code, 403, forbidden.data)
        page = self.lines()
        body = self.request_body(page, received_quantity="10")
        self.post_receipt(page, body)
        self.assertEqual(MaterialInbound.objects.get().received_by_employee, self.scope_employee)
        current = self.lines()
        selection.sections = ["FABRIC"]
        selection.save(update_fields=["sections"])
        self.post_receipt(current, self.request_body(current, received_quantity="20"), 403)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 10)


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class DirectPipeReceivingTests(DirectReceivingApi, APITestCase):
    make_task = pipe_fixture.CatalogPipeWeightFlowTests.make_task
    make_product_line = pipe_fixture.CatalogPipeWeightFlowTests.make_product_line
    make_bom = pipe_fixture.CatalogPipeWeightFlowTests.make_bom
    setUp = pipe_fixture.CatalogPipeWeightFlowTests.setUp
    get_source = pipe_fixture.CatalogPipeWeightFlowTests.get_source
    detail = pipe_fixture.CatalogPipeWeightFlowTests.detail
    batch_payload = pipe_fixture.CatalogPipeWeightFlowTests.batch_payload
    batch = group_fixture.PurchaseGroupApiTests.batch
    receive = group_fixture.PurchaseGroupApiTests.receive

    def inspect_and_return_one(self, receipt):
        batch = receipt.data["data"]
        row, = batch["lines"]
        return self.client.post(ROOT + f"quality-batches/{batch['id']}/confirm/", {"items": [{
            "line_id": row["id"], "expected_received_quantity": row["received_bar_count"],
            "return_bar_count": 1, "quality_remark": "一根弯曲退回供应商",
        }]}, format="json")

    def test_later_pipe_purchase_tracks_whole_roots_and_allocates_kg_cumulatively(self):
        page = self.lines("TUBE")
        result = self.post_receipt(page, self.request_body(page, section="TUBE", received_bar_count=2))
        source = self.get_source(self.task).data["data"]
        group = self.client.post("/api/v1/purchase-groups/", {
            "production_task_id": str(self.task.pk), "bom_id": str(self.bom.pk), "source_revision": source["source_revision"],
        }, format="json")
        self.assertEqual(group.status_code, 201, group.data)
        self.group_id = group.data["data"]["id"]
        self.line_id = group.data["data"]["progress"]["lines"][0]["id"]
        order = self.batch("9.9998")
        row, = arrival_rows(task_ids=[self.task.pk])
        self.assertEqual(tuple(Decimal(row[key]) for key in (
            "ordered_root_count", "received_root_count", "pending_quality_quantity", "unreceived_root_count",
        )), (4, 2, 2, 2))
        progress, = self.detail().data["data"]["progress"]["lines"]
        self.assertEqual((int(progress["accepted_bar_count"]), int(progress["in_progress_bar_count"])), (0, 2))
        PurchaseOrder.objects.filter(pk=order["id"]).update(status="PURCHASING")
        self.receive(order, None, bar_count=1, return_bar_count=0)
        confirmed = self.inspect_and_return_one(result)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        progress, = self.detail().data["data"]["progress"]["lines"]
        self.assertEqual((int(progress["accepted_bar_count"]), int(progress["in_progress_bar_count"])), (2, 2))
        self.assertEqual(Decimal(progress["accepted_quantity"]), Decimal("4.9999"))
        self.assertEqual(Decimal(progress["in_progress_quantity"]), Decimal("4.9999"))
        row, = arrival_rows(task_ids=[self.task.pk])
        self.assertEqual(tuple(Decimal(row[key]) for key in (
            "received_root_count", "accepted_quantity", "pending_quality_quantity", "unreceived_root_count",
        )), (2, 2, 0, 2))
        detail = self.client.get(f"/api/v1/purchase-orders/{order['id']}/details/?receiving=1")
        self.assertEqual(detail.status_code, 200, detail.data)
        line, = detail.data["data"]["lines"]
        self.assertEqual((line["received_bar_count"], line["accepted_bar_count"], line["return_bar_count"]), (2, 2, 0))
        self.assertEqual(Decimal(line["direct_received_quantity"]), 1)
        self.assertIsNone(line["received_weight_kg"])
        task = self.client.get(ROOT + "inbound-task-detail/", {"production_task_id": str(self.task.pk)})
        self.assertEqual(task.status_code, 200, task.data)
        merged, = task.data["data"]["lines"]
        self.assertEqual((merged["actual_bar_count"], merged["received_bar_count"],
                          merged["return_bar_count"], merged["accepted_bar_count"]), (4, 3, 1, 2))

    def test_kg_tube_is_received_in_whole_roots_and_credited_once(self):
        page = self.lines("TUBE")
        row, = page.data["data"]["lines"]
        self.assertEqual(row["receipt_quantity_mode"], "ROOTS")
        self.post_receipt(page, self.request_body(page, section="TUBE", received_bar_count="1.5"), 400)
        result = self.post_receipt(page, self.request_body(page, section="TUBE", received_bar_count=6))
        line = MaterialInbound.objects.get().lines.get()
        self.assertEqual((line.received_bar_count, line.received_quantity), (6, Decimal("18.3")))
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6)
        self.assertEqual(Decimal(self.lines("TUBE").data["data"]["lines"][0]["received_quantity"]), 6)
        confirmed = self.inspect_and_return_one(result)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 5)
        self.assertEqual(PurchaseReturn.objects.get().lines.get().inbound_line.return_bar_count, 1)
