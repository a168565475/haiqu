from copy import deepcopy
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomSectionType, BomStatus
from apps.inventory.models import MaterialInboundLine, PublicStockBalance, Warehouse, WarehouseZone
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.material_issues.catalog_requirements import catalog_requirement_rows
from apps.production_tasks.models import ProductionTaskStatus
from apps.reference_data.models import ProductionUnit

from ..models import PurchaseGroup, PurchaseOrder, PurchaseScope, SupplierPurchaseSheet
from ..tracking_selectors import arrival_rows, coverage_rows
from . import test_purchase_groups as group_fixtures
from . import test_purchase_order_api as order_fixtures
from .group_test_fixtures import ensure_group_test_reference_data


class MultiProductPurchaseFixture:
    make_task = order_fixtures.PurchaseOrderApiTests.make_task
    make_product_line = order_fixtures.PurchaseOrderApiTests.make_product_line
    make_bom = order_fixtures.PurchaseOrderApiTests.make_bom
    get_source = order_fixtures.PurchaseOrderApiTests.get_source
    detail = group_fixtures.PurchaseGroupApiTests.detail
    batch = group_fixtures.PurchaseGroupApiTests.batch
    batch_payload = group_fixtures.PurchaseGroupApiTests.batch_payload
    receive = group_fixtures.PurchaseGroupApiTests.receive

    def setUp(self):
        ensure_group_test_reference_data()
        order_fixtures.PurchaseOrderApiTests.setUp(self)
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label__in=["inventory", "production_tasks"]))
        self.task = self.make_task("TWO-COLORS")
        self.red = self.make_product_line(self.task, quantity=400)
        self.blue = self.make_product_line(self.task, line_number=2, quantity=100)
        self.hardware = MaterialCatalog.objects.create(category_key="HARDWARE", template_key="HARDWARE", name="十字螺钉")
        unit = self.inventory_material.unit
        self.hardware.allowed_units.create(scope="BASE", unit=unit)
        self.hardware.attribute_values.create(scope="BASE", field_key="specification", value="5×33")
        selected = build_material_snapshot(catalog=self.hardware, scope="BASE", processing_state="RAW",
            attributes={"specification": "5×33"}, unit_id=unit.pk, required_fields=["specification"])
        for product, color in ((self.red, "红"), (self.blue, "蓝")):
            product.color_name_snapshot = color
            product.save(update_fields=["color_name_snapshot"])
        self.red_bom, self.red_screw = self.make_bom(self.red, section_type=BomSectionType.ACCESSORY,
            part_name=self.hardware.name, budget_quantity="1600", material_catalog=self.hardware, material_selection_snapshot=selected)
        self.blue_bom, self.blue_screw = self.make_bom(self.blue, section_type=BomSectionType.ACCESSORY,
            part_name=self.hardware.name, budget_quantity="400", material_catalog=self.hardware, material_selection_snapshot=selected)
        warehouse = Warehouse.objects.create(warehouse_number="MULTI-WH", warehouse_name="合并采购材料仓", warehouse_type="MATERIAL")
        self.zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name="收货区")

    def payload(self):
        sources = []
        for bom in (self.red_bom, self.blue_bom):
            response = self.get_source(self.task, bom)
            self.assertEqual(response.status_code, 200, response.data)
            sources.append({"bom_id": str(bom.pk), "source_revision": response.data["data"]["source_revision"]})
        return {"production_task_id": str(self.task.pk), "sources": sources}

    def create_group(self):
        result = self.client.post("/api/v1/purchase-groups/", self.payload(), format="json")
        self.assertEqual(result.status_code, 201, result.data)
        data = result.data["data"]
        self.group_id = data["id"]
        self.line_id = next(row["id"] for row in data["progress"]["lines"]
            if str(row["source_snapshot"]["material_catalog_id"]) == str(self.hardware.pk))
        return data

    def add_fabrics(self, colors):
        catalog = MaterialCatalog.objects.create(category_key="FABRIC", template_key="FABRIC", name="600D 面料")
        unit, _ = ProductionUnit.objects.get_or_create(unit_name="米", catalog_owner=None, defaults={"unit_code": "MULTI-M"})
        catalog.allowed_units.create(scope="BASE", unit=unit)
        attributes = {"material": "涤纶", "fabric_spec": "600D", "width": "150cm"}
        for key, value in attributes.items():
            catalog.attribute_values.create(scope="BASE", field_key=key, value=value)
        for bom, (name, code) in zip((self.red_bom, self.blue_bom), colors, strict=True):
            color = catalog.attribute_values.create(scope="BASE", field_key="color", value=name, color_card="C", color_code=code)
            selected = build_material_snapshot(catalog=catalog, scope="BASE", processing_state="RAW",
                attributes={**attributes, "color": name}, unit_id=unit.pk, required_fields=[*attributes, "color"], color_option=color)
            section = bom.sections.create(line_number=2, section_type=BomSectionType.FABRIC, title="面料类")
            section.lines.create(line_number=1, material_catalog=catalog, material_selection_snapshot=selected,
                part_name=catalog.name, unit="米", total_purchase_quantity=str(bom.order_quantity))
        return catalog


