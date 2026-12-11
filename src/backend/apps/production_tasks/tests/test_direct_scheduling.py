from uuid import uuid4

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.boms.models import Bom, BomCreationMethod, BomStatus
from apps.procurement.models import PurchaseOrder
from apps.production_scheduling.models import ProductionSchedule
from apps.reference_data.models import ProductColor
from apps.production_scheduling.tests.test_production_scheduling_api import ensure_schedule_test_references
from apps.workshop_config.models import Craft
from ..models import ProductionTask, ProductionTaskStatus
from . import test_production_task_api as fixtures

TASKS = "/api/v1/production-tasks/"
SCHEDULES = "/api/v1/production-schedules/"


@override_settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=False)
class DirectSchedulingTests(APITestCase):
    payload = fixtures.ProductionTaskApiTests.payload
    create_task = fixtures.ProductionTaskApiTests.create_task

    def setUp(self):
        fixtures.ProductionTaskApiTests.setUp(self)
        ensure_schedule_test_references()
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="production_scheduling"))
        self.craft = Craft.objects.create(name="直接排产测试外协", craft_type="EXTERNAL")

    def make_bom(self, line, *, verified=False, version=1):
        return Bom.objects.create(
            bom_number=f"BOM-{line.line_number}-{version}", production_task=line.production_task, product_line=line,
            version_number=version, creation_method=BomCreationMethod.BLANK,
            status=BomStatus.VERIFIED if verified else BomStatus.PENDING_CONFIRMATION,
            product_name_snapshot=line.product_name_snapshot, order_quantity=line.quantity, created_by_employee=self.employee,
            confirmed_by_employee=self.employee if verified else None, confirmed_at=timezone.now() if verified else None,
        )

    def assert_schedule_gate(self, task, ready):
        candidates = self.client.get(SCHEDULES + "task-candidates/", {"search": task.task_number}).data["data"]
        self.assertEqual([row["id"] for row in candidates], [str(task.pk)] if ready else [])
        response = self.client.get(f"{SCHEDULES}task-candidates/{task.pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        candidate = response.data["data"]
        self.assertTrue(candidate["requires_all_product_boms"])
        self.assertEqual(candidate["scheduling_ready"], ready)
        self.assertEqual(candidate["selectable"], ready)
        day = timezone.localdate().isoformat()
        response = self.client.post(SCHEDULES, {
            "production_task_id": str(task.pk), "client_request_id": str(uuid4()),
            "source_revision_hash": candidate["source_revision_hash"],
            "items": [{"product_line_id": candidate["products"][0]["id"], "planned_quantity": 1,
                       "material_inbound_date": day, "metal_return_date": day, "sewing_return_date": day,
                       "finished_inbound_date": day, "craft_ids": [str(self.craft.pk)]}],
        }, format="json")
        self.assertEqual(response.status_code, 201 if ready else 409, response.data)
        if not ready:
            self.assertIn("整张生产任务单", response.data["error"]["message"])
            self.assertFalse(ProductionSchedule.objects.filter(production_task=task).exists())
        return response

    def test_only_latest_confirmed_bom_on_every_product_allows_schedule_without_pmc_or_purchase(self):
        original = self.payload()["products"][0]
        other_color = ProductColor.objects.create(color_card="直接排产", color_code="02", color_name="另一颜色")
        second_item = {**original, "client_key": "second", "product_color_id": str(other_color.pk),
                       "color_code": other_color.color_code, "details": [{**original["details"][0], "client_key": "detail-2"}]}
        created = self.create_task(products=[original, second_item], delivery_batches=[])
        task = ProductionTask.objects.get(pk=created.data["data"]["id"])
        first, second = task.products.order_by("line_number")
        self.assertEqual((task.status, task.get_status_display()), (ProductionTaskStatus.PENDING_VALIDATION, "待检验"))
        self.assertFalse(self.client.get(TASKS + "options/").data["data"]["production_task_pmc_approval_enabled"])
        self.assert_schedule_gate(task, False)
        self.make_bom(first, verified=True)
        self.assert_schedule_gate(task, False)
        self.make_bom(second)
        self.assert_schedule_gate(task, False)
        self.make_bom(second, verified=True, version=2)
        latest = self.make_bom(first, version=2)
        self.assert_schedule_gate(task, False)
        latest.archived_at = timezone.now()
        latest.save(update_fields=["archived_at"])
        posted = self.assert_schedule_gate(task, True)
        task.refresh_from_db()
        self.assertEqual(task.status, ProductionTaskStatus.IN_PRODUCTION)
        self.assertFalse(PurchaseOrder.objects.filter(production_task=task).exists())
        self.assertFalse(AuditLog.objects.filter(object_id=task.pk, action__in=["SUBMITTED", "CONFIRMED"]).exists())
        plan_id = posted.data["data"]["id"]
        voided = self.client.post(f"{SCHEDULES}{plan_id}/void/", {"reason": "重新调整日期"},
                                  format="json", HTTP_IF_MATCH=posted["ETag"])
        self.assertEqual(voided.status_code, 200, voided.data)
        task.refresh_from_db()
        self.assertEqual(task.status, ProductionTaskStatus.PENDING_VALIDATION)
        self.assert_schedule_gate(task, True)

    @override_settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=True)
    def test_restored_pmc_flow_starts_in_draft_and_submission_is_required(self):
        created = self.create_task()
        task_id = created.data["data"]["id"]
        self.assertEqual(created.data["data"]["status"], ProductionTaskStatus.DRAFT)
        submitted = self.client.post(f"{TASKS}{task_id}/submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertEqual(submitted.data["data"]["status"], ProductionTaskStatus.PENDING_VALIDATION)
        self.assertEqual(self.client.get(f"{SCHEDULES}task-candidates/{task_id}/").status_code, 404)
