"""排产详情关联摘要：只验证本次聚合口径与来源权限，不写业务库。"""
import uuid
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.resource_scopes import current_permission
from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.material_issues.models import MaterialIssue
from apps.material_issues.tests.test_metal_processing import ProcessingFixture
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture
from apps.outsourcing.models import TubeOutsourcingInput, TubeOutsourcingOrder
from apps.outsourcing.tests import test_part_flow_plan_api as part_flow
from apps.outsourcing.tests.test_tube_receipts_api import TubeReceiptFixture
from apps.workshop_config.models import Workshop

from ..detail_related import ISSUE_PERMISSION, _read_request, related_summary


def request_for(user, employee):
    return SimpleNamespace(user=user, employee=employee, method="GET", parser_context={
        "view": SimpleNamespace(action="retrieve", action_permission_map={"retrieve": "production_scheduling.view_productionschedule"}),
    })


class RelatedSummaryBoundaryTests(SimpleTestCase):
    def test_no_source_permissions_returns_denied_without_querying(self):
        request = request_for(SimpleNamespace(has_perm=lambda _permission: False), None)
        product = SimpleNamespace(pk="product", product_line_id="line")
        result = related_summary(request, SimpleNamespace(production_task_id="task"), [product])["product"]
        self.assertEqual(result["outsourcing"], {"allowed": False, "records": [], "planned_amount": None})
        self.assertEqual(result["material_issues"], {"allowed": False, "records": []})

    def test_source_read_context_does_not_mutate_schedule_permission(self):
        request = request_for(None, None)
        source = _read_request(request, ISSUE_PERMISSION)
        self.assertEqual(current_permission(source, ISSUE_PERMISSION), ISSUE_PERMISSION)
        self.assertEqual(current_permission(request, ISSUE_PERMISSION), "production_scheduling.view_productionschedule")


# 旧领料夹具只用于隔离数据准备；范围权限用例在方法内重新启用现行策略。
@override_settings(TUBE_OUTSOURCING_ENABLED=False, MODULE_ACCESS_ENABLED=False,
                   SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class RelatedIssueSummaryTests(ScopedActorMixin, ProcessingFixture, APITestCase):
    def summary(self):
        product = self.f.schedule_product
        user = get_user_model().objects.get(pk=self.f.user.pk)
        return related_summary(request_for(user, self.f.employee), product.schedule, [product])[str(product.pk)]

    def only_permissions(self, *names):
        user = self.f.user
        user.is_superuser = False
        user.save(update_fields=["is_superuser"])
        user.user_permissions.set([Permission.objects.get(
            content_type__app_label=name.split(".")[0], codename=name.split(".")[1]) for name in names])

    def test_material_issues_use_product_relation_and_keep_issue_and_stock_times_separate(self):
        original = MaterialIssue.objects.get(pk=self.line.issue_id)
        other = MaterialIssue.objects.get(pk=original.pk)
        other.pk, other.issue_number, other.client_request_id = uuid.uuid4(), "DETAIL-UNASSIGNED", uuid.uuid4()
        other.product_line = None
        other.save(force_insert=True)
        self.only_permissions(ISSUE_PERMISSION)
        summary = self.summary()
        self.assertFalse(summary["outsourcing"]["allowed"])
        rows = summary["material_issues"]["records"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], str(original.pk))
        self.assertEqual(rows[0]["line_count"], 1)
        self.assertEqual(rows[0]["issue_at"], original.issue_at)
        self.assertEqual(rows[0]["issued_at"], original.issued_at)

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                       SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_schedule_module_grant_cannot_expand_source_workshop_or_craft(self):
        self.scoped_actor()
        other_workshop = Workshop.objects.get_or_create(name="车缝车间")[0]
        other_craft = self.f.screen_printing
        self.grant("production_scheduling.view_productionschedule", "MODULE")
        self.grant(ISSUE_PERMISSION, "WORKSHOP", [other_workshop])
        self.grant("outsourcing.view_outsourcingorder", "CRAFT", [other_craft])
        product = self.f.schedule_product
        user = get_user_model().objects.get(pk=self.scope_user.pk)
        result = related_summary(request_for(user, self.scope_employee), product.schedule, [product])[str(product.pk)]
        self.assertTrue(result["outsourcing"]["allowed"])
        self.assertEqual(result["outsourcing"]["records"], [])
        self.assertTrue(result["material_issues"]["allowed"])
        self.assertEqual(result["material_issues"]["records"], [])


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class RelatedTubeSummaryTests(TubeReceiptFixture, APITestCase):
    def summary(self):
        product = self.schedule_product
        return related_summary(request_for(self.user, self.employee), product.schedule, [product])[str(product.pk)]["outsourcing"]

    def test_plan_summary_keeps_bom_separate_and_counts_child_dispatch_once(self):
        from copy import copy
        from apps.outsourcing.models import TubeOutsourcingAction
        from django.utils import timezone

        saved = self.post_order(self.order_payload()).data['data']
        plan = TubeOutsourcingOrder.objects.get(pk=saved['id'])
        plan.is_plan = True
        plan.save(update_fields=['is_plan'])
        line = plan.lines.get()
        line.quantity = 9000
        line.unit_price = Decimal('1.25')
        line.snapshot['order_required'] = '8000'
        line.save(update_fields=['quantity', 'unit_price', 'snapshot'])
        child = copy(plan)
        child.pk, child.order_number, child.client_request_id = uuid.uuid4(), 'WF-DETAIL-BATCH', uuid.uuid4()
        child.is_plan, child.plan, child.status = False, plan, 'PROCESSING'
        child.save(force_insert=True)
        child_line = copy(line)
        child_line.pk, child_line.order, child_line.quantity = uuid.uuid4(), child, 200
        child_line.save(force_insert=True)
        TubeOutsourcingAction.objects.create(order=child, kind='DISPATCH', client_request_id=uuid.uuid4(),
            request_payload_hash='d' * 64, actual_dispatch_date=timezone.localdate(),
            actor_employee=self.employee, snapshot={'quantity': 200})
        records = self.summary()['records']
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertTrue(record['is_plan'])
        self.assertEqual(record['planned_quantity'], '9000')
        self.assertEqual(record['bom_quantity'], '8000')
        self.assertEqual(record['dispatched_quantity'], '200')
        self.assertEqual(record['received_quantity'], '0')
        self.assertIsNone(record['shortage_quantity'])

    def test_tube_amount_uses_planned_quantity_and_valid_receipt_keeps_shortage(self):
        payload = self.order_payload()
        payload["lines"][0]["unit_price"] = "2.50"
        order = self.post_order(payload).data["data"]
        order = self.act(order).data["data"]
        self.receive_final(order, self.receipt_payload(order, "18", "少回两支"))
        record = self.summary()["records"][0]
        self.assertEqual((record["dispatched_quantity"], record["received_quantity"], record["shortage_quantity"]), ("20", "18", "2"))
        self.assertEqual(record["planned_amount"], "50.00")
        self.assertEqual(record["price_unit"], "元/支")

    def test_status_alone_cannot_create_dispatch_or_receipt_quantities(self):
        order = self.post_order(self.order_payload()).data["data"]
        TubeOutsourcingOrder.objects.filter(pk=order["id"]).update(status="COMPLETED")
        summary = self.summary()
        record = summary["records"][0]
        self.assertIsNone(record["dispatched_quantity"])
        self.assertIsNone(record["received_quantity"])
        self.assertIsNone(record["shortage_quantity"])
        self.assertIsNone(summary["planned_amount"])
        self.assertIn("凭证", record["reason"])


