from copy import copy
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft, Operation, Workshop
from apps.workshop_config.tests.factories import production_employee
from ..models import EmployeeWorkAssignment, WageSchemeLine, WorkshopPlanExecution
from . import test_workshop_reporting_api as fixtures


class EmployeeAssignmentOverviewTests(APITestCase):
    setUp = fixtures.WorkshopReportingApiTests.setUp
    scheme_payload = fixtures.WorkshopReportingApiTests.scheme_payload
    create_approved_scheme = fixtures.WorkshopReportingApiTests.create_approved_scheme
    url = "/api/v1/workshop-reporting/employee-assignments/"

    def overview(self, **params):
        response = self.client.get(self.url, {"category": "METAL", **params})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_employee_totals_shared_requirement_and_closed_order_history(self):
        scheme = self.create_approved_scheme().data["data"]
        line = WageSchemeLine.objects.get(pk=scheme["lines"][0]["id"])
        peer = production_employee(workshop=self.workshop, position="操作工", name="计件员工乙")
        for worker in (self.worker, peer):
            EmployeeWorkAssignment.objects.create(employee=worker, schedule_product=self.schedule_product, work_item=line.work_item)
        report = self.client.post("/api/v1/workshop-reporting/work-reports/", {
            "client_request_id": str(uuid4()), "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk), "scheme_id": scheme["id"], "scheme_revision": scheme["revision"],
            "confirm_plan_completion": True, "lines": [
                {"scheme_line_id": str(line.pk), "workshop_employee_id": str(self.worker.pk), "quantity": "80"},
                {"scheme_line_id": str(line.pk), "workshop_employee_id": str(peer.pk), "quantity": "120"},
            ],
        }, format="json")
        self.assertEqual(report.status_code, 201, report.data)
        data = self.overview()
        by_worker = {row["id"]: row["assignments"][0] for row in data["employees"]}
        first, second = by_worker[str(self.worker.pk)], by_worker[str(peer.pk)]
        self.assertEqual((first["product_base_name"], first["product_specification"], first["product_color"]), (
            self.product_line.product_name_snapshot, self.product_line.specification_snapshot, self.product_line.color_name_snapshot,
        ))
        self.assertEqual((Decimal(first["employee_quantity"]), Decimal(second["employee_quantity"])), (80, 120))
        self.assertEqual((Decimal(first["order_quantity"]), Decimal(first["required_quantity"]), Decimal(first["reported_quantity"])), (100, 200, 200))
        self.assertEqual((first["status"], first["status_display"]), ("COMPLETED", "工序已完成"))
        self.assertEqual(data["operations"], [])
        for task_status, display, assignment_status in [
            ("COMPLETED", "订单已完成", "COMPLETED"), ("CANCELLED", "已取消", "UNAVAILABLE"),
        ]:
            with self.subTest(task_status=task_status):
                self.task.status = task_status
                self.task.save(update_fields=["status"])
                history = self.overview()
                self.assertEqual(history["products"], [])
                for worker in history["employees"]:
                    row = worker["assignments"][0]
                    self.assertEqual((row["status"], row["status_display"]), (assignment_status, display))

    def test_unassigned_roster_and_contextual_order_search(self):
        self.create_approved_scheme()
        other, _ = Workshop.objects.get_or_create(name="装配车间")
        production_employee(workshop=other, position="装配工", name="另一车间员工")
        data = self.overview()
        self.assertEqual([(row["id"], row["assignments"]) for row in data["employees"]], [(str(self.worker.pk), [])])
        self.assertEqual(data["operations"], [])
        self.assertEqual(data["products"][0]["task_number"], self.task.task_number)
        self.assertEqual(self.overview(search="无匹配的生产任务")["products"], [])
        selected = self.overview(search=self.task.task_number, schedule_product_id=self.schedule_product.pk)
        self.assertEqual([op["operation_name"] for op in selected["operations"]], [self.operation.name])
        self.assertEqual(selected["employees"], [])
        self.assertEqual(self.overview(search="")["employees"], [])

    def test_same_order_product_variants_are_distinguishable(self):
        self.schedule_product.product_snapshot.update(product_name="折叠椅", specification="儿童款；颜色：蓝", color_name="蓝")
        self.schedule_product.save(update_fields=["product_snapshot"])
        source = copy(self.product_line)
        source.pk, source.line_number, source.color_name_snapshot = uuid4(), 2, "红"
        source.save(force_insert=True)
        second = copy(self.schedule_product)
        second.pk, second.line_number, second.product_line = uuid4(), 2, source
        second.product_snapshot = {"product_name": "折叠椅", "specification": "儿童款", "color_name": "红"}
        second.save(force_insert=True)
        ProductionScheduleProductCraft.objects.create(
            schedule_product=second, craft=self.craft, craft_type_snapshot="INTERNAL",
            craft_name_snapshot=self.craft.name, plan_category="METAL",
        )
        variants = self.overview(search=self.task.task_number)["products"]
        self.assertEqual([row["product_name"] for row in variants], ["折叠椅 · 儿童款 · 蓝", "折叠椅 · 儿童款 · 红"])
        self.assertEqual([(row["product_base_name"], row["product_specification"], row["product_color"]) for row in variants],
                         [("折叠椅", "儿童款", "蓝"), ("折叠椅", "儿童款", "红")])
        self.assertNotIn("product_line_number", variants[0])
        source.color_name_snapshot = self.product_line.color_name_snapshot
        source.save(update_fields=["color_name_snapshot"])
        second.product_snapshot = self.schedule_product.product_snapshot
        second.save(update_fields=["product_snapshot"])
        duplicates = self.overview(search=self.task.task_number)["products"]
        self.assertEqual([(row["product_base_name"], row["product_line_number"]) for row in duplicates],
                         [("折叠椅", 1), ("折叠椅", 2)])

    def test_candidate_uses_this_products_remaining_crafts_and_each_crafts_own_completion(self):
        metal_craft = self.craft
        self.workshop, _ = Workshop.objects.get_or_create(name="装配车间")
        self.craft = Craft.objects.create(craft_type="INTERNAL", workshop=self.workshop, name="装配一", plan_category="ASSEMBLY")
        self.operation = Operation.objects.create(operation_number="ASSY-ONE", product_name="工价测试产品", craft=self.craft,
                                                  name="装配脚管", reporting_unit=self.unit)
        original = ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=self.craft,
            craft_type_snapshot="INTERNAL", craft_name_snapshot=self.craft.name, plan_category="ASSEMBLY")
        scheme = self.create_approved_scheme().data["data"]
        item = WageSchemeLine.objects.get(pk=scheme["lines"][0]["id"]).work_item
        worker = production_employee(workshop=self.workshop, position="装配工", name="装配员工")
        EmployeeWorkAssignment.objects.create(employee=worker, schedule_product=self.schedule_product, work_item=item, production_line=1)

        # 同一产品的金工已完成，装配仍可派工。
        WorkshopPlanExecution.objects.create(schedule_product=self.schedule_product, craft=metal_craft, status="COMPLETED")
        candidates = self.overview(category="ASSEMBLY", schedule_product_id=self.schedule_product.pk)["operations"]
        self.assertEqual([choice["work_item_id"] for choice in candidates], [str(item.pk)])
        original.removed_at, original.removed_by_employee = timezone.now(), self.employee
        original.save(update_fields=["removed_at", "removed_by_employee"])
        self.assertEqual(self.overview(category="ASSEMBLY", schedule_product_id=self.schedule_product.pk)["operations"], [])
        history = self.overview(category="ASSEMBLY")["employees"][0]["assignments"]
        self.assertEqual([(row["work_item_id"], row["status"]) for row in history], [(str(item.pk), "UNAVAILABLE")])
