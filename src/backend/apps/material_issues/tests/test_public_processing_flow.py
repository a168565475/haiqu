"""公共库存领料形成的金工来源按实际领用冻结支数、根数和米数。"""

from decimal import Decimal
import uuid

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.public_stock_identity import build_pipe_stock_identity
from apps.inventory.public_stock_services import credit_public_stock
from apps.material_issues.models import MaterialIssueLine

from .test_metal_processing import ProcessingFixture


class PublicProcessingFixture(ProcessingFixture):
    def setUp(self):
        # 旧夹具的采购入库仅用于创建字典/来源；本链路实际领用单独的公共余额。
        with override_settings(PUBLIC_STOCK_FLOW_ENABLED=False, PUBLIC_STOCK_ISSUES_ENABLED=False):
            super().setUp()
        self.write("completions", self.complete_payload(12))

    def issue_line(self, quantity=12, confirm=True):
        f = self.f
        f.profile.category, f.profile.material, f.profile.specification = "管材", "铁", "25*0.8*3050"
        f.profile.raw_values = {**f.profile.raw_values, "tube_shape": "圆管", "tube_diameter": "25",
            "tube_thickness": "0.8", "tube_coating_color": "黑色"}
        f.profile.save()
        identity = build_pipe_stock_identity(raw_material=self.raw_pipe, raw_bar_length_m="3.05", unit=self.raw_pipe.unit)
        self.raw_credit = credit_public_stock(identity=identity, zone=self.pipe_batch.zone, quantity=100,
            source_type="S5_PROCESSING_FIXTURE", source_id=uuid.uuid4(), source_line_id=uuid.uuid4(), actor_employee=f.employee)
        with override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True):
            response = self.client.get("/api/v1/material-issues/requirements/", {
                "production_task_id": str(self.task.pk), "product_line_id": str(f.product_line.pk),
                "workshop_id": str(self.workshop.pk)})
            self.assertEqual(response.status_code, 200, response.data)
            pipe = next(row for row in response.data["data"]["items"] if row.get("conversion_snapshot", {}).get("kind") == "PIPE")
            payload = {"client_request_id": str(uuid.uuid4()), "schedule_product_id": str(f.schedule_product.pk),
                "plan_category": "METAL", "production_task_id": str(self.task.pk), "product_line_id": str(f.product_line.pk),
                "workshop_id": str(self.workshop.pk), "recipient_workshop_employee_id": str(self.recipient.pk),
                "issue_at": timezone.now().isoformat(), "lines": [{"requirement_id": pipe["requirement_id"],
                "requested_quantity": str(quantity)}]}
            response = self.client.post("/api/v1/material-issues/", payload, format="json")
            self.assertEqual(response.status_code, 201, response.data)
            issue_id = response.data["data"]["id"]
            if confirm:
                self.issue_action(issue_id, "submit")
                self.issue_action(issue_id, "confirm-issue", {"request_id": str(uuid.uuid4())})
        return MaterialIssueLine.objects.get(issue_id=issue_id)


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True)
class PublicProcessingFlowTests(PublicProcessingFixture, APITestCase):
    def test_public_source_proves_actual_pieces_bars_meters_without_batches(self):
        data = self.detail().data["data"]
        snapshot = data["source_snapshot"]
        self.assertEqual(snapshot["stock_mode"], "PUBLIC_V2")
        self.assertEqual((snapshot["issued_pieces"], snapshot["bar_count"], Decimal(snapshot["meters"])),
                         (12, 2, Decimal("6.10")))
        self.assertEqual(snapshot["batches"], [])
        self.assertEqual(len(snapshot["public_stock_allocations"]), 1)
        self.assertFalse(self.line.batch_allocations.exists())
        # 当前仓库数量变化不能改写已领加工来源。
        self.raw_credit.balance.quantity = 90
        self.raw_credit.balance.meter_quantity = Decimal("274.50")
        self.raw_credit.balance.save(update_fields=["quantity", "meter_quantity"])
        self.assertEqual(self.detail().data["data"]["source_snapshot"], snapshot)

    def test_public_source_rejects_allocation_or_movement_mismatch(self):
        row = self.line.public_stock_allocations.get()
        row.snapshot = {**row.snapshot, "identity_key": "0" * 64}
        row.save(update_fields=["snapshot"])
        data = self.detail().data["data"]
        self.assertFalse(data["can_register"])
        self.assertIsNone(data["etag"])

    def test_public_source_rejects_a_movement_from_another_issue(self):
        row = self.line.public_stock_allocations.get()
        row.movement.source_id = uuid.uuid4()
        row.movement.save(update_fields=["source_id"])
        data = self.detail().data["data"]
        self.assertFalse(data["can_register"])
        self.assertIsNone(data["etag"])
