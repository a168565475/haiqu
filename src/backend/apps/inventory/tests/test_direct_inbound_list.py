"""采购入库首页按任务合并直收、正式采购和可见的 BOM 明细。"""
from decimal import Decimal
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import MaterialSectionGrant
from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.finance.purchase_payable_models import PurchasePayableLine
from apps.procurement.models import PurchaseOrder, Supplier
from apps.procurement.tests.test_multi_product_purchase import MultiProductPurchaseFixture
from apps.procurement.tracking_selectors import arrival_rows

from ..models import MaterialInbound, PublicStockBalance, PublicStockMovement
from . import test_inventory_api as inventory_fixture
from .test_direct_receiving import DirectReceivingApi, ROOT


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class DirectInboundListTests(DirectReceivingApi, MultiProductPurchaseFixture, ScopedActorMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.supplier.supplier_categories = ["HARDWARE"]
        self.supplier.save(update_fields=["supplier_categories"])
        self.other = Supplier.objects.create(
            supplier_number="GYS90101", supplier_type="MATERIAL", supplier_categories=["FABRIC", "HARDWARE"],
            supplier_name="第二家材料商", payment_cycle="MONTHLY",
        )

    def receive_hardware(self, quantity, supplier=None):
        page = self.lines()
        body = self.request_body(page, received_quantity=quantity)
        body["items"][0]["supplier_id"] = str((supplier or self.supplier).pk)
        return self.post_receipt(page, body).data["data"]["inbound_number"]

    def receive_fabrics(self):
        page = self.lines("FABRIC")
        body = {
            "production_task_id": str(self.task.pk), "material_section": "FABRIC",
            "client_request_id": str(uuid4()), "inbound_date": timezone.localdate().isoformat(), "remark": "",
            "items": [{"line_key": line["id"], "supplier_id": str(self.other.pk), "zone_id": str(self.zone.pk),
                       "received_quantity": line["demand_quantity"], "remark": ""} for line in page.data["data"]["lines"]],
        }
        return self.post_receipt(page, body).data["data"]["inbound_number"]

    def listing(self, keyword=""):
        response = self.client.get(ROOT + "procurement-inbound-orders/", {"q": keyword})
        self.assertEqual(response.status_code, 200, response.data)
        return response.json()["data"]

    def assert_task_identity(self, row):
        self.assertTrue(row["task_receipts"])
        self.assertEqual(row["id"], str(self.task.pk))
        self.assertEqual(row["production_task_number"], self.task.task_number)
        self.assertEqual(row["order_number"], "")
        self.assertNotIn("purchase_batches", row)
        self.assertNotIn("purchase_numbers", row)

    def task_row(self, keyword=""):
        row, = self.listing(keyword)
        self.assert_task_identity(row)
        self.assertIsNone(row["batch_number"])
        return row

    def task_detail(self):
        response = self.client.get(ROOT + "inbound-task-detail/", {"production_task_id": str(self.task.pk)})
        self.assertEqual(response.status_code, 200, response.data)
        detail = response.json()["data"]
        self.assert_task_identity(detail)
        return detail

    def assert_allocations(self, expected):
        tracked = arrival_rows(task_ids=[self.task.pk], include_history=True)
        fields = ("ordered_quantity", "received_quantity", "unreceived_quantity")
        self.assertCountEqual([(row["purchase_order_no"], *(Decimal(row[key]) for key in fields)) for row in tracked],
                              expected)

    def test_one_receipt_across_purchasing_orders_and_extra(self):
        self.create_group()
        first, second = self.batch("200"), self.batch("600")
        # 两张已确认的采购单均已进入执行阶段，仓管仅提交一次实收数。
        PurchaseOrder.objects.filter(pk__in=[first["id"], second["id"]]).update(status="PURCHASING")
        page = self.lines()
        body = self.request_body(page, received_quantity="950")
        result = self.post_receipt(page, body)
        replay = self.post_receipt(page, body, expected=200)
        self.assertEqual(replay.data["data"]["id"], result.data["data"]["id"])
        self.post_receipt(page, {**body, "items": [{**body["items"][0], "received_quantity": "951"}]}, expected=409)

        receipts = MaterialInbound.objects.select_related("purchase_order").prefetch_related("lines")
        self.assertEqual(receipts.count(), 3)
        extra = receipts.get(purchase_order__status="RECEIPT_ONLY")
        self.assertCountEqual([(str(r.purchase_order_id), r.lines.get().received_quantity) for r in receipts],
                              [(str(first["id"]), 200), (str(second["id"]), 600), (str(extra.purchase_order_id), 150)])
        self.assert_allocations([(first["order_number"], 200, 200, 0), (second["order_number"], 600, 600, 0)])
        self.assertEqual(PublicStockBalance.objects.get().quantity, 950)
        self.assertCountEqual(list(PublicStockMovement.objects.values_list("quantity", flat=True)), [200, 600, 150])
        self.assertCountEqual(list(PurchasePayableLine.objects.values_list("accepted_quantity", "reference_unit_price")),
                              [(200, 2), (600, 2), (150, None)])
        row = self.task_row()
        self.assertEqual((row["receipt_batch_count"], row["pending_quality_count"], Decimal(row["received_quantity"])),
                         (1, 3, 950))
        batch, = self.task_detail()["inbounds"]
        self.assertCountEqual([(line["inbound_number"], line["inbound_status"]) for line in batch["lines"]],
                              [(r.inbound_number, "PENDING_QUALITY") for r in receipts])
        material, = batch["material_lines"]
        self.assertEqual((batch["material_count"], Decimal(material["received_quantity"])), (1, 950))
        self.assertCountEqual(material["inbound_number"].split("、"), [r.inbound_number for r in receipts])

        reviewed = inventory_fixture.MaterialInventoryApiTests.confirm_quality(self, result)
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        row = self.task_row()
        self.assertEqual((row["receipt_batch_count"], row["pending_quality_count"], row["confirmed_batch_count"]), (1, 2, 1))
        batch, = self.task_detail()["inbounds"]
        self.assertEqual(batch["status_display"], "部分已检")
        self.assertCountEqual([(Decimal(line["received_quantity"]), line["inbound_status"]) for line in batch["lines"]],
                              [(200, "CONFIRMED"), (600, "PENDING_QUALITY"), (150, "PENDING_QUALITY")])
        self.assertEqual(batch["material_count"], 1)
        self.assertCountEqual([(Decimal(line["received_quantity"]), line["inbound_status"]) for line in batch["material_lines"]],
                              [(200, "CONFIRMED"), (750, "PENDING_QUALITY")])
        self.assertEqual(self.lines().json()["data"]["inbounds"], [batch])

    def test_confirmed_purchase_shows_whole_bom_before_receipts_and_remains_after_completion(self):
        self.add_fabrics([("黑", "B1"), ("黑", "B2")])
        self.create_group()
        draft = self.batch("200", confirm=False)
        self.assertEqual(self.listing(), [])
        url = f"/api/v1/purchase-orders/{draft['id']}/"
        confirmed = self.client.post(url + "confirm/", {}, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        order = confirmed.data["data"]
        self.assertEqual(order["status"], "SUBMITTED")
        row = self.task_row(order["order_number"])
        self.assertEqual((row["line_count"], row["remaining_line_count"], row["pending_quality_count"]), (3, 3, 0))
        self.assertCountEqual([section["id"] for section in row["receiving_sections"]], ["HARDWARE", "FABRIC"])
        detail = self.task_detail()
        self.assertEqual(detail["inbounds"], [])
        self.assertCountEqual([(Decimal(line["demand_quantity"]), Decimal(line["actual_purchase_quantity"])
                               if line["actual_purchase_quantity"] is not None else None) for line in detail["lines"]],
                              [(2000, 200), (400, None), (100, None)])

        receipt = self.receive(order, "100").data["data"]
        self.assertEqual(self.task_row()["confirmed_batch_count"], 1)
        current = self.client.get(url)
        self.assertEqual(current.data["data"]["status"], "PURCHASING")
        closed = self.client.post(url + "complete/", {"remark": "本批关闭"}, format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(closed.status_code, 200, closed.data)
        self.assertEqual(closed.data["data"]["status"], "COMPLETED")
        self.assertEqual(self.task_row(order["order_number"])["line_count"], 3)
        self.assertEqual([batch["inbound_number"] for batch in self.task_detail()["inbounds"]], [receipt["inbound_number"]])

    def test_receiving_across_two_purchases_over_receipt_and_return_keep_original_entries(self):
        self.create_group()
        first, second = self.batch("200")["order_number"], self.batch("600")["order_number"]
        for keyword in ("", first, second):
            row = self.task_row(keyword)
            self.assertEqual((row["line_count"], row["remaining_line_count"], row["pending_quality_count"]), (1, 1, 0))
            self.assertEqual(Decimal(row["received_quantity"]), 0)
        page = self.lines()
        line, = page.data["data"]["lines"]
        self.assertEqual(Decimal(line["purchased_quantity"]), 800)
        first_receipt = self.post_receipt(page, self.request_body(page, received_quantity="300")).data["data"]
        self.assertEqual(self.task_row()["pending_quality_count"], 1)
        self.assert_allocations([(first, 200, 200, 0), (second, 600, 100, 500)])

        page = self.lines()
        extra = self.post_receipt(page, self.request_body(page, received_quantity="650"))
        row = self.task_row()
        self.assertEqual((row["remaining_line_count"], row["pending_quality_count"], Decimal(row["received_quantity"])),
                         (0, 2, 950))
        self.assert_allocations([(first, 200, 200, 0), (second, 600, 600, 0)])
        self.assertEqual(PublicStockBalance.objects.get().quantity, 950)

        reviewed = inventory_fixture.MaterialInventoryApiTests.confirm_quality(self, extra, return_quantity="200")
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        row = self.task_row()
        self.assertEqual((row["remaining_line_count"], row["pending_quality_count"], row["confirmed_batch_count"]), (1, 1, 1))
        self.assertEqual(row["return_status"], "QUALITY_GENERATED")
        detail = self.task_detail()
        receipts = [first_receipt, extra.data["data"]]
        self.assertCountEqual([r["inbound_number"] for r in detail["inbounds"]], [r["inbound_number"] for r in receipts])
        returned, = detail["returns"]
        self.assertEqual(returned["inbound_number"], extra.data["data"]["inbound_number"])
        line, = detail["lines"]
        self.assertEqual(tuple(Decimal(line[key]) for key in (
            "actual_purchase_quantity", "received_quantity", "return_quantity", "accepted_quantity",
        )), (800, 950, 200, 450))
        self.assert_allocations([(first, 200, 200, 0), (second, 600, 550, 50)])
        self.assertEqual(MaterialInbound.objects.count(), 2)
        original, additional = [str(r["lines"][0]["id"]) for r in receipts]
        self.assertCountEqual([(str(m.source_line_id), m.quantity) for m in PublicStockMovement.objects.filter(direction="IN")],
                              [(original, 300), (additional, 650)])
        self.assertEqual(PublicStockMovement.objects.get(direction="OUT").quantity, 200)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 750)
        self.assertCountEqual([(str(p.material_inbound_line_id), p.accepted_quantity) for p in PurchasePayableLine.objects.all()],
                              [(original, 300), (additional, 450)])

    def test_first_receipt_shows_whole_bom_and_further_sections_append_batches(self):
        self.add_fabrics([("黑", "B1"), ("黑", "B2")])
        self.assertEqual(self.listing(), [])
        first = self.receive_hardware("300")
        row = self.task_row(self.task.task_number)
        self.assertEqual((row["line_count"], row["remaining_line_count"], row["pending_quality_count"]), (3, 3, 1))
        self.assertCountEqual([section["id"] for section in row["receiving_sections"]], ["HARDWARE", "FABRIC"])
        lines = self.task_detail()["lines"]
        self.assertCountEqual([(Decimal(line["demand_quantity"]), Decimal(line["received_quantity"])) for line in lines],
                              [(2000, 300), (400, 0), (100, 0)])
        for line in lines:
            self.assertIsNone(line["actual_purchase_quantity"])

        fabrics = self.receive_fabrics()
        last = self.receive_hardware("200")
        for keyword in ("", first, self.other.supplier_name):
            row = self.task_row(keyword)
            self.assertEqual((row["line_count"], row["remaining_line_count"], row["pending_quality_count"]), (3, 1, 3))
            self.assertIsNone(row["received_quantity"])  # 米与件不能直接加总。
        detail = self.task_detail()
        self.assertCountEqual([batch["inbound_number"] for batch in detail["inbounds"]], [first, fabrics, last])
        self.assertCountEqual([len(batch["lines"]) for batch in detail["inbounds"]], [1, 2, 1])
        self.assertCountEqual([Decimal(line["received_quantity"]) for line in detail["lines"]], [500, 400, 100])

    def test_later_confirmed_purchase_batches_share_one_receipt_without_reposting(self):
        original = self.receive_hardware("300")
        self.create_group()
        draft = self.batch("200", confirm=False)
        self.assertEqual(self.task_row()["pending_quality_count"], 1)
        line, = self.task_detail()["lines"]
        self.assertIsNone(line["actual_purchase_quantity"])
        confirmed = self.client.post(f"/api/v1/purchase-orders/{draft['id']}/confirm/", {}, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        second = self.batch("600")
        numbers = [confirmed.data["data"]["order_number"], second["order_number"]]
        for keyword in ("", *numbers):
            row = self.task_row(keyword)
            self.assertEqual((row["line_count"], row["remaining_line_count"], row["pending_quality_count"]), (1, 1, 1))
            self.assertEqual(Decimal(row["received_quantity"]), 300)
            self.assertEqual(Decimal(row["receipt_progress_percent"]), Decimal("37.5"))
        detail = self.task_detail()
        self.assertEqual([batch["inbound_number"] for batch in detail["inbounds"]], [original])
        line, = detail["lines"]
        self.assertEqual(tuple(Decimal(line[key]) for key in (
            "demand_quantity", "actual_purchase_quantity", "received_quantity",
        )), (2000, 800, 300))
        self.assert_allocations([(numbers[0], 200, 200, 0), (numbers[1], 600, 100, 500)])
        self.assertEqual(MaterialInbound.objects.count(), 1)
        self.assertEqual(PublicStockMovement.objects.get().quantity, 300)
        self.assertEqual(PurchasePayableLine.objects.get().accepted_quantity, 300)

        normal = self.receive(second, "500").data["data"]["inbound_number"]
        row = self.task_row()
        self.assertEqual((row["remaining_line_count"], row["pending_quality_count"], row["confirmed_batch_count"]), (0, 1, 1))
        self.assertEqual(Decimal(row["received_quantity"]), 800)
        detail = self.task_detail()
        self.assertCountEqual([batch["inbound_number"] for batch in detail["inbounds"]], [original, normal])
        line, = detail["lines"]
        self.assertEqual(Decimal(line["received_quantity"]), 800)
        per_batch = self.client.get(f"/api/v1/purchase-orders/{second['id']}/details/?receiving=1")
        self.assertEqual(per_batch.status_code, 200, per_batch.data)
        batch_line, = per_batch.data["data"]["lines"]
        self.assertEqual(tuple(Decimal(batch_line[key]) for key in (
            "received_quantity", "direct_received_quantity", "accepted_quantity",
        )), (600, 100, 500))
        self.assertEqual([r["inbound_number"] for r in per_batch.data["data"]["inbounds"]], [normal])

    def test_fully_returned_direct_batch_remains_traceable_without_receipt_progress(self):
        page = self.lines()
        receipt = self.post_receipt(page, self.request_body(page, received_quantity="90"))
        result = inventory_fixture.MaterialInventoryApiTests.confirm_quality(self, receipt, return_quantity="90")
        self.assertEqual(result.status_code, 200, result.data)
        row = self.task_row()
        self.assertEqual((row["receiving_status"], Decimal(row["receipt_progress_percent"])), ("PENDING_RECEIPT", 0))
        self.assertEqual((row["confirmed_batch_count"], row["return_status"]), (1, "QUALITY_GENERATED"))
        detail = self.task_detail()
        self.assertEqual((len(detail["inbounds"]), len(detail["returns"])), (1, 1))
        line, = detail["lines"]
        self.assertEqual(tuple(Decimal(line[key]) for key in (
            "received_quantity", "return_quantity", "accepted_quantity",
        )), (90, 90, 0))

    def test_other_supplier_cannot_complete_same_material(self):
        self.receive_hardware("90", self.other)
        self.create_group()
        order = self.batch("50")
        for keyword in (self.supplier.supplier_name, self.other.supplier_name, order["order_number"]):
            row = self.task_row(keyword)
            self.assertCountEqual(row["supplier_names"], [self.supplier.supplier_name, self.other.supplier_name])
            self.assertEqual((row["line_count"], row["remaining_line_count"], row["pending_quality_count"]), (1, 1, 1))
            self.assertEqual(Decimal(row["receipt_progress_percent"]), 0)
        tracked, = arrival_rows(task_ids=[self.task.pk])
        self.assertEqual((Decimal(tracked["received_quantity"]), Decimal(tracked["unreceived_quantity"])), (0, 50))

    def test_scoped_receiver_cannot_search_or_read_hidden_batches(self):
        self.add_fabrics([("红", "R"), ("蓝", "B")])
        visible = self.receive_hardware("300")
        hidden = self.receive_fabrics()
        with self.settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True):
            self.scoped_actor()
            grant = self.grant("inventory.receive_material", "MATERIAL")
            MaterialSectionGrant.objects.create(grant=grant, sections=["HARDWARE"])
            self.assertEqual(self.listing(self.other.supplier_name), [])
            self.assertEqual(self.listing(hidden), [])
            row = self.task_row(self.task.task_number)
            self.assertEqual((row["line_count"], row["pending_quality_count"]), (1, 1))
            self.assertEqual(row["supplier_names"], [self.supplier.supplier_name])
            self.assertEqual([section["id"] for section in row["receiving_sections"]], ["HARDWARE"])
            detail = self.task_detail()
            self.assertEqual(len(detail["lines"]), 1)
            self.assertEqual([batch["inbound_number"] for batch in detail["inbounds"]], [visible])