class OutsourcingSummaryMixin:
    def summary(self):
        product = self.schedule_product
        return related_summary(request_for(self.user, self.employee), product.schedule, [product])[str(product.pk)]["outsourcing"]


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class RelatedPrintingSummaryTests(OutsourcingSummaryMixin, part_flow.PartFlowPlanFixture, APITestCase):
    write_plan = PlanApiFixture.write_plan
    part_context = part_flow.PartFlowPlanApiTests.part_context
    create_part_plan = part_flow.PartFlowPlanApiTests.create_part_plan
    create_print_plan = part_flow.PartFlowPlanApiTests.create_print_plan
    send_to_printer = part_flow.PartFlowPlanApiTests.send_to_printer
    receive_part = part_flow.PartFlowPlanApiTests.receive_part

    def test_printing_progress_follows_direct_delivery_corrections_without_changing_receipts(self):
        sewing = self.create_part_plan()
        printing = self.send_to_printer(self.create_print_plan(self.factory), self.factory, 100)
        printing = self.receive_part(printing, 30)
        component = str(self.parts[0].component_identity)
        origin = printing["lines"][0]["id"]
        today = str(timezone.localdate())
        sewing = self.write_plan(sewing, "dispatch", {
            "client_request_id": str(uuid.uuid4()), "source_kind": "PROCESSOR", "actual_dispatch_date": today,
            "inputs": [{"component_identity": component, "quantity": 50, "print_order_line_id": origin}],
        })
        batch_id = TubeOutsourcingInput.objects.get(print_order_line_id=origin).order_id

        def check(transferred, remaining, progress):
            record, = [row for row in self.summary()["records"] if row["order_id"] == printing["id"]]
            self.assertEqual((record["received_quantity"], record["transferred_quantity"]), ("30", transferred))
            response = self.client.get("/api/v1/workshop-reporting/schedule-progress-statuses/",
                                       {"schedule_ids": str(self.schedule_product.schedule_id)})
            self.assertEqual(response.status_code, 200, response.data)
            orders = response.data["data"][0]["outsourcing_status"]["SEWING"]["records"]
            order, = [row for row in orders if row["id"] == "TUBE:" + printing["id"]]
            self.assertEqual((order["received_quantity"], order["transferred_quantity"]), ("30", transferred))
            self.assertEqual((order["remaining_quantity"], order["progress_percent"]), (remaining, progress))

        # BOM 需 200 片，发往丝印厂 100 片。进度按需求计算，不能把发出量当分母。
        check("50", "120", 40)
        correction = {"record_kind": "DISPATCH", "record_id": str(batch_id)}
        sewing = self.write_plan(sewing, "record-correction", {
            **correction, "client_request_id": str(uuid.uuid4()), "operation": "UPDATE", "business_date": today,
            "lines": [{"component_identity": component, "quantity": 60}],
        })
        check("60", "110", 45)
        self.write_plan(sewing, "record-correction", {
            **correction, "client_request_id": str(uuid.uuid4()), "operation": "DELETE",
        })
        check("0", "170", 15)
