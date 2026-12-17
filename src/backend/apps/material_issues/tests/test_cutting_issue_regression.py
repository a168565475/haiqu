from apps.workshop_config.tests.factories import production_employee
import uuid
from decimal import Decimal

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.inventory.models import MaterialStockBalance, MaterialStockMovement, PublicStockBalance, PublicStockMovement
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.production_scheduling.tests.test_production_scheduling_api import ensure_schedule_test_references
from apps.reference_data.models import ProductCategory, ProductionUnit
from apps.workshop_config.models import Craft, Workshop

from ..models import MaterialIssue, OrderMaterialRequirement
from . import test_material_issue_api as ordinary_fixture
from . import test_public_issue_services as public_fixture


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class CuttingIssueRegressionTests(APITestCase):
    def setUp(self):
        ensure_schedule_test_references()
        ordinary_fixture.MaterialIssueApiTests.setUp(self)
        meters, _ = ProductionUnit.objects.get_or_create(unit_name="米", defaults={"unit_code": "CUTTING-M"})
        self.raw_material.category = ProductCategory.objects.get(category_name="面料", item_type="MATERIAL")
        self.raw_material.material_name = "裁剪测试布料"
        self.raw_material.unit = meters
        self.raw_material.save(update_fields=["category", "material_name", "unit"])
        self.stock = MaterialStockBalance.objects.get(raw_material=self.raw_material)
        self.stock.unit = meters
        self.stock.save(update_fields=["unit"])
        self.bom_line.section.section_type = "FABRIC"
        self.bom_line.section.title = "面料类"
        self.bom_line.section.save(update_fields=["section_type", "title"])
        self.bom_line.category = "面料"
        self.bom_line.part_name = "裁剪测试布料"
        self.bom_line.material = "涤纶"
        self.bom_line.specification = "600D"
        self.bom_line.unit = "米"
        self.bom_line.total_purchase_quantity = "500"
        self.bom_line.save()
        self.workshop = Workshop.objects.get(name="车缝车间")
        self.recipient = production_employee(
            workshop=self.workshop, position="领料员", name="裁剪测试领料员", is_supervisor=False, status="ACTIVE",
        )
        craft = Craft.objects.create(
            craft_type="INTERNAL", name="裁剪测试工艺", workshop=self.workshop, plan_category="CUTTING",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=craft, craft_type_snapshot="INTERNAL",
            craft_name_snapshot=craft.name, plan_category="CUTTING",
        )
        response = self.client.get("/api/v1/material-issues/requirements/", {
            "production_task_id": str(self.task.pk), "product_line_id": str(self.product_line.pk),
            "workshop_id": str(self.workshop.pk), "plan_category": "CUTTING",
        })
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["blockers"], [])
        self.requirement_id = response.data["data"]["items"][0]["requirement_id"]

    def payload(self, quantity="12.5000"):
        return {
            "client_request_id": str(uuid.uuid4()), "schedule_product_id": str(self.schedule_product.pk),
            "plan_category": "CUTTING", "production_task_id": str(self.task.pk),
            "product_line_id": str(self.product_line.pk), "workshop_id": str(self.workshop.pk),
            "recipient_workshop_employee_id": str(self.recipient.pk), "issue_at": timezone.now().isoformat(),
            "lines": [{"requirement_id": self.requirement_id, "requested_quantity": quantity}],
        }

    def assert_fabric_line(self, response, quantity):
        line = response.data["data"]["lines"][0]
        self.assertEqual(response.data["data"]["stock_mode"], "PUBLIC_V2")
        self.assertEqual((line["section_code"], line["unit"]), ("FABRIC", "米"))
        self.assertEqual(Decimal(line["requested_quantity"]), Decimal(quantity))
        self.assertEqual(line["bom_attributes"], [
            {"key": "specification", "label": "规格", "value": "600D"},
            {"key": "material", "label": "材质", "value": "涤纶"},
        ])
        self.assertEqual(OrderMaterialRequirement.objects.get(pk=self.requirement_id).measurement_kind, "OTHER")
        for key in ("pieces_per_bar", "public_identity", "public_bom_snapshot"):
            self.assertNotIn(key, line["conversion_snapshot"])

    def assert_stock_unchanged(self):
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, Decimal("600"))
        self.assertFalse(MaterialStockMovement.objects.exists())
        self.assertFalse(PublicStockMovement.objects.exists())

    def test_create_cutting_fabric_with_session_csrf_preserves_attributes_without_deducting_stock(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        payload = self.payload()
        denied = client.post("/api/v1/material-issues/", payload, format="json")
        self.assertEqual(denied.status_code, 403, denied.data)
        self.assertFalse(MaterialIssue.objects.exists())
        client.get("/api/auth/me/")
        created = client.post("/api/v1/material-issues/", payload, format="json",
                              HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(created.status_code, 201, created.data)
        self.assert_fabric_line(created, "12.5")
        self.assert_stock_unchanged()
        retried = client.post("/api/v1/material-issues/", payload, format="json",
                              HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(retried.status_code, 201, retried.data)
        self.assertEqual(retried.data["data"]["id"], created.data["data"]["id"])
        self.assertEqual(MaterialIssue.objects.count(), 1)

    def test_edit_cutting_fabric_preserves_attributes_and_rejects_stale_version(self):
        payload = self.payload()
        payload["lines"] = []
        created = self.client.post("/api/v1/material-issues/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        path = f"/api/v1/material-issues/{created.data['data']['id']}/"
        changes = {"lines": self.payload("18.7500")["lines"]}
        missing_version = self.client.patch(path, changes, format="json")
        self.assertEqual(missing_version.status_code, 428, missing_version.data)
        edited = self.client.patch(path, changes, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assert_fabric_line(edited, "18.75")
        stale = self.client.patch(path, {"lines": self.payload("20")["lines"]},
                                  format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(stale.status_code, 412, stale.data)
        invalid = self.client.patch(path, {"lines": self.payload("0")["lines"]},
                                    format="json", HTTP_IF_MATCH=edited["ETag"])
        self.assertEqual(invalid.status_code, 400, invalid.data)
        detail = self.client.get(path)
        self.assert_fabric_line(detail, "18.75")
        self.assert_stock_unchanged()
        submitted = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=edited["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertEqual(submitted.data["data"]["status"], "PENDING_REVIEW")
        self.assert_stock_unchanged()

    def test_zero_fabric_remains_selectable_but_cannot_be_issued(self):
        created = self.client.post("/api/v1/material-issues/", self.payload("3"), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        issue_id = created.data["data"]["id"]
        query = {
            "production_task_id": self.task.pk, "product_line_id": self.product_line.pk,
            "workshop_id": self.workshop.pk, "plan_category": "CUTTING",
        }
        url = "/api/v1/material-issues/requirements/"
        MaterialStockBalance.objects.filter(pk=self.stock.pk).update(quantity=3)
        positive = self.client.get(url, query)
        self.assertEqual(Decimal(positive.data["data"]["items"][0]["max_issue_quantity"]), 3)
        MaterialStockBalance.objects.filter(pk=self.stock.pk).update(quantity=0)
        candidate = self.client.get(url, query).data["data"]["items"][0]
        self.assertEqual(candidate["requirement_id"], self.requirement_id)
        self.assertEqual(Decimal(candidate["max_issue_quantity"]), 0)
        self.assertGreater(Decimal(candidate["required_quantity"]), 0)
        blocked = self.client.post(f"/api/v1/material-issues/{issue_id}/submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(blocked.status_code, 400, blocked.data)
        self.assertEqual(MaterialIssue.objects.get(pk=issue_id).status, "DRAFT")
        existing = self.client.get(url, {**query, "issue_id": issue_id})
        self.assertEqual(existing.data["data"]["items"][0]["requirement_id"], self.requirement_id)
        self.assert_fabric_line(self.client.get(f"/api/v1/material-issues/{issue_id}/"), "3")

    def test_external_fabric_is_hidden_from_candidates_but_saved_detail_remains(self):
        created = self.client.post("/api/v1/material-issues/", self.payload("3"), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        issue_id = created.data["data"]["id"]
        self.bom_line.raw_values = {**self.bom_line.raw_values, "purchase_required": False}
        self.bom_line.save(update_fields=["raw_values"])
        url = "/api/v1/material-issues/requirements/"
        query = {"production_task_id": self.task.pk, "product_line_id": self.product_line.pk,
                 "workshop_id": self.workshop.pk, "plan_category": "CUTTING"}
        candidates = self.client.get(url, query)
        self.assertEqual(candidates.status_code, 200, candidates.data)
        self.assertEqual(candidates.data["data"]["items"], [])
        existing = self.client.get(url, {**query, "issue_id": issue_id})
        self.assertEqual(existing.status_code, 200, existing.data)
        self.assertEqual(existing.data["data"]["items"][0]["requirement_id"], self.requirement_id)
        self.assert_fabric_line(self.client.get(f"/api/v1/material-issues/{issue_id}/"), "3")
        self.assert_stock_unchanged()


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class PublicPipeIssueRegressionTests(public_fixture.PublicIssueFixture, APITestCase):
    def setUp(self):
        ensure_schedule_test_references()
        # 旧夹具通过采购批次准备管材；实际业务断言仍使用完整公共库存模式。
        with override_settings(PUBLIC_STOCK_FLOW_ENABLED=False):
            super().setUp()

    test_pipe_create_submit_preview_confirm_uses_public_balance_and_freezes_actuals = (
        public_fixture.PublicIssueServiceTests.test_pipe_create_submit_preview_confirm_uses_public_balance_and_freezes_actuals
    )
    test_pipe_must_be_whole_bar_and_multiple_components_share_one_stock_pool = (
        public_fixture.PublicIssueServiceTests.test_pipe_must_be_whole_bar_and_multiple_components_share_one_stock_pool
    )

    def test_two_colors_share_one_metal_issue_and_one_physical_deduction(self):
        product = type(self.product_line).objects.get(pk=self.product_line.pk)
        product.pk, product.line_number, product.color_name_snapshot = None, 2, "蓝色"
        product.save()
        bom = type(self.bom).objects.get(pk=self.bom.pk)
        bom.pk, bom.product_line, bom.bom_number = None, product, "BLUE-METAL-BOM"
        bom.save()
        section = type(self.bom_line.section).objects.get(pk=self.bom_line.section_id)
        section.pk, section.bom = None, bom
        section.save()
        line = type(self.bom_line).objects.get(pk=self.bom_line.pk)
        line.pk, line.section, line.component_identity = None, section, uuid.uuid4()
        line.save()
        plan = type(self.schedule_product).objects.get(pk=self.schedule_product.pk)
        plan.pk, plan.product_line, plan.line_number = None, product, 2
        plan.source_quantity_snapshot = plan.planned_quantity = product.quantity
        plan.save()
        craft = self.schedule_product.crafts.get(plan_category="METAL")
        craft.pk, craft.schedule_product = None, plan
        craft.save()
        unscheduled = type(product).objects.get(pk=product.pk)
        unscheduled.pk, unscheduled.line_number, unscheduled.color_name_snapshot = None, 3, "绿色"
        unscheduled.save()

        self.credit(self.pipe_identity, self.zone, 400)
        url = "/api/v1/material-issues/"
        scope = {"production_task_id": str(self.task.pk), "workshop_id": str(self.workshop.pk), "issue_scope": "TASK_METAL"}
        options = self.client.get(url + "requirements/", scope)
        self.assertEqual(options.status_code, 200, options.data)
        products = options.data["data"]["products"]
        self.assertEqual([p["id"] for p in products], [str(self.product_line.pk), str(product.pk)])
        self.assertEqual(products[1]["color"], "蓝色")
        self.assertEqual(products[1]["quantity"], str(product.quantity))
        self.assertEqual(products[1]["unit"], product.unit_name)
        self.assertIn("image_file_id", products[1])
        rows = options.data["data"]["items"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(Decimal(row["max_issue_quantity"]), 410 * 6)
        first_demand = Decimal(row["required_quantity"]) / 2
        bars = int((first_demand + 5) // 6) + 1
        payload = {**scope, "client_request_id": str(uuid.uuid4()), "recipient_workshop_employee_id": str(self.recipient.pk),
            "issue_at": timezone.now().isoformat(), "lines": [{"requirement_id": row["requirement_id"], "requested_quantity": str(bars * 6)}]}
        created = self.client.post(url, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        root_id = created.data["data"]["id"]
        path = f"{url}{root_id}/"
        self.assertEqual(created.data["data"]["issue_scope"], "TASK_METAL")
        self.assertEqual(self.client.post(url, payload, format="json").data["data"]["id"], root_id)
        self.assertEqual(MaterialIssue.objects.filter(assembly_root_id=root_id).count(), 2)
        self.assertEqual(len(created.data["data"]["lines"]), 1)
        self.assertEqual(Decimal(created.data["data"]["lines"][0]["required_quantity"]), first_demand * 2)
        updated = self.client.patch(path, {"lines": payload["lines"]}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(updated.status_code, 200, updated.data)
        pending = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=updated["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        from apps.inventory import warehouse_workbench_internal as board
        req = pending.renderer_context["request"]
        self.assertEqual(board.issue_queryset(req, "PENDING_REVIEW").filter(production_task=self.task).count(), 1)
        warehouse_detail = board.detail(req, "issue", "issue", root_id)
        self.assertEqual(len(warehouse_detail["lines"]), 1)
        self.assertEqual((warehouse_detail["lines"][0]["unit"], Decimal(warehouse_detail["lines"][0]["required"])), ("根", bars))
        self.public_pipe.refresh_from_db()
        self.assertEqual(self.public_pipe.quantity, 410)
        self.client.force_authenticate(self.reviewer_user)
        preview = self.client.post(path + "preview-issue/", {}, format="json")
        self.assertTrue(preview.data["data"]["can_confirm"], preview.data)
        self.assertEqual(len(preview.data["data"]["lines"]), 1)
        self.assertEqual(Decimal(preview.data["data"]["lines"][0]["max_issue_quantity"]), 410 * 6)
        confirmation = {"request_id": str(uuid.uuid4())}
        confirmed = self.client.post(path + "confirm-issue/", confirmation, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data["data"]["status"], "ISSUED")
        result = confirmed.data["data"]["lines"][0]
        self.assertEqual((Decimal(result["bar_count"]), Decimal(result["issued_quantity"])), (bars, bars * 6))
        self.assertEqual(sum(Decimal(a["stock_quantity"]) for a in result["public_stock_allocations"]), bars)
        again = self.client.post(path + "confirm-issue/", confirmation, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(again.status_code, 200, again.data)
        self.public_pipe.refresh_from_db()
        self.assertEqual(self.public_pipe.quantity, 410 - bars)

    def test_saved_issue_detail_survives_an_invalid_stock_identity_without_permitting_issue(self):
        issue = self.submit(self.create("12"))
        line = issue.lines.get()
        line.conversion_snapshot["public_identity"]["identity_key"] = "0" * 64
        line.save(update_fields=["conversion_snapshot"])
        self.client.force_authenticate(user=self.reviewer_user)
        path = f"/api/v1/material-issues/{issue.pk}/"

        detail = self.client.get(path)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertTrue(detail.data["data"]["stock_quantities_unavailable"])
        saved_line, = detail.data["data"]["lines"]
        self.assertEqual(saved_line["material_name"], line.material_name_snapshot)
        self.assertEqual(Decimal(saved_line["requested_quantity"]), 12)
        self.assertIsNone(saved_line["max_issue_quantity"])

        confirm = self.client.post(
            path + "confirm-issue/", {"request_id": str(uuid.uuid4())},
            format="json", HTTP_IF_MATCH=detail["ETag"],
        )
        self.assertEqual(confirm.status_code, 400, confirm.data)
        self.assertEqual(confirm.data["error"]["code"], "PUBLIC_STOCK_IDENTITY_INVALID")
        issue.refresh_from_db()
        self.assertEqual(issue.status, "PENDING_REVIEW")
        self.public_pipe.refresh_from_db()
        self.assertEqual(self.public_pipe.quantity, 10)

    def test_assembly_new_candidates_hide_zero_raw_pipe_and_follow_semi_stock(self):
        url = "/api/v1/material-issues/requirements/"
        query = {"production_task_id": self.task.pk, "product_line_id": self.product_line.pk,
                 "workshop_id": self.assembly.pk, "plan_category": "ASSEMBLY"}

        def candidates():
            response = self.client.get(url, query)
            self.assertEqual(response.status_code, 200, response.data)
            return response.data["data"]["items"]

        self.assertTrue(any(row["line_type"] == "RAW" and row["section_code"] == "PROFILE"
                            and Decimal(row["max_issue_quantity"]) > 0 for row in candidates()))
        PublicStockBalance.objects.filter(pk=self.public_pipe.pk).update(quantity=0, meter_quantity=0)
        PublicStockBalance.objects.filter(pk=self.public_semi.pk).update(quantity=0)
        self.assertFalse(any(row["line_type"] == "RAW" and row["section_code"] == "PROFILE" for row in candidates()))
        self.credit(self.semi_identity, self.semi_zone, 20)
        updated = candidates()
        self.assertFalse(any(row["line_type"] == "RAW" and row["section_code"] == "PROFILE" for row in updated))
        self.assertTrue(any(row["line_type"] == "SEMI" and Decimal(row["max_issue_quantity"]) > 0 for row in updated))

    def test_external_raw_pipe_does_not_hide_available_semi_finished_stock(self):
        self.bom_line.raw_values["purchase_required"] = False
        self.bom_line.save(update_fields=["raw_values"])
        response = self.client.get("/api/v1/material-issues/requirements/", {
            "production_task_id": self.task.pk, "product_line_id": self.product_line.pk,
            "workshop_id": self.assembly.pk, "plan_category": "ASSEMBLY",
        })
        self.assertEqual(response.status_code, 200, response.data)
        rows = response.data["data"]["items"]
        self.assertFalse(any(row["line_type"] == "RAW" and row["section_code"] == "PROFILE" for row in rows))
        self.assertTrue(any(row["line_type"] == "SEMI" and Decimal(row["max_issue_quantity"]) > 0 for row in rows))