class MultiProductPurchaseTests(MultiProductPurchaseFixture, APITestCase):
    def source_task_options(self):
        response = self.client.get("/api/v1/purchase-orders/options/", {"scope": "sources"})
        self.assertEqual(response.status_code, 200, response.data)
        return {row["id"]: row for row in response.data["data"]["production_tasks"]}

    def select_products(self, **selection):
        response = self.client.post("/api/v1/purchase-groups/",
            {"production_task_id": str(self.task.pk), **selection}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["data"]

    @override_settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=False)
    def test_pending_task_can_purchase_verified_colors_before_scheduling(self):
        self.task.status = ProductionTaskStatus.PENDING_VALIDATION
        self.task.save(update_fields=["status"])
        option = self.source_task_options()[str(self.task.pk)]
        self.assertTrue(option["can_create"])
        self.assertEqual(option["source_status_display"], "可采购")
        self.create_group()
        draft = self.batch("2000", confirm=False)
        self.assertEqual(draft["status"], "DRAFT")
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, ProductionTaskStatus.PENDING_VALIDATION)
        self.assertFalse(self.task.production_schedules.exists())

    @override_settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=False)
    def test_before_scheduling_only_verified_products_can_be_purchased(self):
        self.task.status = ProductionTaskStatus.PENDING_VALIDATION
        self.task.save(update_fields=["status"])
        self.make_bom(self.blue, version=2, status=BomStatus.PENDING_CONFIRMATION,
                      section_type=BomSectionType.ACCESSORY, budget_quantity="400")
        self.assertTrue(self.source_task_options()[str(self.task.pk)]["can_create"])
        options = self.get_source(self.task).data["data"]["bom_options"]
        red, blue = options
        self.assertTrue(red["can_create"])
        self.assertFalse(blue["can_create"])
        self.assertIn("BOM_NOT_VERIFIED", [reason["code"] for reason in blue["blockers"]])
        response = self.client.post("/api/v1/purchase-groups/", {
            "production_task_id": str(self.task.pk), "bom_id": red["bom_id"], "source_revision": red["source_revision"],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        group = response.data["data"]
        self.group_id = group["id"]
        self.line_id = group["progress"]["lines"][0]["id"]
        self.batch("100", confirm=False)
        self.red_bom.status = BomStatus.PENDING_CONFIRMATION
        self.red_bom.save(update_fields=["status"])
        blocked = self.client.post(f"/api/v1/purchase-groups/{self.group_id}/batches/", self.batch_payload(),
                                   format="json", HTTP_IF_MATCH=self.detail()["ETag"])
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertIn("最新 BOM", str(blocked.data))
        self.assertEqual(PurchaseOrder.objects.filter(production_task=self.task).count(), 1)

    @override_settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=False)
    def test_pending_task_after_append_checks_all_products_of_purchased_material_only(self):
        self.task.status = ProductionTaskStatus.PENDING_VALIDATION
        self.task.save(update_fields=["status"])
        self.add_fabrics([("红", "R1"), ("蓝", "B1")])
        red, blue = self.payload()["sources"]
        self.group_id = self.select_products(**red)["id"]
        self.red_bom.status = BomStatus.PENDING_CONFIRMATION
        self.red_bom.save(update_fields=["status"])
        rows = self.select_products(**blue)["progress"]["lines"]
        self.line_id = next(row["id"] for row in rows if len(row["source_snapshot"]["source_contributions"]) == 2)
        blocked = self.client.post(f"/api/v1/purchase-groups/{self.group_id}/batches/", self.batch_payload(),
            format="json", HTTP_IF_MATCH=self.detail()["ETag"])
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertIn("最新 BOM", str(blocked.data))
        self.line_id = next(row["id"] for row in rows if row["product_line_id_snapshot"] == str(self.blue.pk))
        self.batch("100", confirm=False)

    def test_creation_options_count_only_products_without_standard_demand(self):
        task_id = str(self.task.pk)
        fabric = self.add_fabrics([("红", "R1"), ("蓝", "B1")])
        PurchaseGroup.objects.create(group_number="PACK-OPTIONS", production_task=self.task,
            purchase_scope=PurchaseScope.PACKAGING, product_line_id_snapshot=self.blue.pk,
            source_bom_id_snapshot=self.blue_bom.pk)
        red, blue = self.payload()["sources"]
        self.assertEqual(self.source_task_options()[task_id]["remaining_product_count"], 2)
        first = self.select_products(**red)
        expected = [{"id": first["id"], "group_number": first["group_number"]}]
        option = self.source_task_options()[task_id]
        self.assertTrue(option["can_create"])
        self.assertEqual(option["remaining_product_count"], 1)
        self.assertEqual(option["unstarted_purchase_groups"], expected)
        combined = self.select_products(**blue)
        self.assertEqual(combined["id"], first["id"])
        self.assertEqual(combined["group_number"], first["group_number"])
        self.assertCountEqual([row["color_name"] for row in combined["products"]], ["红", "蓝"])
        self.assertEqual(combined["progress"]["line_count"], 3)
        self.assertCountEqual([
            (row["source_snapshot"]["material_selection_snapshot"]["color_code"], Decimal(row["required_quantity"]))
            for row in combined["progress"]["lines"] if row["source_snapshot"]["material_catalog_id"] == str(fabric.pk)
        ], [("R1", 400), ("B1", 100)])
        option = self.source_task_options()[task_id]
        self.assertFalse(option["can_create"])
        self.assertEqual(option["remaining_product_count"], 0)
        self.assertEqual(option["unstarted_purchase_groups"], expected)
        self.assertEqual(PurchaseGroup.objects.filter(production_task=self.task, purchase_scope=PurchaseScope.STANDARD).count(), 1)

    def test_append_product_after_confirmed_batch_preserves_original_purchase_and_progress(self):
        red, blue = self.payload()["sources"]
        first = self.select_products(**red)
        self.group_id = first["id"]
        self.line_id = first["progress"]["lines"][0]["id"]
        order = self.batch("1000")
        task_id = str(self.task.pk)
        option = self.source_task_options()[task_id]
        self.assertTrue(option["can_create"])
        self.assertEqual(option["remaining_product_count"], 1)
        self.assertTrue(self.get_source(self.task, self.blue_bom).data["data"]["can_create"])

        combined = self.select_products(**blue)
        self.assertEqual(combined["id"], first["id"])
        self.assertEqual(combined["group_number"], first["group_number"])
        self.assertNotIn(task_id, self.source_task_options())
        retry = self.select_products(**blue)
        self.assertEqual(retry["id"], first["id"])
        self.assertEqual(retry["progress"], combined["progress"])
        self.assertEqual(PurchaseGroup.objects.filter(production_task=self.task).count(), 1)
        row, = retry["progress"]["lines"]
        self.assertEqual(row["id"], self.line_id)
        self.assertEqual(row["compatibility_issues"], [])
        self.assertEqual(tuple(Decimal(row[key]) for key in (
            "required_quantity", "purchased_quantity", "planned_purchase_quantity", "remaining_purchase_quantity",
        )), (2000, 1000, 1000, 1000))
        self.assertCountEqual([(r["bom_id"], Decimal(r["required_quantity"]))
                               for r in row["source_snapshot"]["source_contributions"]],
                              [(str(self.red_bom.pk), 1600), (str(self.blue_bom.pk), 400)])

        saved = PurchaseOrder.objects.get(pk=order["id"])
        self.assertEqual(str(saved.purchase_group_id), self.group_id)
        self.assertEqual((saved.order_number, saved.total_amount), (order["order_number"], 2000))
        line = saved.lines.get()
        self.assertEqual((str(line.pk), str(line.purchase_group_line_id)), (order["lines"][0]["id"], self.line_id))
        self.assertEqual((line.bom_id, line.required_quantity, line.actual_purchase_quantity, line.amount),
                         (self.red_bom.pk, 1600, 1000, 2000))
        self.batch("1000")
        final, = self.detail().data["data"]["progress"]["lines"]
        self.assertEqual((Decimal(final["purchased_quantity"]), Decimal(final["remaining_purchase_quantity"])), (2000, 0))

    def test_three_then_two_products_keep_one_demand_with_receipts_and_no_double_count(self):
        sources = self.payload()["sources"]
        for index in range(3, 6):
            product = self.make_product_line(self.task, line_number=index)
            bom, _ = self.make_bom(product, section_type=BomSectionType.ACCESSORY, budget_quantity="100",
                part_name=self.hardware.name, material_catalog=self.hardware,
                material_selection_snapshot=self.red_screw.material_selection_snapshot)
            source = self.get_source(self.task, bom).data["data"]
            sources.append({"bom_id": str(bom.pk), "source_revision": source["source_revision"]})
        first = self.select_products(sources=sources[:3])
        self.group_id = first["id"]
        self.line_id = first["progress"]["lines"][0]["id"]
        self.receive(self.batch("1000"), "1000")
        self.assertEqual(self.source_task_options()[str(self.task.pk)]["remaining_product_count"], 2)
        before = self.detail()
        stale = self.client.post("/api/v1/purchase-groups/", {
            "production_task_id": str(self.task.pk),
            "sources": [sources[3], {**sources[4], "source_revision": "0" * 64}],
        }, format="json")
        self.assertEqual(stale.status_code, 409, stale.data)
        self.assertEqual(self.detail()["ETag"], before["ETag"])
        added = self.select_products(sources=sources[3:])
        self.assertEqual((added["id"], added["group_number"]), (first["id"], first["group_number"]))
        self.assertEqual(len(added["products"]), 5)
        self.assertEqual(len(added["batches"]), 1)
        self.assertNotIn(str(self.task.pk), self.source_task_options())
        row, = added["progress"]["lines"]
        self.assertEqual(len(row["source_snapshot"]["source_contributions"]), 5)
        self.assertEqual(tuple(Decimal(row[key]) for key in ("required_quantity", "purchased_quantity",
            "accepted_quantity", "remaining_purchase_quantity")), (2300, 1000, 1000, 1300))
        self.assertEqual(PublicStockBalance.objects.get().quantity, 1000)
        self.assertEqual(self.select_products(sources=sources[3:]), added)
        result = self.client.get("/api/v1/purchase-groups/", {"production_task_id": str(self.task.pk)})
        self.assertEqual([group["id"] for group in result.data["data"]], [self.group_id])
        old_page = self.client.post(f"/api/v1/purchase-groups/{self.group_id}/batches/", self.batch_payload(),
            format="json", HTTP_IF_MATCH=before["ETag"])
        self.assertEqual(old_page.status_code, 412, old_page.data)

    def test_combined_demand_is_available_for_filling_until_a_batch_is_saved(self):
        group = self.create_group()
        task_id = str(self.task.pk)
        row = self.source_task_options()[task_id]
        self.assertFalse(row["can_create"])
        self.assertEqual(row["remaining_product_count"], 0)
        self.assertEqual(row["unstarted_purchase_groups"], [{"id": group["id"], "group_number": group["group_number"]}])
        draft = self.batch(confirm=False)
        self.assertNotIn(task_id, self.source_task_options())
        third = self.make_product_line(self.task, line_number=3)
        third_bom, _ = self.make_bom(third, section_type=BomSectionType.ACCESSORY, budget_quantity="10",
            part_name=self.hardware.name, material_catalog=self.hardware,
            material_selection_snapshot=self.red_screw.material_selection_snapshot)
        self.assertEqual(self.source_task_options()[task_id]["remaining_product_count"], 1)
        third_source = self.get_source(self.task, third_bom).data["data"]
        self.assertTrue(third_source["can_create"])
        # 再选已加入的红色和新产品，只增加新产品用量。
        red = self.payload()["sources"][0]
        extra = {"bom_id": str(third_bom.pk), "source_revision": third_source["source_revision"]}
        updated = self.select_products(sources=[red, extra])
        self.assertEqual((updated["id"], updated["group_number"]), (group["id"], group["group_number"]))
        self.assertCountEqual([item["product_line_id"] for item in updated["products"]],
                              [str(self.red.pk), str(self.blue.pk), str(third.pk)])
        self.assertEqual([item["id"] for item in updated["batches"]], [draft["id"]])
        merged, = updated["progress"]["lines"]
        self.assertEqual(merged["id"], self.line_id)
        self.assertEqual(tuple(Decimal(merged[key]) for key in (
            "required_quantity", "planned_purchase_quantity", "remaining_purchase_quantity",
        )), (2010, 120, 1890))
        self.assertNotIn(task_id, self.source_task_options())

    def test_select_two_products_combines_screws_but_preserves_material_colors_and_contributions(self):
        fabric = self.add_fabrics([("红", "R1"), ("蓝", "B1")])
        data = self.create_group()
        self.assertCountEqual([(row["product_line_id"], row["color_name"]) for row in data["products"]],
            [(str(self.red.pk), "红"), (str(self.blue.pk), "蓝")])
        lines = data["progress"]["lines"]
        self.assertEqual(len(lines), 3)
        screw = next(row for row in lines if row["id"] == self.line_id)
        self.assertEqual(Decimal(screw["required_quantity"]), 2000)
        self.assertCountEqual([(row["bom_id"], row["bom_line_id"], row["product_line_id"], Decimal(row["required_quantity"]))
            for row in screw["source_snapshot"]["source_contributions"]], [
            (str(self.red_bom.pk), str(self.red_screw.pk), str(self.red.pk), Decimal(1600)),
            (str(self.blue_bom.pk), str(self.blue_screw.pk), str(self.blue.pk), Decimal(400)),
        ])
        fabrics = [row for row in lines if str(row["source_snapshot"]["material_catalog_id"]) == str(fabric.pk)]
        self.assertCountEqual([(row["source_snapshot"]["material_selection_snapshot"]["color_code"], Decimal(row["required_quantity"]))
            for row in fabrics], [("R1", Decimal(400)), ("B1", Decimal(100))])

    def test_same_fabric_color_name_with_two_color_codes_stays_separate(self):
        fabric = self.add_fabrics([("红", "R1"), ("红", "R2")])
        lines = self.create_group()["progress"]["lines"]
        codes = [row["source_snapshot"]["material_selection_snapshot"]["color_code"] for row in lines
            if str(row["source_snapshot"]["material_catalog_id"]) == str(fabric.pk)]
        self.assertCountEqual(codes, ["R1", "R2"])

    def test_task_tracking_merges_before_paging_and_resolves_each_original_link(self):
        api = "/api/v1/purchase-tracking/coverage/"
        params = {"production_task_id": self.task.pk, "purchase_scope": "STANDARD"}
        originals = self.client.get(api, params)
        self.assertEqual(originals.status_code, 200, originals.data)
        self.assertEqual(originals.data["meta"]["total"], 2)
        merged = self.client.get(api, {**params, "by_task": True, "page_size": 1})
        self.assertEqual(merged.status_code, 200, merged.data)
        self.assertEqual(merged.data["meta"]["total"], 1)
        row, = merged.data["data"]
        self.assertEqual([p["color"] for p in row["products"]], ["红", "蓝"])
        self.assertEqual([Decimal(p["quantity"]) for p in row["products"]], [1600, 400])
        self.assertEqual(Decimal(row["remaining_quantity"]), 2000)
        self.assertCountEqual([a["path"] for a in row["actions"]],
                              [a["path"] for src in originals.data["data"] for a in src["actions"]])
        for source in originals.data["data"]:
            linked, = self.client.get(api, {**params, "by_task": True, "row_key": source["row_key"]}).data["data"]
            self.assertEqual(linked["row_key"], source["row_key"])
            self.assertEqual(linked["products"], row["products"])

    def test_tracking_counts_merged_material_once_and_detects_second_products_bom_changes(self):
        self.add_fabrics([("红", "R1"), ("蓝", "B1")])
        self.create_group()
        self.batch("1500")
        rows = coverage_rows(task_ids=[self.task.pk])
        self.assertEqual(len(rows), 3)
        screw, = [row for row in rows if row["material_name"] == self.hardware.name]
        self.assertTrue(screw["source_reliable"], screw["verification_notes"])
        self.assertEqual((Decimal(screw["required_quantity"]), Decimal(screw["purchased_quantity"]),
            Decimal(screw["remaining_quantity"])), (2000, 1500, 500))
        self.assertIn("红", screw["product_name"])
        self.assertIn("蓝", screw["product_name"])
        arrival, = arrival_rows(task_ids=[self.task.pk])
        self.assertEqual(arrival["product_name"], screw["product_name"])
        grouped, = [r for r in coverage_rows(task_ids=[self.task.pk], by_task=True) if r["material_name"] == self.hardware.name]
        self.assertEqual(Decimal(grouped["purchased_quantity"]), 1500)
        self.assertEqual(Decimal(grouped["remaining_quantity"]), 500)
        purchase, = arrival_rows(task_ids=[self.task.pk], by_task=True)
        self.assertEqual(Decimal(purchase["ordered_quantity"]), 1500)
        for row in (purchase, grouped):
            self.assertEqual([Decimal(p["quantity"]) for p in row["products"]], [1600, 400])
        self.blue_screw.budget_quantity = "401"
        self.blue_screw.save(update_fields=["budget_quantity"])
        rows = coverage_rows(task_ids=[self.task.pk])
        changed, = [row for row in rows if row["material_name"] == self.hardware.name]
        self.assertIn("DEMAND_CHANGED", [risk["code"] for risk in changed["risks"]])
        self.assertIsNone(changed["remaining_quantity"])

    def test_task_arrival_sums_amount_only_for_matching_unit_prices(self):
        self.create_group()
        batch = self.batch("100")
        original = PurchaseOrder.objects.get(pk=batch["id"]).lines.get()
        for number, price in enumerate((Decimal("2"), Decimal("2.5678"), Decimal("0"), None), start=2):
            line = deepcopy(original)
            line.pk = None
            line.line_number = number
            line.source_bom_line_id_snapshot = None
            line.actual_purchase_quantity = Decimal("30")
            line.unit_price = price
            line.amount = None if price is None else price * line.actual_purchase_quantity
            line.save(force_insert=True)

        response = self.client.get("/api/v1/purchase-tracking/arrivals/",
            {"production_task_id": self.task.pk, "purchase_scope": "STANDARD", "by_task": True})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertCountEqual([
            tuple(Decimal(row[key]) if row[key] is not None else None
                  for key in ("unit_price", "ordered_quantity", "amount"))
            for row in response.data["data"]
        ], [(2, 130, 260), (Decimal("2.5678"), 30, Decimal("77.0340")), (0, 30, 0), (None, 30, None)])

    def test_task_arrival_keeps_two_real_batches_and_counts_joint_receipt_once(self):
        self.create_group()
        delivered = self.batch("1500")
        self.receive(delivered, "1500")
        pending = self.batch("500")
        rows = arrival_rows(task_ids=[self.task.pk], include_history=True, by_task=True)
        self.assertEqual(len(rows), 2)
        batches = {r["purchase_order_id"]: r for r in rows}
        for order, expected in ((delivered, (1500, 1500, 0)), (pending, (500, 0, 500))):
            row = batches[str(order["id"])]
            self.assertEqual(tuple(Decimal(row[k]) for k in (
                "ordered_quantity", "received_quantity", "unreceived_quantity",
            )), expected)
            self.assertEqual([p["color"] for p in row["products"]], ["红", "蓝"])

    def test_partial_batch_sheet_receipt_and_product_issue_balances(self):
        self.create_group()
        first = self.batch("1500", confirm=False)
        self.assertEqual(len(first["lines"]), 1)
        self.assertEqual(Decimal(first["total_amount"]), 3000)
        progress = self.detail().data["data"]["progress"]["lines"][0]
        self.assertEqual(Decimal(progress["purchased_quantity"]), 0)
        self.assertEqual(Decimal(progress["remaining_purchase_quantity"]), 500)
        confirmed = self.client.post(f"/api/v1/purchase-orders/{first['id']}/confirm/", {}, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.receive(confirmed.data["data"], "1500")
        sheet_lines = SupplierPurchaseSheet.objects.get().content_snapshot["lines"]
        self.assertEqual(len(sheet_lines), 1)
        self.assertEqual(Decimal(sheet_lines[0]["quantity"]), 1500)
        self.assertEqual(MaterialInboundLine.objects.get().accepted_quantity, 1500)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 1500)
        progress = self.detail().data["data"]["progress"]["lines"][0]
        self.assertEqual(tuple(Decimal(progress[field]) for field in ("purchased_quantity", "accepted_quantity",
            "remaining_purchase_quantity")), (1500, 1500, 500))
        requirements = []
        for product, quantity in ((self.red, 1600), (self.blue, 400)):
            rows, blockers = catalog_requirement_rows(self.task.pk, product.pk)
            self.assertEqual(blockers, [])
            self.assertEqual(len(rows), 1)
            self.assertEqual((Decimal(rows[0]["required_quantity"]), Decimal(rows[0]["available_stock"])), (quantity, 1500))
            requirements.append(rows[0]["requirement_id"])
        self.assertNotEqual(*requirements)
        self.batch("500", confirm=False)
        self.assertEqual(Decimal(self.detail().data["data"]["progress"]["lines"][0]["remaining_purchase_quantity"]), 0)

    def test_existing_single_product_demands_carry_their_batches_into_combined_remaining(self):
        payload = self.payload()
        # 构造旧版同一任务下两份独立需求，避免第二次选料自动追加至第一份。
        red, blue = payload["sources"]
        first = self.select_products(**red)
        first_group = PurchaseGroup.objects.filter(pk=first["id"])
        first_group.update(archived_at=timezone.now())
        second = self.select_products(**blue)
        first_group.update(archived_at=None)
        self.assertNotEqual(first["id"], second["id"])
        self.group_id = first["id"]
        self.line_id = first["progress"]["lines"][0]["id"]
        draft = self.batch("1000", confirm=False)
        # 兼容更新前仅在总单表头记录来源的采购需求。
        PurchaseGroup.objects.get(pk=self.group_id).bom_sources.all().delete()
        source = self.get_source(self.task)
        self.assertEqual(source.status_code, 200, source.data)
        options = source.data["data"]["bom_options"]
        self.assertTrue(all(option["can_combine"] for option in options), options)
        payload["sources"] = [{"bom_id": option["bom_id"], "source_revision": option["combine_source_revision"]} for option in options]
        combined = self.client.post("/api/v1/purchase-groups/", payload, format="json")
        self.assertEqual(combined.status_code, 201, combined.data)
        group = combined.data["data"]
        row, = group["progress"]["lines"]
        self.assertEqual(tuple(Decimal(row[key]) for key in ("required_quantity", "planned_purchase_quantity", "remaining_purchase_quantity")),
            (2000, 1000, 1000))
        self.assertEqual(str(PurchaseOrder.objects.get(pk=draft["id"]).purchase_group_id), first["id"])
        blocked = self.client.post(f"/api/v1/purchase-groups/{self.group_id}/batches/", self.batch_payload("1"),
            format="json", HTTP_IF_MATCH=self.detail()["ETag"])
        self.assertEqual(blocked.status_code, 409, blocked.data)
        confirmed = self.client.post(f"/api/v1/purchase-orders/{draft['id']}/confirm/", {}, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.group_id, self.line_id = group["id"], row["id"]
        self.batch("500")
        self.assertEqual(Decimal(self.detail().data["data"]["progress"]["lines"][0]["remaining_purchase_quantity"]), 500)
        tracked, = coverage_rows(task_ids=[self.task.pk])
        self.assertTrue(tracked["source_reliable"], tracked["verification_notes"])
        self.assertEqual((Decimal(tracked["required_quantity"]), Decimal(tracked["purchased_quantity"]),
            Decimal(tracked["remaining_quantity"])), (2000, 1500, 500))
        before_delete = self.detail()
        old_url = f"/api/v1/purchase-orders/{draft['id']}/"
        removed = self.client.delete(old_url, HTTP_IF_MATCH=self.client.get(old_url)["ETag"])
        self.assertEqual(removed.status_code, 204, removed.data)
        refreshed = self.detail()
        self.assertNotEqual(refreshed["ETag"], before_delete["ETag"])
        self.assertEqual(Decimal(refreshed.data["data"]["progress"]["lines"][0]["remaining_purchase_quantity"]), 1500)

    def test_deleting_a_draft_restores_only_that_batch_to_remaining(self):
        self.create_group()
        self.batch("100")
        draft = self.batch("600", confirm=False)
        item = f"/api/v1/purchase-orders/{draft['id']}/"
        self.assertEqual(Decimal(self.detail().data["data"]["progress"]["lines"][0]["remaining_purchase_quantity"]), 1300)
        removed = self.client.delete(item, HTTP_IF_MATCH=self.client.get(item)["ETag"])
        self.assertEqual(removed.status_code, 204, removed.data)
        self.assertEqual(Decimal(self.detail().data["data"]["progress"]["lines"][0]["remaining_purchase_quantity"]), 1900)

    def test_different_order_and_stale_second_bom_do_not_partially_create(self):
        payload = self.payload()
        foreign_task = self.make_task("FOREIGN")
        foreign_product = self.make_product_line(foreign_task)
        foreign_bom, _ = self.make_bom(foreign_product, section_type=BomSectionType.ACCESSORY, budget_quantity="50")
        foreign_revision = self.get_source(foreign_task, foreign_bom).data["data"]["source_revision"]
        stale_source = {**payload["sources"][1], "source_revision": "0" * 64}
        for source in ({"bom_id": str(foreign_bom.pk), "source_revision": foreign_revision}, stale_source):
            with self.subTest(bom_id=source["bom_id"]):
                changed = deepcopy(payload)
                changed["sources"][1] = source
                response = self.client.post("/api/v1/purchase-groups/", changed, format="json")
                self.assertIn(response.status_code, (400, 404, 409), response.data)
                self.assertFalse(PurchaseGroup.objects.exists())

    def test_retry_with_reversed_products_returns_same_group(self):
        payload = self.payload()
        created = self.client.post("/api/v1/purchase-groups/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        payload["sources"].reverse()
        repeated = self.client.post("/api/v1/purchase-groups/", payload, format="json")
        self.assertEqual(repeated.status_code, 201, repeated.data)
        self.assertEqual(created.data["data"]["id"], repeated.data["data"]["id"])
        self.assertEqual(PurchaseGroup.objects.count(), 1)
