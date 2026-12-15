from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomLine, BomSectionType
from apps.inventory.models import MaterialInboundLine, Warehouse, WarehouseZone
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.organizations.models import Employee

from ..models import PurchaseGroup, PurchaseOrderLine
from ..tracking_selectors import coverage_rows
from . import test_packaging_purchase as packaging
from . import test_purchase_order_api as fixtures


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class ActualPackagingTests(APITestCase):
    make_task = fixtures.PurchaseOrderApiTests.make_task
    make_product_line = fixtures.PurchaseOrderApiTests.make_product_line
    make_bom = fixtures.PurchaseOrderApiTests.make_bom
    grant_packaging = packaging.PackagingPurchaseTests.grant_packaging

    def setUp(self):
        fixtures.PurchaseOrderApiTests.setUp(self)
        self.supplier.supplier_categories = ["PACKAGING"]
        self.supplier.save()
        self.grant_packaging()
        self.task = self.make_task("ACTUAL")
        self.task.followers.add(self.employee)
        self.product_line = self.make_product_line(self.task, quantity=1000)
        self.bom, _ = self.make_bom(self.product_line, empty=True)
        self.catalog = MaterialCatalog.objects.create(category_key="PACKAGING", template_key="CARTON", name="采购实际外箱")
        self.unit = self.inventory_material.unit
        self.catalog.allowed_units.create(scope="BASE", unit=self.unit)
        for size in ("40×30×20", "45×30×20"):
            self.catalog.attribute_values.create(scope="BASE", field_key="size", value=size)
        self.session = str(uuid4())
        self.url = packaging.PACKAGING

    def prepare_group(self):
        suggestions = self.client.get(self.url + "sources/").data["data"]
        page = self.client.post(self.url + "prepare/", {
            "batch_session_id": self.session, "sources": suggestions,
        }, format="json")
        self.assertEqual(page.status_code, 200, page.data)
        self.group_id = page.data["data"][0]["id"]
        self.etag = page["ETag"]
        return page.data["data"][0]["progress"]["lines"]

    def change(self, operation, *, size=None, expect=200, **fields):
        selection = {}
        if size:
            selection = {"material_catalog_id": str(self.catalog.pk), "catalog_version": self.catalog.updated_at.isoformat(),
                         "attributes": {"size": size}, "unit_id": str(self.unit.pk)}
        product = fields.pop("product_line_id", str(self.product_line.pk))
        response = self.client.post(self.url + "requirements/", {
            "group_ids": [self.group_id], "batch_session_id": self.session, "group_id": self.group_id,
            **({"product_line_id": product} if product else {}), "operation": operation, **selection, **fields,
        }, HTTP_IF_MATCH=self.etag, format="json")
        self.assertEqual(response.status_code, expect, response.data)
        if expect == 200:
            self.etag = response["ETag"]
            return response.data["data"][0]["progress"]["lines"]

    def confirm(self, *items):
        response = self.client.post(self.url + "confirm-page/", {
            "group_ids": [self.group_id], "batch_session_id": self.session, "batch": {
                "batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk),
                "lines": [{"purchase_group_line_id": row["id"], "actual_purchase_quantity": qty,
                           "unit_price": "2", "supplier_id": str(self.supplier.pk), "delivery_date": str(timezone.localdate())}
                          for row, qty in items]}},
            format="json", HTTP_IF_MATCH=self.etag)
        self.assertEqual(response.status_code, 200, response.data)
        self.session = str(uuid4())
        self.etag = self.client.get(self.url + "batch-page/", {
            "group_ids": [self.group_id], "batch_session_id": self.session})["ETag"]
        return [PurchaseOrderLine.objects.select_related("purchase_order").get(purchase_group_line_id=row["id"])
                for row, _ in items]

    def test_remaining_boxes_change_spec_and_flow_to_supplier_sheets_tracking_and_receiving(self):
        self.prepare_group()
        original, = self.change("add", size="40×30×20", units_per_box=10)
        self.assertEqual(Decimal(original["required_quantity"]), 100)
        old_order_line, = self.confirm((original, 80))
        lines = self.change("adjust", size="45×30×20", line_id=original["id"], units_per_box=10)
        replacement, = [line for line in lines if line["id"] != original["id"]]
        self.assertEqual(Decimal(replacement["remaining_purchase_quantity"]), 20)
        new_order_line, = self.confirm((replacement, 20))
        old_order_line.refresh_from_db()
        receiver = get_user_model().objects.create_superuser("actual_box_receiver")
        Employee.objects.create(user=receiver, employee_code="PKG-WH", display_name="验收仓管")
        self.client.force_authenticate(receiver)
        warehouse = Warehouse.objects.create(warehouse_number="PKG-QA", warehouse_name="包材仓", warehouse_type="MATERIAL")
        zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name="包材区")
        for line, size, quantity in ((old_order_line, "40×30×20", 80), (new_order_line, "45×30×20", 20)):
            self.assertEqual(line.actual_purchase_quantity, quantity)
            sheet, = line.purchase_order.supplier_purchase_sheets.get().content_snapshot["lines"]
            self.assertEqual(sheet["material_selection_snapshot"]["attributes"]["size"], size)
            result = self.client.post("/api/v1/material-inventory/receivings/", {
                "inbound_date": str(timezone.localdate()), "material_section": "PACKAGING",
                "items": [{"purchase_order_line_id": str(line.pk), "zone_id": str(zone.pk),
                           "expected_remaining_quantity": quantity, "received_quantity": quantity}],
            }, format="json")
            self.assertEqual(result.status_code, 201, result.data)
            actual = MaterialInboundLine.objects.get(purchase_order_line=line)
            self.assertEqual(actual.material_selection_snapshot["attributes"]["size"], size)
            self.assertEqual(actual.received_quantity, quantity)

        tracked = coverage_rows(task_ids=[self.task.pk], purchase_scope="PACKAGING")
        self.assertEqual(len({r["row_key"] for r in tracked}), 2)
        self.assertEqual({r["specification"]: (Decimal(r["purchased_quantity"]), Decimal(r["remaining_quantity"]))
                          for r in tracked if r["source_reliable"]}, {"40×30×20": (80, 0), "45×30×20": (20, 0)})
        self.assertFalse(BomLine.objects.filter(section__bom=self.bom).exists())

    def test_shared_boxes_round_per_product_and_explicit_quantity_is_stored_once(self):
        second = self.make_product_line(self.task, line_number=2, quantity=1)
        self.make_bom(second, empty=True)
        self.prepare_group()
        original, = self.change("add", product_line_id=None, size="40×30×20", units_per_box=2000)
        self.assertEqual(Decimal(original["required_quantity"]), 2)
        self.assertIsNone(original["product_line_id_snapshot"])
        ordered, = self.confirm((original, 1))
        self.assertIsNone(ordered.product_line_id_snapshot)
        self.change("adjust", product_line_id=None, size="45×30×20", line_id=original["id"], units_per_box=10, expect=400)
        rows = self.change("adjust", product_line_id=None, size="45×30×20", line_id=original["id"], required_quantity=5)
        quantities = {r["source_snapshot"]["specification_snapshot"]: Decimal(r["required_quantity"]) for r in rows}
        self.assertEqual(quantities, {"40×30×20": 1, "45×30×20": 5})
        tracked = coverage_rows(task_ids=[self.task.pk], purchase_scope="PACKAGING")
        self.assertTrue(all(r["source_reliable"] for r in tracked), tracked)
        self.assertEqual({r["specification"]: Decimal(r["remaining_quantity"]) for r in tracked}, {"40×30×20": 0, "45×30×20": 5})

    def test_bom_quantities_are_rounded_for_each_product_before_merging(self):
        second = self.make_product_line(self.task, line_number=2, quantity=5)
        second_bom, _ = self.make_bom(second, empty=True)
        for bom in (self.bom, second_bom):
            section = bom.sections.create(line_number=2, section_type=BomSectionType.ACCESSORY, title="包材类")
            section.lines.create(line_number=1, part_name="相同纸箱", category="包材", unit=self.unit.unit_name,
                                 raw_values={"units_per_box": "2000", "source_inventory_material_id": str(self.inventory_material.pk)})
        line, = self.prepare_group()
        self.assertEqual(Decimal(line["required_quantity"]), 2)
        self.assertEqual([Decimal(r["required_quantity"]) for r in line["source_snapshot"]["source_contributions"]], [1, 1])
        self.assertIsNotNone(line["packaging_material_key"])
        self.assertEqual({r["units_per_box"] for r in line["source_snapshot"]["source_contributions"]}, {"2000"})

    def test_later_product_keeps_adjusted_boxes_and_ordered_batch_on_original_group(self):
        self.prepare_group()
        original, = self.change("add", size="40×30×20", units_per_box=10)
        ordered, = self.confirm((original, 80))
        adjusted = self.change("adjust", size="45×30×20", line_id=original["id"], units_per_box=10)
        group = PurchaseGroup.objects.get(pk=self.group_id)
        order = ordered.purchase_order
        sheet = order.supplier_purchase_sheets.get()
        before = self.etag
        second = self.make_product_line(self.task, line_number=2, quantity=5)
        bom, _ = self.make_bom(second, empty=True)
        section = bom.sections.create(line_number=2, section_type=BomSectionType.ACCESSORY, title="包材类")
        section.lines.create(line_number=1, part_name="新增纸箱", category="包材", unit=self.unit.unit_name,
                             raw_values={"units_per_box": "2", "source_inventory_material_id": str(self.inventory_material.pk)})
        sources = self.client.get(self.url + "sources/").data["data"]
        new_source, = [row for row in sources if row["bom_id"] == str(bom.pk)]
        page = self.client.post(self.url + "prepare/", {
            "batch_session_id": self.session, "sources": [new_source],
        }, format="json")
        self.assertEqual(page.status_code, 200, page.data)
        self.assertNotEqual(page["ETag"], before)
        appended, = page.data["data"]
        self.assertEqual((appended["id"], appended["group_number"]), (self.group_id, group.group_number))
        self.assertCountEqual([row["product_line_id"] for row in appended["products"]],
                              [str(self.product_line.pk), str(second.pk)])
        rows = {row["id"]: row for row in appended["progress"]["lines"]}
        for row in adjusted:
            self.assertEqual(rows.pop(row["id"]), row)
        added, = rows.values()
        self.assertEqual(added["source_snapshot"]["part_name_snapshot"], "新增纸箱")
        self.assertEqual(Decimal(added["remaining_purchase_quantity"]), 3)
        self.assertEqual(appended["batch_page"]["next_batch_number"], 2)
        self.assertEqual(self.prepare_group(), appended["progress"]["lines"])
        self.assertEqual(self.etag, page["ETag"])
        saved = group.batches.get()
        self.assertEqual((saved.pk, saved.status, saved.batch_number), (order.pk, order.status, 1))
        saved_line = saved.lines.get()
        self.assertEqual((saved_line.pk, saved_line.actual_purchase_quantity), (ordered.pk, 80))
        self.assertEqual(saved.supplier_purchase_sheets.get(pk=sheet.pk).content_snapshot, sheet.content_snapshot)

    def test_two_existing_groups_share_one_task_entry_and_adjust_atomically(self):
        self.prepare_group()
        first_group = self.group_id
        first, = self.change("add", size="40×30×20", required_quantity=2)
        self.confirm((first, 1))
        second = self.make_product_line(self.task, line_number=2, quantity=5)
        second_bom, _ = self.make_bom(second, empty=True)
        # 旧版会为同一任务的后续产品另建包材需求，保留两张历史单验证跨单调整。
        sources = self.client.get(self.url + "sources/").data["data"]
        revision = next(row["source_revision"] for row in sources if row["bom_id"] == str(second_bom.pk))
        legacy = PurchaseGroup.objects.create(
            group_number="OLD-PACK-2", purchase_scope="PACKAGING", production_task=self.task,
            production_task_number_snapshot=self.task.task_number, sales_order_number_snapshot=self.task.order_number,
            customer_name_snapshot=self.customer.account_name, source_revision=revision,
            product_line_id_snapshot=second.pk, source_bom_id_snapshot=second_bom.pk, created_by_employee=self.employee,
        )
        legacy.bom_sources.create(product_line_id_snapshot=second.pk, bom_id_snapshot=second_bom.pk,
                                  source_revision=revision)
        suggestions = self.client.get(self.url + "sources/").data["data"]
        page = self.client.post(self.url + "prepare/", {"batch_session_id": self.session, "sources": suggestions}, format="json")
        self.assertEqual(page.status_code, 200, page.data)
        group_ids = [g["id"] for g in page.data["data"]]
        second_group = str(legacy.pk)
        self.assertCountEqual(group_ids, [first_group, second_group])

        def change(group_id, operation, size, etag, **fields):
            response = self.client.post(self.url + "requirements/", {
                "group_ids": group_ids, "batch_session_id": self.session, "group_id": group_id, "operation": operation,
                "material_catalog_id": str(self.catalog.pk), "catalog_version": self.catalog.updated_at.isoformat(),
                "attributes": {"size": size}, "unit_id": str(self.unit.pk), **fields,
            }, HTTP_IF_MATCH=etag, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            return response

        added = change(second_group, "add", "40×30×20", page["ETag"], required_quantity=3)
        source_lines = [r for g in added.data["data"] for r in g["progress"]["lines"]]
        self.assertEqual(len(source_lines), 2)
        self.assertEqual(len({r["packaging_material_key"] for r in source_lines}), 1)
        revised = change(first_group, "adjust", "45×30×20", added["ETag"], required_quantity=4, keep_quantity=2,
                         line_ids=[r["id"] for r in source_lines])
        rows = [r for g in revised.data["data"] for r in g["progress"]["lines"]]
        remaining = [r for r in rows if Decimal(r["remaining_purchase_quantity"])]
        self.assertEqual(len(remaining), 2)
        self.assertTrue(all(r["product_line_id_snapshot"] is None for r in remaining))
        self.assertEqual({r["source_snapshot"]["specification_snapshot"]: Decimal(r["remaining_purchase_quantity"])
                          for r in remaining}, {"40×30×20": 2, "45×30×20": 4})
        self.assertEqual(sum(Decimal(r["planned_purchase_quantity"]) for r in rows), 1)

    def test_two_sizes_remain_distinct_on_one_supplier_sheet(self):
        self.prepare_group()
        original, = self.change("add", size="40×30×20", units_per_box=10)
        old_etag = self.etag
        old_size, new_size = self.change("adjust", size="45×30×20", line_id=original["id"],
                                         keep_quantity=80, units_per_box=10)
        current_etag, self.etag = self.etag, old_etag
        self.change("skip", line_id=original["id"], expect=412)
        self.etag = current_etag
        self.assertEqual((Decimal(old_size["required_quantity"]), Decimal(new_size["required_quantity"])), (80, 20))
        first, second = self.confirm((old_size, 80), (new_size, 20))
        self.assertEqual(first.purchase_order_id, second.purchase_order_id)
        rows = first.purchase_order.supplier_purchase_sheets.get().content_snapshot["lines"]
        self.assertEqual([row["specification"] for row in rows], ["40×30×20", "45×30×20"])

    def test_saved_packaging_material_keeps_old_model_shape_and_printing(self):
        from apps.material_catalog.saved_selection import validate_saved_material

        saved = build_material_snapshot(catalog=self.catalog, scope="BASE", processing_state="RAW",
            attributes={"size": "40×30×20"}, required_fields=["size"], unit_id=self.unit.pk)
        saved["attributes"] = {"box_type": "半盖", "model": "A-12", "printing": "客户版 A"}
        self.assertEqual(validate_saved_material(saved), saved)

    def test_packaging_worker_adds_only_current_packaging_options(self):
        path = self.url + f"materials/{self.catalog.pk}/"
        original = self.client.get(path)["ETag"]
        templates = self.client.get(self.url + "material-options/").data["data"]["categories"][0]["templates"]
        for template in templates:
            self.assertFalse({field["key"] for field in template["fields"]} & {"box_type", "model", "printing"})

        def add(key, value, etag):
            return self.client.post(path + "options/", {"field_key": key, "value": value}, format="json", HTTP_IF_MATCH=etag)
        value = add("material", "瓦楞纸", original)
        self.assertEqual(value.status_code, 200, value.data)
        self.assertEqual(add("unit", "摞", original).status_code, 412)
        unit = add("unit", "摞", value["ETag"])
        self.assertEqual(unit.status_code, 200, unit.data)
        self.assertTrue(self.catalog.allowed_units.filter(unit__unit_name="摞", unit__catalog_owner=self.catalog).exists())
        for key in ("printing", "model", "box_type", "other"):
            self.assertEqual(add(key, "新值", unit["ETag"]).status_code, 400)
        other = MaterialCatalog.objects.create(category_key="HARDWARE", template_key="HARDWARE", name="五金")
        self.assertEqual(self.client.post(self.url + f"materials/{other.pk}/options/",
            {"field_key": "color", "value": "黑"}, format="json", HTTP_IF_MATCH=unit["ETag"]).status_code, 404)
        self.assertFalse(other.attribute_values.exists())
        unprivileged = get_user_model().objects.create_user(username="no_packaging_option_grant")
        Employee.objects.create(user=unprivileged, employee_code="NO-PKG-GRANT", display_name="无包材权限")
        self.client.force_authenticate(unprivileged)
        self.assertEqual(add("color", "绿", unit["ETag"]).status_code, 403)
        self.assertFalse(self.catalog.attribute_values.filter(value="绿").exists())

    def test_scoped_catalog_carton_quantity_and_skipped_rows(self):
        self.prepare_group()
        other = MaterialCatalog.objects.create(category_key="HARDWARE", template_key="HARDWARE", name="其他类别")
        records = self.client.get(self.url + "materials/").data["data"]
        self.assertIn(str(self.catalog.pk), {row["id"] for row in records})
        self.assertTrue(all(row["category_key"] == "PACKAGING" for row in records))
        self.assertEqual(self.client.get(self.url + f"materials/{other.pk}/").status_code, 404)
        detail = self.client.get(self.url + f"materials/{self.catalog.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("ETag", detail)
        self.assertEqual(self.client.get("/api/v1/material-catalog/").status_code, 403)
        self.catalog.attribute_values.create(scope="BASE", field_key="printing", value="/")
        self.change("add", size="/", units_per_box=8, expect=400)
        self.change("add", size="40×30×20", units_per_box=8, expect=400,
                    attributes={"size": "40×30×20", "printing": "/"})
        original, = self.change("add", size="40×30×20", units_per_box=8)
        self.assertEqual(Decimal(original["required_quantity"]), 125)
        self.change("adjust", size="未维护的尺寸", line_id=original["id"], required_quantity=20, expect=400)
        self.change("add", size="45×30×20", product_line_id=str(uuid4()), required_quantity=10, expect=400)
        changed, = self.change("skip", line_id=original["id"])
        self.assertEqual(Decimal(changed["remaining_purchase_quantity"]), 0)
        self.assertEqual(Decimal(changed["source_snapshot"]["packaging_issue_required_quantity"]), 125)
        self.assertEqual(coverage_rows(task_ids=[self.task.pk], purchase_scope="PACKAGING"), [])

    def test_adjust_uses_the_selected_bom_lines_saved_size_without_adding_catalog_options(self):
        other_bag = MaterialCatalog.objects.create(category_key="PACKAGING", template_key="BAG", name="其他测试袋")
        other_bag.allowed_units.create(scope="BASE", unit=self.unit)
        self.catalog = MaterialCatalog.objects.create(category_key="PACKAGING", template_key="BAG", name="测试 PE 袋")
        self.catalog.allowed_units.create(scope="BASE", unit=self.unit)
        old_size = self.catalog.attribute_values.create(scope="BASE", field_key="size", value="108*79")
        self.catalog.attribute_values.create(scope="BASE", field_key="color", value="白色")
        saved = build_material_snapshot(catalog=self.catalog, scope="BASE", processing_state="RAW",
                                       attributes={"size": "108*79"}, unit_id=self.unit.pk, required_fields=("size",))
        section = self.bom.sections.create(line_number=2, section_type=BomSectionType.ACCESSORY, title="包材类")
        bom_line = section.lines.create(line_number=1, part_name=self.catalog.name, category="包材", unit=self.unit.unit_name,
                                        specification="108*79", material_catalog=self.catalog,
                                        material_selection_snapshot=saved, raw_values={"units_per_box": "1"})
        self.catalog.attribute_values.create(scope="BASE", field_key="size", value="95*72")
        other_size = build_material_snapshot(catalog=self.catalog, scope="BASE", processing_state="RAW",
                                            attributes={"size": "95*72"}, unit_id=self.unit.pk, required_fields=("size",))
        section.lines.create(line_number=2, part_name=self.catalog.name, category="包材", unit=self.unit.unit_name,
                             specification="95*72", material_catalog=self.catalog, material_selection_snapshot=other_size,
                             raw_values={"units_per_box": "1"})
        old_size.delete()
        source, other_source = self.prepare_group()
        self.assertEqual(source["source_bom_line_id_snapshot"], str(bom_line.pk))
        change_line = {"line_id": source["id"], "required_quantity": "480"}
        self.change("add", size="108*79", required_quantity="480", expect=400)
        self.change("adjust", size="108*79", line_id=other_source["id"], required_quantity="10", expect=400)
        self.change("adjust", size="108*80", **change_line, expect=400)
        self.change("adjust", size="108*79", attributes={"size": "108*79", "color": "未登记颜色"},
                    **change_line, expect=400)
        self.change("adjust", size="108*79", **change_line, material_catalog_id=str(other_bag.pk),
                    catalog_version=other_bag.updated_at.isoformat(), expect=400)

        rows = self.change("adjust", size="108*79", keep_quantity="10", **change_line)
        unchanged, = [row for row in rows if row["id"] not in (source["id"], other_source["id"])]
        self.assertEqual(unchanged["source_snapshot"]["material_selection_snapshot"]["attributes"], {"size": "108*79"})
        mixed = {"size": "108*79", "color": "白色"}
        rows = self.change("adjust", size="108*79", attributes=mixed, line_id=source["id"], required_quantity="10")
        revised, = [row for row in rows if row["id"] not in (source["id"], other_source["id"], unchanged["id"])]
        first, second = self.confirm((unchanged, 480), (revised, 10))
        self.assertEqual(first.material_selection_snapshot["attributes"], {"size": "108*79"})
        self.assertEqual(second.material_selection_snapshot["attributes"], mixed)
        bom_line.refresh_from_db()
        self.assertEqual(bom_line.material_selection_snapshot, saved)
        self.assertFalse(self.catalog.attribute_values.filter(field_key="size", value="108*79").exists())
