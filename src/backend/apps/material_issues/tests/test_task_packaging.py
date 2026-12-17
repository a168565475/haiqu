from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase, APIClient

from apps.boms.models import BomSectionType
from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
from apps.inventory.models import PublicStockBalance, PublicStockMovement
from apps.inventory.public_stock_services import credit_public_stock
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.organizations.models import Employee
from apps.workshop_config.models import Workshop

from ..models import MaterialIssue, OrderMaterialRequirement
from . import test_material_issue_api as fixture
from .factories import ensure_stock_test_references


def add_task_cartons(boms, unit, zone, employee, *, stock):
    """各款共用同一规格外箱，库存只入账一次。"""
    catalog = MaterialCatalog.objects.create(category_key="PACKAGING", template_key="CARTON", name="整单纸箱")
    catalog.allowed_units.create(unit=unit, scope="BASE")
    catalog.attribute_values.create(scope="BASE", field_key="size", value="20x30")
    selected = build_material_snapshot(catalog=catalog, scope="BASE", processing_state="RAW",
        attributes={"size": "20x30"}, unit_id=unit.pk, required_fields=("size",))
    lines = []
    for bom in boms:
        section = bom.sections.create(line_number=2, section_type=BomSectionType.ACCESSORY, title="包材类")
        lines.append(section.lines.create(line_number=1, part_name=catalog.name, category="包材", unit=unit.unit_name,
            material_catalog=catalog, material_selection_snapshot=selected, raw_values={"units_per_box": "100"}))
    identity = build_catalog_stock_identity(material_catalog_id=catalog.pk, material_selection_snapshot=selected)
    credit_public_stock(identity=identity, zone=zone, quantity=stock, source_type="PACKAGING_TEST",
        source_id=uuid4(), source_line_id=uuid4(), actor_employee=employee)
    return lines


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True)
class TaskPackagingTests(APITestCase):
    url = "/api/v1/material-issues/"

    def setUp(self):
        ensure_stock_test_references()
        fixture.MaterialIssueApiTests.setUp(self)
        self.assembly = Workshop.objects.get(name="装配车间")
        self.recipient.workshop = self.assembly
        self.recipient.save(update_fields=["workshop"])
        self.reviewer = get_user_model().objects.create_superuser("packaging_issue_reviewer")
        Employee.objects.create(user=self.reviewer, employee_code="PACK-REVIEW", display_name="包材仓管")
        self.review = APIClient()
        self.review.force_authenticate(self.reviewer)
        self.pack, = add_task_cartons([self.bom], self.raw_material.unit, self.zone, self.employee, stock=8)
        self.catalog = self.pack.material_catalog
        self.scope = {"issue_scope": "TASK_PACKAGING", "production_task_id": str(self.task.pk), "workshop_id": str(self.assembly.pk)}

    def row(self):
        response = self.client.get(self.url + "requirements/", self.scope)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["blockers"], [])
        row, = response.data["data"]["items"]
        return row

    def edit_legacy(self, qty, status=200, *, row=None):
        # 只构造旧版的包材草稿头，编辑、审核、扣库、退料仍通过真实接口办理。
        issue = MaterialIssue.objects.create(issue_number=f"OLD-{uuid4()}", client_request_id=uuid4(),
            request_payload_hash="a" * 64, stock_mode="PUBLIC_V2", issue_scope="TASK_PACKAGING",
            production_task=self.task, workshop=self.assembly, recipient_workshop_employee=self.recipient,
            recipient_name_snapshot=self.recipient.display_name, issue_at=timezone.now(),
            created_by_employee=self.employee, updated_by_employee=self.employee)
        endpoint = f"{self.url}{issue.pk}/"
        old = self.client.get(endpoint)
        self.assertEqual(old.status_code, 200, old.data)
        line = {"requirement_id": (row or self.row())["requirement_id"], "requested_quantity": qty}
        response = self.client.patch(endpoint, {**self.scope, "lines": [line]}, format="json", HTTP_IF_MATCH=old["ETag"])
        self.assertEqual(response.status_code, status, response.data)
        return response

    def submit(self, created):
        issue_url = self.url + created.data["data"]["id"] + "/"
        pending = self.client.post(issue_url + "submit/", {}, HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        return issue_url, pending

    def test_no_new_independent_packaging_issue(self):
        payload = {**self.scope, "issue_at": timezone.now(), "client_request_id": uuid4(),
            "recipient_workshop_employee_id": self.recipient.pk,
            "lines": [{"requirement_id": self.row()["requirement_id"], "requested_quantity": 1}]}
        rejected = self.client.post(self.url, payload, format="json")
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertFalse(MaterialIssue.objects.exists())
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())

    def test_partial_issue_and_return_updates_physical_stock_and_whole_task_quota(self):
        self.assertEqual(Decimal(self.row()["max_issue_quantity"]), 5)
        self.assertFalse(OrderMaterialRequirement.objects.filter(measurement_kind="PACKAGING").exists())
        created = self.edit_legacy(3)
        self.assertIsNone(created.data["data"]["product"])
        self.assertEqual(created.data["data"]["issue_scope"], "TASK_PACKAGING")
        issue_url, pending = self.submit(created)
        self.assertEqual(Decimal(self.row()["max_issue_quantity"]), 2)
        self.edit_legacy(3, 400)
        preview = self.review.post(issue_url + "preview-issue/", {})
        self.assertTrue(preview.data["data"]["can_confirm"], preview.data)
        confirmed = self.review.post(issue_url + "confirm-issue/", {"request_id": str(uuid4())},
                                     format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 5)
        actual = PublicStockMovement.objects.get(direction="OUT")
        self.assertIsNone(actual.product_line_id)
        self.assertIsNone(actual.bom_line_id)
        self.assertEqual(actual.production_task_id, self.task.pk)
        candidates = self.review.get("/api/v1/material-returns/candidates/", {"task_id": self.task.pk})
        self.assertEqual(candidates.status_code, 200, candidates.data)
        source, = candidates.data["data"]
        self.assertEqual(source["product_name"], "整单包材")
        returned = self.review.post("/api/v1/material-returns/", {"task_id": self.task.pk, "request_id": uuid4(),
            "lines": [{"source_id": source["source_id"], "quantity": 2}]}, format="json", HTTP_IF_MATCH=candidates["ETag"])
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 7)
        row = self.row()
        self.assertEqual((Decimal(row["internal_issued_quantity"]), Decimal(row["max_issue_quantity"])), (1, 4))
        self.submit(self.edit_legacy(4))

    def test_scope_workshop_and_stale_actual_spec(self):
        invalid = self.client.get(self.url + "requirements/", {**self.scope, "workshop_id": self.workshop.pk})
        self.assertEqual(invalid.status_code, 400)
        issue_url, pending = self.submit(self.edit_legacy(1))
        self.pack.raw_values = {"units_per_box": "50"}
        self.pack.save(update_fields=["raw_values"])
        preview = self.review.post(issue_url + "preview-issue/", {})
        self.assertFalse(preview.data["data"]["can_confirm"])
        response = self.review.post(issue_url + "confirm-issue/", {"request_id": str(uuid4())}, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 8)
        self.assertEqual(MaterialIssue.objects.get().status, "PENDING_REVIEW")

    def legacy_product_draft(self):
        from apps.workshop_config.models import Craft
        from ..catalog_requirements import catalog_requirement_specs, catalog_issue_line_values, sync_catalog_requirements
        from ..requirements import build_requirement_specs
        craft = Craft.objects.create(craft_type="INTERNAL", name="包装领料装配", workshop=self.assembly,
            plan_category="ASSEMBLY", status="ACTIVE", created_by_employee=self.employee, updated_by_employee=self.employee)
        self.schedule_product.crafts.create(craft=craft, craft_type_snapshot="INTERNAL", craft_name_snapshot=craft.name, plan_category="ASSEMBLY")
        scope = {"production_task_id": str(self.task.pk), "product_line_id": str(self.product_line.pk),
                 "workshop_id": str(self.assembly.pk), "plan_category": "ASSEMBLY"}
        payload = {**scope, "schedule_product_id": self.schedule_product.pk, "issue_at": timezone.now(),
            "recipient_workshop_employee_id": self.recipient.pk, "client_request_id": uuid4(), "lines": []}
        old = self.client.post(self.url, payload, format="json")
        self.assertEqual(old.status_code, 201, old.data)
        issue = MaterialIssue.objects.get(pk=old.data["data"]["id"])
        # 重建旧版已保存的草稿形态，后续沿真实 API 提交、确认和退回。
        specs, _ = catalog_requirement_specs(self.task.pk, self.product_line.pk)
        req, = sync_catalog_requirements(issue, {s["id"] for s in specs})
        issue.lines.create(line_number=1, requested_quantity=3, section_code_snapshot="PACKAGING", **catalog_issue_line_values(req))
        _, _, _, issue.source_revision_hash = build_requirement_specs(self.task.pk)
        issue.save(update_fields=["source_revision_hash", "updated_at"])
        options = self.client.get(self.url + "requirements/", {**scope, "issue_id": issue.pk})
        self.assertIn(str(req.pk), {r["requirement_id"] for r in options.data["data"]["items"]})
        options = self.client.get(self.url + "requirements/", scope)
        self.assertFalse(any(r["section_code"] == "PACKAGING" for r in options.data["data"]["items"]))
        payload.update(client_request_id=uuid4(), lines=[{"requirement_id": req.pk, "requested_quantity": 1}])
        return self.client.get(self.url + str(issue.pk) + "/"), payload

    def test_product_and_task_applications_share_pending_issued_and_returned_allowance(self):
        old, payload = self.legacy_product_draft()
        old_url, pending = self.submit(old)
        self.assertEqual(Decimal(self.row()["max_issue_quantity"]), 2)
        self.submit(self.edit_legacy(2))
        self.assertEqual(Decimal(self.row()["max_issue_quantity"]), 0)
        confirmed = self.review.post(old_url + "confirm-issue/", {"request_id": uuid4()}, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        row = self.row()
        self.assertEqual((Decimal(row["internal_issued_quantity"]), Decimal(row["pending_issue_quantity"])), (3, 2))
        payload["client_request_id"] = uuid4()
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        candidates = self.review.get("/api/v1/material-returns/candidates/", {"task_id": self.task.pk})
        source = next(r for r in candidates.data["data"] if r["issue_number"] == old.data["data"]["issue_number"])
        returned = self.review.post("/api/v1/material-returns/", {"task_id": self.task.pk, "request_id": uuid4(),
            "lines": [{"source_id": source["source_id"], "quantity": 1}]}, format="json", HTTP_IF_MATCH=candidates["ETag"])
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertEqual(Decimal(self.row()["max_issue_quantity"]), 1)

    def test_replaced_spec_cannot_be_claimed_through_product_before_first_task_issue(self):
        from apps.procurement.models import PurchaseGroup, PurchaseGroupLine
        old, payload = self.legacy_product_draft()
        group = PurchaseGroup.objects.create(group_number="TEST-PACK-OLD", production_task=self.task,
            purchase_scope="PACKAGING", source_bom_id_snapshot=self.bom.pk, product_line_id_snapshot=self.product_line.pk,
            production_task_number_snapshot=self.task.task_number, source_revision="a" * 64, created_by_employee=self.employee)
        # 保存的实际采购规格 B 替换原 BOM 规格 A。
        selected = {**self.pack.material_selection_snapshot, "attributes": {"size": "30x40"}}
        PurchaseGroupLine.objects.create(purchase_group=group, line_number=1, required_quantity=5, source_unit_text=self.pack.unit,
            source_snapshot={"material_catalog_id": str(self.catalog.pk), "material_selection_snapshot": selected,
                             "packaging_origin": "MANUAL", "packaging_product_ids": [str(self.product_line.pk)]})
        self.assertFalse(MaterialIssue.objects.filter(issue_scope="TASK_PACKAGING").exists())
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        result = self.client.post(self.url + old.data["data"]["id"] + "/submit/", {}, HTTP_IF_MATCH=old["ETag"])
        self.assertEqual(result.status_code, 400, result.data)
        row = self.row()
        self.assertEqual(row["material_selection_snapshot"]["attributes"]["size"], "30x40")
        self.assertEqual(Decimal(row["max_issue_quantity"]), 0)

    def test_ordinary_raw_packaging_uses_existing_stock_and_preserves_other_materials(self):
        section = self.pack.section
        raw = self.raw_material
        section.lines.create(line_number=2, part_name=raw.material_name, category="包材", unit=raw.unit.unit_name,
            raw_values={"source_inventory_material_id": str(raw.pk), "units_per_box": "250"})
        response = self.client.get(self.url + "requirements/", self.scope)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["blockers"], [])
        row = next(r for r in response.data["data"]["items"] if not r["material_catalog_id"])
        self.assertEqual(Decimal(row["required_quantity"]), 2)
        created = self.edit_legacy(1, row=row)
        url, pending = self.submit(created)
        result = self.review.post(url + "confirm-issue/", {"request_id": uuid4()}, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(result.status_code, 200, result.data)
        from apps.inventory.models import MaterialStockBalance
        self.assertEqual(MaterialStockBalance.objects.get(raw_material=raw).quantity, 599)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 8)

    @override_settings(PUBLIC_STOCK_ISSUES_ENABLED=False, PUBLIC_STOCK_FLOW_ENABLED=False)
    def test_legacy_stock_mode_keeps_the_catalog_ledger_gate(self):
        from apps.procurement.packaging_issue_requirements import task_packaging_requirements
        specs, _ = task_packaging_requirements(self.task.pk)
        candidate = self.client.get(self.url + "requirements/", self.scope)
        self.assertEqual(candidate.data["data"]["items"], [])
        self.assertEqual(candidate.data["data"]["blockers"][0]["code"], "PUBLIC_STOCK_FLOW_DISABLED")
        rejected = self.client.post(self.url, {**self.scope, "issue_scope": "TASK_ASSEMBLY", "issue_at": timezone.now(), "client_request_id": uuid4(),
            "recipient_workshop_employee_id": self.recipient.pk, "lines": [{"requirement_id": specs[0]["id"], "requested_quantity": 1}]}, format="json")
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertFalse(MaterialIssue.objects.exists())

    def test_verified_product_can_be_issued_while_another_products_bom_is_pending(self):
        from apps.production_tasks.models import ProductionTaskProduct
        extra = ProductionTaskProduct.objects.get(pk=self.product_line.pk)
        extra.pk = uuid4()
        extra.line_number = 2
        extra.quantity = 100
        extra.save(force_insert=True)
        page = self.client.get(self.url + "requirements/", self.scope)
        self.assertEqual(page.status_code, 200, page.data)
        source, = page.data["data"]["items"]
        self.assertEqual(Decimal(source["required_quantity"]), 5)
        self.assertEqual(source["conversion_snapshot"]["product_line_ids"], [str(self.product_line.pk)])
        self.assertEqual({r["product_line_id"] for r in page.data["data"]["blockers"]}, {str(extra.pk)})
        self.assertTrue(page.data["data"]["blockers"][0]["excluded_from_issue"])
        created = self.edit_legacy(2, row=source)
        url, pending = self.submit(created)
        confirmed = self.review.post(url + "confirm-issue/", {"request_id": uuid4()}, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6)
