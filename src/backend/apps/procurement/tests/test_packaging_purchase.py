from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.models import RoleActionGrant
from apps.audit.models import AuditLog
from apps.boms.models import BomLine, BomSection, BomSectionType, BomStatus
from apps.material_catalog.models import MaterialCatalog
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.production_tasks.models import ProductionTaskStatus

from .. import services
from ..external_supply import sync_external_supply
from ..tracking_selectors import coverage_rows
from ..models import PurchaseGroup, PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, Supplier, SupplierCategory, SupplierPurchaseSheet
from ..purchase_sheet_services import active_purchase_sheet_template_versions, recommended_purchase_sheet_template
from . import test_purchase_order_api as fixtures


PACKAGING = "/api/v1/packaging-purchase-groups/"


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class PackagingPurchaseTests(APITestCase):
    make_task = fixtures.PurchaseOrderApiTests.make_task
    make_product_line = fixtures.PurchaseOrderApiTests.make_product_line
    make_bom = fixtures.PurchaseOrderApiTests.make_bom
    get_source = fixtures.PurchaseOrderApiTests.get_source

    def setUp(self):
        fixtures.PurchaseOrderApiTests.setUp(self)
        self.supplier.supplier_categories = [SupplierCategory.PACKAGING]
        self.supplier.save(update_fields=["supplier_categories"])
        self.tasks = [self.make_task(f"PACK-{index}") for index in range(3)]
        for index, task in enumerate(self.tasks):
            product = self.make_product_line(task)
            bom, _ = self.make_bom(product, section_type=BomSectionType.ACCESSORY, budget_quantity="100")
            section = BomSection.objects.create(bom=bom, line_number=2, section_type=BomSectionType.ACCESSORY, title="包材类")
            for number, name in enumerate(["纸箱", "塑料袋", "外供包材"], 1):
                BomLine.objects.create(
                    section=section, line_number=number, part_name=name, category="包材", unit="PCS",
                    raw_values={"units_per_box": "1", "source_inventory_material_id": str(self.inventory_material.pk),
                                "purchase_required": number != 3},
                )
            if index < 2:
                task.followers.add(self.employee)

    def grant_packaging(self):
        self.user.user_permissions.clear()
        permission = Permission.objects.get(content_type__app_label="procurement", codename="manage_packagingpurchase")
        role = RoleProfile.objects.create(
            role_code="TEST-PACKAGING", display_name="测试跟单", auth_group=Group.objects.create(name="test-packaging"),
        )
        RoleActionGrant.objects.create(role=role, permission=permission, scope="FOLLOWED")
        role.auth_group.permissions.add(permission)
        EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=role, effective_from=timezone.now())

    def prepare(self):
        options = self.client.get(PACKAGING + "sources/")
        self.assertEqual(options.status_code, 200, options.data)
        sources = options.data["data"]
        self.assertEqual({row["production_task_id"] for row in sources}, {str(task.pk) for task in self.tasks[:2]})
        result = self.client.post(PACKAGING + "prepare/", {"sources": sources}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        return result.data["data"]

    def test_sources_read_purchase_groups_once_for_all_tasks(self):
        self.grant_packaging()
        for label, prepared in (("尚无需求", False), ("已有需求", True)):
            groups = {str(row["production_task_id"]): str(row["id"]) for row in self.prepare()} if prepared else {}
            with self.subTest(label), CaptureQueriesContext(connection) as queries:
                response = self.client.get(PACKAGING + "sources/")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual({row["production_task_id"]: row.get("existing_purchase_group_id") for row in response.data["data"]
                              if row.get("existing_purchase_group_id")}, groups)
            self.assertTrue(all(row["source_revision"] for row in response.data["data"]))
            tables = [query["sql"].split(" WHERE ")[0] for query in queries]
            self.assertEqual(sum('FROM "procurement_purchase_group"' in sql for sql in tables), 1)
            # 需求来源与合并去向各预取一次，不随任务数量增加。
            self.assertLessEqual(sum('FROM "procurement_purchase_group_bom_source"' in sql for sql in tables), 2)

    def test_sources_calculate_each_product_version_once(self):
        self.grant_packaging()
        with patch.object(services, "_purchase_source_revision", wraps=services._purchase_source_revision) as calculated:
            response = self.client.get(PACKAGING + "sources/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(calculated.call_count, len(response.data["data"]))
        self.assertEqual([row["source_revision"] for row in response.data["data"]],
                         [services.evaluate_purchase_source(task, bom_id=row["bom_id"], purchase_scope="PACKAGING")["source_revision"]
                          for row in response.data["data"] for task in self.tasks if str(task.pk) == row["production_task_id"]])

    @override_settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=False)
    def test_pending_task_packaging_uses_verified_bom_before_scheduling(self):
        self.grant_packaging()
        task = self.tasks[0]
        task.status = ProductionTaskStatus.PENDING_VALIDATION
        task.save(update_fields=["status"])
        with self.settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=True):
            rows = self.client.get(PACKAGING + "sources/").data["data"]
            self.assertNotIn(str(task.pk), [row["production_task_id"] for row in rows])
        self.assertEqual(len(self.prepare()), 2)
        self.assertTrue(PurchaseGroup.objects.filter(production_task=task, purchase_scope="PACKAGING").exists())

    def test_sources_and_writes_require_packaging_scope_and_followed_task(self):
        self.user.user_permissions.remove(Permission.objects.get(
            content_type__app_label="procurement", codename="manage_packagingpurchase",
        ))
        response = self.client.get(PACKAGING + "sources/")
        self.assertEqual(response.status_code, 403, response.data)
        ordinary = self.get_source(self.tasks[0])
        self.assertEqual(ordinary.status_code, 200, ordinary.data)
        self.assertEqual([line["part_name"] for line in ordinary.data["data"]["lines"]], ["采购测试物料"])
        standard = self.client.post("/api/v1/purchase-groups/", {
            "production_task_id": str(self.tasks[0].pk), "bom_id": ordinary.data["data"]["selected_bom_id"],
            "source_revision": ordinary.data["data"]["source_revision"],
        }, format="json")
        self.assertEqual(standard.status_code, 201, standard.data)
        self.grant_packaging()
        groups = self.prepare()
        self.assertEqual(len(groups), 2)
        for group in groups:
            self.assertEqual(len(group["progress"]["lines"]), 2)
        forbidden = self.client.post(PACKAGING + "prepare/", {"sources": [{
            "production_task_id": str(self.tasks[2].pk), "bom_id": str(self.tasks[2].boms.get().pk),
            "source_revision": "0" * 64,
        }]}, format="json")
        self.assertEqual(forbidden.status_code, 404, forbidden.data)
        self.assertEqual(self.get_source(self.tasks[0]).status_code, 403)
        self.assertEqual(self.client.get(PACKAGING + str(standard.data["data"]["id"]) + "/").status_code, 404)
        session = APIClient(enforce_csrf_checks=True)
        session.force_login(self.user)
        self.assertEqual(session.get(PACKAGING + "sources/").status_code, 200)
        self.assertEqual(session.post(PACKAGING + "prepare/", {"sources": []}, format="json").status_code, 403)

    def test_preparing_a_task_returns_the_versioned_page_and_reuses_existing_demands(self):
        self.grant_packaging()
        sources = self.client.get(PACKAGING + "sources/").data["data"]
        session = str(uuid4())
        first = self.client.post(PACKAGING + "prepare/", {"sources": sources[:1], "batch_session_id": session}, format="json")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertIn("ETag", first)
        first_id = first.data["data"][0]["id"]
        self.assertIsNone(first.data["data"][0]["batch_page"]["current_batch_number"])
        self.assertEqual(first.data["data"][0]["batch_page"]["next_batch_number"], 1)
        second = self.client.post(PACKAGING + "prepare/", {
            "sources": sources[1:], "group_ids": [first_id], "batch_session_id": session,
        }, format="json")
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(len(second.data["data"]), 2)
        ids = [group["id"] for group in second.data["data"]]
        page = self.client.get(PACKAGING + "batch-page/", {"group_ids": ids, "batch_session_id": session})
        self.assertEqual(second["ETag"], page["ETag"])
        self.assertEqual(second.data, page.data)
        current_sources = self.client.get(PACKAGING + "sources/").data["data"]
        expected_groups = {str(row["production_task_id"]): str(row["id"]) for row in second.data["data"]}
        self.assertEqual({row["production_task_id"]: row.get("existing_purchase_group_id") for row in current_sources},
                         expected_groups)
        unstarted = self.client.get(PACKAGING + "options/").data["data"]["unstarted_purchase_groups"]
        self.assertEqual({row["production_task_id"]: row["id"] for row in unstarted}, expected_groups)
        with CaptureQueriesContext(connection) as queries:
            repeated = self.client.post(PACKAGING + "prepare/", {
                "sources": current_sources, "batch_session_id": session,
            }, format="json")
        self.assertEqual(repeated.status_code, 200, repeated.data)
        self.assertEqual(repeated.data, page.data)
        self.assertFalse(any("FOR UPDATE" in query["sql"] for query in queries))
        initial_groups = PurchaseGroup.objects.count()
        forbidden = self.client.post(PACKAGING + "prepare/", {
            "sources": sources[:1], "group_ids": [str(uuid4())], "batch_session_id": session,
        }, format="json")
        self.assertEqual(forbidden.status_code, 404, forbidden.data)
        self.assertEqual(PurchaseGroup.objects.count(), initial_groups)

    def test_empty_packaging_sources_can_be_prepared_and_reused_but_require_a_current_confirmed_bom(self):
        self.grant_packaging()
        task = self.tasks[0]
        old_bom = task.boms.get()
        old_bom.sections.get(title="包材类").delete()
        second = self.make_product_line(task, line_number=2, quantity=800)
        second_bom, _ = self.make_bom(second, status=BomStatus.PENDING_CONFIRMATION, empty=True)

        def sources():
            return [row for row in self.client.get(PACKAGING + "sources/").data["data"]
                    if row["production_task_id"] == str(task.pk)]

        def prepare():
            response = self.client.post(PACKAGING + "prepare/", {
                "sources": sources(), "batch_session_id": str(uuid4()),
            }, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            return response.data["data"]

        self.assertEqual([row["bom_id"] for row in sources()], [str(old_bom.pk)])
        first, = prepare()
        self.assertEqual(first["progress"]["lines"], [])
        self.assertEqual(first["progress"]["status"], "PENDING")
        self.assertEqual(first["products"][0]["product_line_id"], str(old_bom.product_line_id))
        self.assertIn(first["id"], [row["id"] for row in
            self.client.get(PACKAGING + "options/").data["data"]["unstarted_purchase_groups"]])

        second_bom.status = BomStatus.VERIFIED
        second_bom.order_quantity = 999
        second_bom.save()
        self.assertEqual([row["bom_id"] for row in sources()], [str(old_bom.pk)])
        unavailable = self.client.get(PACKAGING + "sources/").data["unavailable_products"]
        self.assertTrue(any(item["product_line_number"] == 2 and str(item["production_task_id"]) == str(task.pk)
                            and "数量" in item["reason"] for item in unavailable))
        second_bom.order_quantity = second.quantity
        second_bom.save()
        third = self.make_product_line(task, line_number=3, quantity=500)
        third_bom, _ = self.make_bom(third, empty=True)
        self.assertCountEqual([row["bom_id"] for row in sources()], [str(b.pk) for b in (old_bom, second_bom, third_bom)])
        appended, = prepare()
        self.assertEqual((appended["id"], appended["group_number"]), (first["id"], first["group_number"]))
        self.assertCountEqual([row["product_line_id"] for row in appended["products"]],
                              [str(old_bom.product_line_id), str(second.pk), str(third.pk)])
        self.assertEqual(appended["progress"]["lines"], [])
        self.assertEqual(appended["progress"]["status"], "PENDING")
        self.assertEqual([row["existing_purchase_group_id"] for row in sources()], [first["id"]] * 3)
        self.assertEqual(prepare(), [appended])
        group = PurchaseGroup.objects.get(production_task=task, purchase_scope="PACKAGING")
        self.assertEqual(group.bom_sources.count(), 3)

    def test_multi_product_group_sums_individual_cartons_and_retains_sources_on_external_supply(self):
        self.grant_packaging()
        task = self.tasks[0]
        second = self.make_product_line(task, line_number=2, quantity=800)
        bom, _ = self.make_bom(second, empty=True)
        section = BomSection.objects.create(bom=bom, line_number=2, section_type=BomSectionType.ACCESSORY, title="包材类")
        BomLine.objects.create(section=section, line_number=1, part_name="纸箱", category="包材", unit="PCS",
                               raw_values={"units_per_box": "1", "source_inventory_material_id": str(self.inventory_material.pk)})
        sources = [row for row in self.client.get(PACKAGING + "sources/").data["data"]
                   if row["production_task_id"] == str(task.pk)]
        response = self.client.post(PACKAGING + "prepare/", {"sources": sources}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        group, = response.data["data"]
        cartons = [line for line in group["progress"]["lines"] if line["source_snapshot"]["part_name_snapshot"] == "纸箱"]
        original, = cartons
        contributions = original["source_snapshot"]["source_contributions"]
        self.assertEqual({r["product_line_id"] for r in contributions}, {str(item.pk) for item in task.products.all()})
        self.assertEqual(Decimal(original["required_quantity"]), sum(Decimal(r["required_quantity"]) for r in contributions))
        self.assertTrue(original["packaging_material_key"])
        first = next(r for r in contributions if r["product_line_id"] != str(second.pk))
        line = BomLine.objects.select_related("section__bom").get(pk=first["bom_line_id"])
        line.raw_values = {**line.raw_values, "purchase_required": False}
        line.save()
        sync_external_supply(line.section.bom, [line], actor_employee=self.employee, request=None)
        updated = self.client.get(PACKAGING + group["id"] + "/").data["data"]["progress"]
        self.assertNotIn(original["id"], updated["external_supply_line_ids"])
        second_carton = next(row for row in updated["lines"] if row["id"] == original["id"])
        self.assertEqual(Decimal(second_carton["required_quantity"]), second.quantity)

        catalog = MaterialCatalog.objects.create(category_key="PACKAGING", template_key="CARTON", name="分产品实际纸箱")
        catalog.attribute_values.create(scope="BASE", field_key="size", value="45x35x20")
        catalog.allowed_units.create(scope="BASE", unit=self.inventory_material.unit)
        query = {"group_ids": [group["id"]], "batch_session_id": str(uuid4())}
        page = self.client.get(PACKAGING + "batch-page/", query)
        changed = self.client.post(PACKAGING + "requirements/", {
            **query, "group_id": group["id"], "product_line_id": str(second.pk), "line_id": second_carton["id"],
            "operation": "adjust", "keep_quantity": "20", "material_catalog_id": str(catalog.pk),
            "catalog_version": catalog.updated_at.isoformat(), "attributes": {"size": "45x35x20"},
            "unit_id": str(self.inventory_material.unit_id), "units_per_box": "10",
        }, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(changed.status_code, 200, changed.data)
        tracked = {row["material_name"]: row for row in coverage_rows(task_ids=[task.pk], purchase_scope="PACKAGING")
                   if row["product_line_id"] == str(second.pk)}
        self.assertEqual({name: Decimal(row["required_quantity"]) for name, row in tracked.items()},
                         {"纸箱": 20, catalog.name: 78})
        self.assertTrue(all(row["source_reliable"] for row in tracked.values()), tracked)
        self.assertEqual(tracked[catalog.name]["specification"], "45x35x20")
        skipped = self.client.post(PACKAGING + "requirements/", {
            **query, "group_id": group["id"], "product_line_id": str(second.pk), "line_id": second_carton["id"],
            "operation": "skip",
        }, format="json", HTTP_IF_MATCH=changed["ETag"])
        self.assertEqual(skipped.status_code, 200, skipped.data)
        self.assertEqual([row["material_name"] for row in coverage_rows(task_ids=[task.pk], purchase_scope="PACKAGING")
                          if row["product_line_id"] == str(second.pk)], [catalog.name])

    def test_only_unused_legacy_merged_packaging_can_be_split_back_into_product_sources(self):
        self.grant_packaging()
        task = self.tasks[0]
        product = self.make_product_line(task, line_number=2, quantity=800)
        bom, _ = self.make_bom(product, empty=True)
        section = BomSection.objects.create(bom=bom, line_number=2, title="包材类", section_type=BomSectionType.ACCESSORY)
        for number, name in enumerate(["纸箱", "塑料袋"], 1):
            BomLine.objects.create(section=section, line_number=number, part_name=name, category="包材", unit="PCS",
                raw_values={"units_per_box": "1", "source_inventory_material_id": str(self.inventory_material.pk)})
        sources = [row for row in self.client.get(PACKAGING + "sources/").data["data"] if row["production_task_id"] == str(task.pk)]
        page = self.client.post(PACKAGING + "prepare/", {"sources": sources, "batch_session_id": str(uuid4())}, format="json")
        self.assertEqual(page.status_code, 200, page.data)
        group = PurchaseGroup.objects.get(pk=page.data["data"][0]["id"])
        legacy = {name: group.lines.get(source_snapshot__part_name_snapshot=name) for name in ("纸箱", "塑料袋")}
        query = {"group_ids": [str(group.pk)], "batch_session_id": str(uuid4())}
        page = self.client.get(PACKAGING + "batch-page/", query)
        saved = self.client.post(PACKAGING + "save-page/", {**query, "batch": {
            "batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": [{
                "purchase_group_line_id": str(legacy["纸箱"].pk), "actual_purchase_quantity": "1", "unit_price": "2",
                "supplier_id": str(self.supplier.pk), "delivery_date": timezone.localdate().isoformat(),
            }],
        }}, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(saved.status_code, 200, saved.data)
        can_expand = {line["id"] for line in saved.data["data"][0]["progress"]["lines"] if line.get("can_separate_packaging")}
        self.assertEqual(can_expand, {str(legacy["塑料袋"].pk)})
        for name, expected in [("纸箱", 409), ("塑料袋", 200)]:
            source = legacy[name]
            result = self.client.post(PACKAGING + "requirements/", {**query, "group_id": str(group.pk),
                "line_id": str(source.pk), "product_line_id": str(source.product_line_id_snapshot), "operation": "separate"},
                format="json", HTTP_IF_MATCH=saved["ETag"])
            self.assertEqual(result.status_code, expected, result.data)
        bags = group.lines.filter(source_snapshot__part_name_snapshot="塑料袋")
        self.assertEqual(set(bags.values_list("product_line_id_snapshot", "required_quantity")), set(task.products.values_list("pk", "quantity")))
        self.assertEqual(PurchaseOrderLine.objects.get().purchase_group_line_id, legacy["纸箱"].pk)
        carton = legacy["纸箱"]
        closed = self.client.post(PACKAGING + "requirements/", {**query, "group_id": str(group.pk),
            "line_id": str(carton.pk), "product_line_id": str(carton.product_line_id_snapshot), "operation": "skip"},
            format="json", HTTP_IF_MATCH=result["ETag"])
        self.assertEqual(closed.status_code, 200, closed.data)
        row = next(r for r in closed.data["data"][0]["progress"]["lines"] if r["id"] == str(carton.pk))
        self.assertEqual((row["planned_purchase_quantity"], row["remaining_purchase_quantity"]), ("1.0000", "0.0000"))

    @override_settings(FILE_VIRUS_SCAN_ENABLED=False)
    def test_print_attachments_follow_actual_lines_and_rollback_with_purchase(self):
        from apps.files.models import BusinessFile
        from ..models import PackagingPrintAttachment

        media = Path(self.enterContext(TemporaryDirectory(prefix="packaging-print-test-")))
        self.enterContext(override_settings(MEDIA_ROOT=media))
        self.grant_packaging()
        group = self.prepare()[0]
        query = {"group_ids": [group["id"]], "batch_session_id": str(uuid4())}
        page = self.client.get(PACKAGING + "batch-page/", query)
        line_id = group["progress"]["lines"][0]["id"]
        row = {"purchase_group_line_id": line_id, "actual_purchase_quantity": "3", "unit_price": "1",
               "supplier_id": str(self.supplier.pk), "delivery_date": timezone.localdate().isoformat()}
        batch = {"batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": [row]}

        def save(pdf):
            return self.client.post(PACKAGING + "save-page/", {
                "payload": json.dumps({**query, "batch": batch}),
                "print_" + line_id: [SimpleUploadedFile("mark.png", b"\x89PNG\r\n\x1a\n sample"),
                                     SimpleUploadedFile("print.pdf", pdf)],
            }, format="multipart", HTTP_IF_MATCH=page["ETag"])

        self.assertEqual(save(b"wrong signature").status_code, 400)
        self.assertFalse(PackagingPrintAttachment.objects.exists())
        self.assertFalse(BusinessFile.objects.filter(storage_key__startswith="procurement/packaging-print/").exists())
        self.assertFalse(any(path.is_file() for path in media.rglob("*")))
        self.assertFalse(PurchaseOrder.objects.filter(batch_session_id=query["batch_session_id"]).exists())
        saved = save(b"%PDF-1.5 sample")
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(save(b"%PDF-1.5 sample").status_code, 200)
        self.assertEqual(save(b"%PDF-1.5 changed").status_code, 409)
        self.assertEqual(PackagingPrintAttachment.objects.count(), 2)
        files_on_disk = {path.relative_to(media).as_posix() for path in media.rglob("*") if path.is_file()}
        self.assertSetEqual(files_on_disk, set(PackagingPrintAttachment.objects.values_list("business_file__storage_key", flat=True)))
        actual = PurchaseOrderLine.objects.get(purchase_order__batch_session_id=query["batch_session_id"])
        resumed = self.client.get(PACKAGING + "batch-page/", query).data["data"][0]
        files = resumed["batches"][0]["print_files"]
        self.assertEqual({f["purchase_line_id"] for f in files}, {str(actual.pk)})
        self.assertEqual({f["original_name"] for f in files}, {"mark.png", "print.pdf"})
        url = PACKAGING + "print-files/" + files[0]["id"] + "/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(b"".join(response.streaming_content))
        confirmed = self.client.post(PACKAGING + "confirm-page/", query, format="json", HTTP_IF_MATCH=saved["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data["data"][0]["batches"][0]["print_files"], files)
        sheets = self.client.get("/api/v1/supplier-purchase-sheets/", {
            "purchase_scope": "PACKAGING", "batch_session_id": query["batch_session_id"],
        })
        self.assertEqual(sheets.status_code, 200, sheets.data)
        self.assertEqual(sheets.json()["data"][0]["print_files"], files)
        warehouse_url = "/api/v1/material-inventory/print-files/" + files[0]["id"] + "/"
        self.assertEqual(self.client.get(warehouse_url).status_code, 403)
        actual.purchase_order.production_task.followers.remove(self.employee)
        self.assertEqual(self.client.get(url).status_code, 404)

    @override_settings(FILE_VIRUS_SCAN_ENABLED=False)
    def test_attachment_failure_across_lines_and_deletion_release_only_owned_files(self):
        from apps.files.models import BusinessFile
        from ..models import PackagingPrintAttachment

        media = Path(self.enterContext(TemporaryDirectory(prefix="packaging-print-test-")))
        self.enterContext(override_settings(MEDIA_ROOT=media))
        self.grant_packaging()
        group = self.prepare()[0]
        query = {"group_ids": [group["id"]], "batch_session_id": str(uuid4())}
        page = self.client.get(PACKAGING + "batch-page/", query)
        first, second = [line["id"] for line in group["progress"]["lines"]][:2]
        batch = {"batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk),
            "lines": [{"purchase_group_line_id": pk, "actual_purchase_quantity": "2", "unit_price": "1",
                "supplier_id": str(self.supplier.pk), "delivery_date": timezone.localdate().isoformat()} for pk in (first, second)]}

        def save(pdf):
            return self.client.post(PACKAGING + "save-page/", {
                "payload": json.dumps({**query, "batch": batch}),
                "print_" + first: SimpleUploadedFile("mark.png", b"\x89PNG\r\n\x1a\n sample"),
                "print_" + second: SimpleUploadedFile("design.pdf", pdf),
            }, format="multipart", HTTP_IF_MATCH=page["ETag"])

        (media / "existing.pdf").write_bytes(b"%PDF existing")
        existing = BusinessFile.objects.create(storage_key="existing.pdf", original_name="existing.pdf", size_bytes=13,
            content_type="application/pdf", scan_status="CLEAN")
        self.assertEqual(save(b"invalid second file").status_code, 400)
        self.assertFalse(PurchaseOrder.objects.filter(batch_session_id=query["batch_session_id"]).exists())
        self.assertEqual([p.name for p in media.rglob("*") if p.is_file()], ["existing.pdf"])
        saved = save(b"%PDF-1.4 shared")
        self.assertEqual(saved.status_code, 200, saved.data)
        shared, owned = [PackagingPrintAttachment.objects.select_related("business_file", "purchase_line").get(
            purchase_line__purchase_group_line_id=pk) for pk in (first, second)]
        BomLine.objects.first().images.create(position=1, business_file=shared.business_file)
        with self.captureOnCommitCallbacks(execute=True):
            PurchaseOrderLine.objects.filter(pk__in=[owned.purchase_line_id, shared.purchase_line_id]).delete()
        self.assertFalse(PackagingPrintAttachment.objects.exists())
        self.assertFalse(BusinessFile.objects.filter(pk=owned.business_file_id).exists())
        self.assertFalse((media / owned.business_file.storage_key).exists())
        for file in (shared.business_file, existing):
            self.assertTrue(BusinessFile.objects.filter(pk=file.pk).exists())
            self.assertTrue((media / file.storage_key).is_file())

    def test_cross_task_drafts_resume_and_confirm_atomically(self):
        self.grant_packaging()
        groups = self.prepare()
        query = {"group_ids": [group["id"] for group in groups], "batch_session_id": str(uuid4())}
        page = self.client.get(PACKAGING + "batch-page/", query)
        self.assertEqual(page.status_code, 200, page.data)
        lines = [{
            "purchase_group_line_id": group["progress"]["lines"][0]["id"],
            "actual_purchase_quantity": quantity, "unit_price": "2", "supplier_id": str(self.supplier.pk),
            "delivery_date": (timezone.localdate() + timedelta(days=10)).isoformat(),
        } for group, quantity in zip(groups, ["500", "800"])]
        lines.append({"purchase_group_line_id": groups[0]["progress"]["lines"][1]["id"],
                      "actual_purchase_quantity": "100", "unit_price": "0"})
        batch = {"batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": lines}
        saved = self.client.post(PACKAGING + "save-page/", {**query, "batch": batch}, format="json",
                                 HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(PurchaseOrder.objects.filter(status=PurchaseOrderStatus.DRAFT).count(), 2)
        options = self.client.get(PACKAGING + "options/").data["data"]
        self.assertEqual(options["unstarted_purchase_groups"], [])
        self.assertEqual({row["id"] for row in options["partially_filled_purchase_groups"]}, set(query["group_ids"]))
        self.assertFalse(SupplierPurchaseSheet.objects.exists())
        resumed = self.client.get(PACKAGING + "batch-page/", query)
        self.assertEqual(resumed["ETag"], saved["ETag"])
        self.assertEqual(sum(len(row["batch_page"]["draft_orders"]) for row in resumed.data["data"]), 2)
        reopened = self.client.get(PACKAGING + "batch-page/", {"batch_session_id": query["batch_session_id"]})
        self.assertEqual(reopened["ETag"], resumed["ETag"])
        stale = self.client.post(PACKAGING + "confirm-page/", query, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(stale.status_code, 412, stale.data)
        self.assertEqual(PurchaseOrder.objects.filter(status=PurchaseOrderStatus.DRAFT).count(), 2)
        last = PurchaseOrder.objects.order_by("purchase_group_id").last()
        last_lines = PurchaseOrderLine.objects.filter(purchase_order=last)
        delivery_date = last_lines.get().delivery_date
        last_lines.update(delivery_date=None)
        failed = self.client.post(PACKAGING + "confirm-page/", query, format="json", HTTP_IF_MATCH=resumed["ETag"])
        self.assertEqual(failed.status_code, 400, failed.data)
        self.assertIn(last.production_task_number_snapshot, str(failed.data))
        self.assertEqual(PurchaseOrder.objects.filter(status=PurchaseOrderStatus.DRAFT).count(), 2)
        self.assertFalse(SupplierPurchaseSheet.objects.exists())
        last_lines.update(delivery_date=delivery_date)
        confirmed = self.client.post(PACKAGING + "confirm-page/", query, format="json", HTTP_IF_MATCH=resumed["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(PurchaseOrder.objects.filter(status=PurchaseOrderStatus.PURCHASING).count(), 2)
        for group, quantity in zip(groups, [500, 800]):
            order = PurchaseOrder.objects.get(purchase_group_id=group["id"])
            self.assertEqual(order.lines.get().actual_purchase_quantity, quantity)
            sheet = order.supplier_purchase_sheets.get()
            self.assertEqual(sheet.status, "PUBLISHED")
            self.assertEqual(sheet.published_by_employee_id, self.employee.pk)
            self.assertIsNotNone(sheet.published_at)
        replay = self.client.post(PACKAGING + "confirm-page/", query, format="json", HTTP_IF_MATCH=resumed["ETag"])
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(AuditLog.objects.filter(object_type="SUPPLIER_PURCHASE_SHEET", action="PUBLISHED").count(), 2)
        sheets = self.client.get("/api/v1/supplier-purchase-sheets/", {
            "purchase_scope": "PACKAGING", "batch_session_id": query["batch_session_id"],
        })
        self.assertEqual(sheets.status_code, 200, sheets.data)
        self.assertEqual(len(sheets.data["data"]), 2)
        self.assertTrue(all(row["purchase_scope"] == "PACKAGING" for row in sheets.data["data"]))

    def test_publish_failure_rolls_back_and_manual_contract_can_be_published_later(self):
        self.grant_packaging()
        group = self.prepare()[0]
        query = {"group_ids": [group["id"]], "batch_session_id": str(uuid4())}
        page = self.client.get(PACKAGING + "batch-page/", query)
        line = {"purchase_group_line_id": group["progress"]["lines"][0]["id"], "actual_purchase_quantity": "1",
                "unit_price": "2", "supplier_id": str(self.supplier.pk), "delivery_date": timezone.localdate().isoformat()}
        batch = {"batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": [line]}
        payload = {**query, "batch": batch}
        versions = active_purchase_sheet_template_versions()
        template = recommended_purchase_sheet_template(versions, self.supplier.supplier_categories) or versions[0]
        original = template.content_config
        template.content_config = {**original, "buyer": {"name": ""}}
        template.save(update_fields=["content_config"])
        failed = self.client.post(PACKAGING + "confirm-page/", payload, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(failed.status_code, 400, failed.data)
        self.assertIn("甲方", str(failed.data))
        self.assertFalse(PurchaseOrder.objects.filter(batch_session_id=query["batch_session_id"]).exists())
        self.assertFalse(SupplierPurchaseSheet.objects.exists())

        template.content_config = original
        template.save(update_fields=["content_config"])
        manual = self.client.post(PACKAGING + "confirm-page/", {**payload, "publish_sheets": False},
                                  format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(manual.status_code, 200, manual.data)
        order = PurchaseOrder.objects.get(batch_session_id=query["batch_session_id"])
        sheet = order.supplier_purchase_sheets.get()
        self.assertEqual(order.status, PurchaseOrderStatus.SUBMITTED)
        self.assertEqual(sheet.status, "DRAFT")
        retry = self.client.post(PACKAGING + "confirm-page/", payload, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(retry.status_code, 200, retry.data)
        sheet.refresh_from_db()
        self.assertEqual(sheet.status, "DRAFT")
        published = self.client.post("/api/v1/supplier-purchase-sheets/batch-publish/?purchase_scope=PACKAGING",
                                     {"ids": [str(sheet.pk)]}, format="json")
        self.assertEqual(published.status_code, 200, published.data)
        order.refresh_from_db()
        sheet.refresh_from_db()
        self.assertEqual(sheet.status, "PUBLISHED")
        self.assertEqual(order.status, PurchaseOrderStatus.PURCHASING)

    def test_packaging_supplier_options_and_writes_exclude_other_categories(self):
        other = Supplier.objects.create(
            supplier_number="GYS99001", supplier_name="普通五金供应商",
            supplier_type=self.supplier.supplier_type, supplier_categories=[SupplierCategory.HARDWARE],
        )
        self.grant_packaging()
        options = self.client.get(PACKAGING + "options/")
        self.assertEqual(options.status_code, 200, options.data)
        suppliers = options.data["data"]["suppliers"]
        self.assertIn(str(self.supplier.pk), {item["id"] for item in suppliers})
        self.assertTrue(all(SupplierCategory.PACKAGING in item["supplier_categories"] for item in suppliers))

        group = self.prepare()[0]
        query = {"group_ids": [group["id"]], "batch_session_id": str(uuid4())}
        page = self.client.get(PACKAGING + "batch-page/", query)
        batch = {"batch_type": "NORMAL", "request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": [{
            "purchase_group_line_id": group["progress"]["lines"][0]["id"],
            "actual_purchase_quantity": "1", "unit_price": "2", "supplier_id": str(other.pk),
            "delivery_date": timezone.localdate().isoformat(),
        }]}
        result = self.client.post(PACKAGING + "save-page/", {**query, "batch": batch}, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(result.status_code, 400, result.data)
        self.assertIn("包材类供应商", str(result.data))
        self.assertFalse(PurchaseOrder.objects.exists())
