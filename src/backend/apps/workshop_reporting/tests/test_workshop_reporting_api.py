from apps.workshop_config.tests.factories import production_employee
import uuid
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import IntegrityError, close_old_connections, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.models import RoleActionGrant, RoleGrantResource
from apps.boms.models import Bom, BomCreationMethod, BomLine, BomSection, BomSectionType, BomStatus
from apps.customers.models import CustomerAccount, CustomerAssignment
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.products.models import ProductInformation
from apps.production_scheduling.models import (
    ProductionSchedule, ProductionScheduleProduct, ProductionScheduleProductCraft, ScheduleStatus,
)
from apps.production_tasks.models import DeliveryMethod, OrderSource, ProductionTask, ProductionTaskProduct, ProductionTaskStatus
from apps.reference_data.models import Currency, NumberRule, ProductCategory, ProductColor, ProductItem, ProductionUnit
from apps.workshop_config.models import Craft, CraftType, Operation, PlanCategory, Workshop

from ..models import (
    WageScheme, WageSchemeLine, WageSchemeStatus, WorkReport, WorkReportLine,
    WorkshopPlanExecution, WorkshopPlanStatus,
)
from ..selectors import allowed_workshop_ids


class WorkshopReportingApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username="wage-admin", password="test")
        self.employee = Employee.objects.create(
            user=self.user, employee_code="WAGE-ADMIN", display_name="工价测试管理员"
        )
        self.client = APIClient(); self.client.force_authenticate(self.user)
        self.customer = CustomerAccount.objects.create(
            account_code="WAGE-CUSTOMER", account_name="工价测试客户", primary_country_code="CN"
        )
        CustomerAssignment.objects.create(
            customer_account=self.customer, employee=self.employee, assignment_role="PRIMARY_OWNER",
            effective_from=timezone.now(),
        )
        self.currency, _ = Currency.objects.get_or_create(
            code="CNY", defaults={"numeric_code": "156", "chinese_name": "人民币"}
        )
        for number_type, chinese_name, prefix, sequence_name, sort_order in (
            ("WAGE_SCHEME", "工价方案编号", "GJ", "haiqu_wage_scheme_seq", 73),
            ("WORK_REPORT", "计件报工编号", "BG", "haiqu_work_report_seq", 74),
        ):
            NumberRule.objects.update_or_create(
                number_type=number_type,
                defaults={
                    "chinese_name": chinese_name, "prefix": prefix,
                    "format_pattern": "{prefix}-{date}-{sequence}", "sequence_name": sequence_name,
                    "sequence_padding": 6, "date_granularity": "MONTH", "reset_policy": "NEVER",
                    "is_configured": True, "sort_order": sort_order, "status": "ACTIVE",
                },
            )
        self.unit = ProductionUnit.objects.create(unit_code="WG-PCS", unit_name="工价测试件")
        category = ProductCategory.objects.create(category_name="工价测试成品", item_type="FINISHED")
        item = ProductItem.objects.create(item_number="WG-ITEM", category=category)
        product = ProductInformation.objects.create(
            product_number="WG-PRODUCT", product_code="WG-CODE", category=category, product_name="工价测试产品",
            specification="100x100", unit=self.unit, product_item=item, scale="REGULAR",
        )
        color = ProductColor.objects.create(color_card="WG", color_code="001", color_name="工价测试色")
        today = timezone.localdate()
        self.task = ProductionTask.objects.create(
            task_number="HT-WG-001", contract_number="WG-CONTRACT-001", order_source=OrderSource.NEW,
            order_number="WG-ORDER-001", customer_account=self.customer, order_date=today,
            delivery_date=today + timedelta(days=30), salesperson=self.employee, currency=self.currency,
            includes_tax=True, order_tolerance_percent=Decimal("0"), is_repeat_order=False,
            preproduction_sample_required=False, delivery_method=DeliveryMethod.SINGLE,
            status=ProductionTaskStatus.READY, planned_start_date=today,
            planned_end_date=today + timedelta(days=20), created_by_employee=self.employee,
        )
        self.task.followers.add(self.employee)
        self.product_line = ProductionTaskProduct.objects.create(
            production_task=self.task, line_number=1, product=product,
            product_number_snapshot=product.product_number, product_code_snapshot=product.product_code,
            item_number_snapshot=item.item_number, product_name_snapshot=product.product_name,
            specification_snapshot=product.specification, product_color=color,
            color_card_snapshot=color.color_card, color_name_snapshot=color.color_name,
            color_code_snapshot=color.color_code, quantity=100, unit=self.unit, currency=self.currency,
            unit_price=Decimal("10"), total_amount=Decimal("1000"), exchange_rate=Decimal("1"),
        )
        self.workshop, _ = Workshop.objects.get_or_create(name="金工车间")
        self.craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=self.workshop, name="工价测试金工",
            plan_category=PlanCategory.METAL,
        )
        self.operation = Operation.objects.create(
            operation_number="WG-OP-001", product_name="工价测试产品", craft=self.craft,
            name="切管", reporting_unit=self.unit,
        )
        self.worker = production_employee(
            workshop=self.workshop, position="操作工", name="计件员工甲", is_supervisor=False,
        )
        self.schedule = ProductionSchedule.objects.create(
            schedule_number="PC-WG-001", production_task=self.task, record_status=ScheduleStatus.ACTIVE,
            version=1, source_snapshot={"task_number": self.task.task_number}, source_revision_hash="a" * 64,
            client_request_id=uuid.uuid4(), request_payload_hash="b" * 64,
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        self.schedule_product = ProductionScheduleProduct.objects.create(
            schedule=self.schedule, product_line=self.product_line, line_number=1, planned_quantity=100,
            source_quantity_snapshot=100, unit=self.unit, unit_name_snapshot=self.unit.unit_name,
            material_inbound_date=today, metal_return_date=today + timedelta(days=1),
            sewing_return_date=today + timedelta(days=2), finished_inbound_date=today + timedelta(days=3),
            product_snapshot={"product_name": product.product_name}, source_revision_hash="c" * 64,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=self.craft, craft_type_snapshot=CraftType.INTERNAL,
            craft_name_snapshot=self.craft.name, plan_category=PlanCategory.METAL,
        )
        self.bom = Bom.objects.create(
            bom_number="BOM-WG-BASE", production_task=self.task, product_line=self.product_line,
            version_number=1, creation_method=BomCreationMethod.BLANK, status=BomStatus.VERIFIED,
            product_number_snapshot=self.product_line.product_number_snapshot,
            product_name_snapshot=self.product_line.product_name_snapshot,
            specification_snapshot=self.product_line.specification_snapshot,
            order_quantity=self.product_line.quantity,
        )
        self.bom_profile_section = BomSection.objects.create(
            bom=self.bom, line_number=1, section_type=BomSectionType.PROFILE, title="管材类",
        )
        self.metal_bom_line = BomLine.objects.create(
            section=self.bom_profile_section, line_number=1,
            part_name="前脚管", material="铁", specification="20*1.0*500",
            cutting_length_mm=500, pieces_per_product=2, pieces_per_bar=10,
            raw_bar_length_m="6.00", suggested_bar_count=20, suggested_purchase_meters="120.00",
        )
        self.task.status = ProductionTaskStatus.IN_PRODUCTION
        self.task.save(update_fields=["status", "updated_at"])

    def scheme_payload(self):
        return {
            "product_line_id": str(self.product_line.pk), "schedule_product_id": str(self.schedule_product.pk),
            "workshop_id": str(self.workshop.pk), "craft_ids": [str(self.craft.pk)],
            "operation_product_name": "工价测试产品", "remark": "测试方案",
            "lines": [{
                "craft_id": str(self.craft.pk), "operation_id": str(self.operation.pk),
                "bom_line_id": str(self.metal_bom_line.pk), "counting_mode": "PIECE",
                "display_name": "前脚管-铁-20*1.0*500", "production_description": "按定位线精准下料",
                "previous_price": "2.0000", "revised_price": "2.2000",
                "declared_price": "2.3450", "status": "ACTIVE", "note": "首件确认后批量制作",
            }],
        }

    def create_approved_scheme(self):
        created = self.client.post("/api/v1/workshop-reporting/wage-schemes/", self.scheme_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        submitted = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/submit/", {}, format="json",
            HTTP_IF_MATCH=created["ETag"],
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        approved = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/approve/",
            {"effective_from": timezone.localdate().isoformat()}, format="json", HTTP_IF_MATCH=submitted["ETag"],
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        return approved

    def test_task_wage_prices_once_and_one_report_for_shared_work(self):
        from copy import copy

        def duplicate(instance, **fields):
            other = copy(instance)
            other.pk = uuid.uuid4()
            for field, value in fields.items():
                setattr(other, field, value)
            other.save(force_insert=True)
            return other

        navy = duplicate(self.product_line, line_number=2, color_name_snapshot="藏青", quantity=150)
        plan = duplicate(self.schedule_product, product_line=navy, line_number=2, planned_quantity=150,
                         source_quantity_snapshot=150)
        duplicate(self.schedule_product.crafts.get(), schedule_product=plan)
        bom = duplicate(self.bom, bom_number="BOM-WG-NAVY", product_line=navy, order_quantity=150)
        section = duplicate(self.metal_bom_line.section, bom=bom)
        navy_pipe = duplicate(self.metal_bom_line, section=section, component_identity=uuid.uuid4())
        short_pipe = duplicate(self.metal_bom_line, section=section, line_number=2, cutting_length_mm=460, component_identity=uuid.uuid4())
        root = "/api/v1/workshop-reporting/"
        context = self.client.get(root + "context/", {"task_scope": "1", "schedule_product_id": plan.pk,
                                                      "craft_id": self.craft.pk}).data["data"]
        self.assertEqual(context["task_quantity"], 250)
        self.assertEqual(len(context["bom_items"]), 2)
        self.assertEqual(sorted(len(item["task_quantities"]) for item in context["bom_items"]), [1, 2])
        payload = dict(self.scheme_payload(), task_scope=True, task_member_ids=context["task_member_ids"])
        url = root + "wage-schemes/"
        created = self.client.post(url, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        group = created.data["data"]["id"]
        detail = self.client.get(f"{url}{group}/")
        self.assertEqual(len(detail.data["data"]["lines"]), 1)
        self.assertEqual(Decimal(detail.data["data"]["lines"][0]["required_quantity"]), 500)
        self.assertEqual(detail.data["data"]["lines"][0]["order_quantity"], 250)
        self.assertEqual([p["quantity"] for p in detail.data["data"]["lines"][0]["source_products"]], [100, 150])
        submitted = self.client.post(f"{url}{group}/submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        stale = self.client.post(f"{url}{group}/approve/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(stale.status_code, 412)
        approved = self.client.post(f"{url}{group}/approve/", {}, format="json", HTTP_IF_MATCH=submitted["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(WageScheme.objects.filter(task_column__group_id=group, status="APPROVED").count(), 2)
        board = self.client.get(root + "employee-assignments/", {"category": "METAL", "by_task": True,
                                                                  "search": self.task.task_number})
        self.assertEqual(board.status_code, 200, board.data)
        self.assertEqual(len(board.data["data"]["products"]), 1)
        choices = self.client.get(root + "employee-assignments/", {"category": "METAL", "by_task": True, "schedule_product_id": plan.pk})
        self.assertEqual(len(choices.data["data"]["operations"]), 1)
        self.assertEqual(Decimal(choices.data["data"]["operations"][0]["required_quantity"]), 500)
        price = self.client.get(root + "work-reports/price-context/", {
            "schedule_product_id": plan.pk, "product_line_id": navy.pk, "workshop_id": self.workshop.pk,
            "craft_id": self.craft.pk, "production_date": timezone.localdate()})
        self.assertEqual(price.status_code, 200, price.data)
        wage = price.data["data"]
        self.assertEqual(Decimal(wage["lines"][0]["required_quantity"]), 500)
        report = {"schedule_product_id": str(plan.pk), "scheme_id": wage["id"], "scheme_revision": wage["revision"],
                  "production_date": timezone.localdate().isoformat(), "client_request_id": str(uuid.uuid4()),
                  "lines": [{"scheme_line_id": wage["lines"][0]["id"], "workshop_employee_id": str(self.worker.pk),
                             "quantity": "300"}]}
        for _ in range(2):
            response = self.client.post(root + "work-reports/", report, format="json")
            self.assertIn(response.status_code, (200, 201), response.data)
        self.assertEqual(WorkReportLine.objects.count(), 1)
        self.assertEqual(WorkReport.objects.get().total_amount, Decimal("703.50"))
        from apps.workshop_reporting.task_wages import actual_product_reports, component_reports_for_return
        self.assertFalse(actual_product_reports([self.product_line.pk, navy.pk]).exists())
        for product, pipe in [(self.product_line, self.metal_bom_line), (navy, navy_pipe)]:
            self.assertEqual(component_reports_for_return(product.pk, pipe.component_identity).get().quantity, 300)
        amounts = self.client.get(root + "plan-wage-statuses/", {
            "schedule_product_ids": f"{self.schedule_product.pk},{plan.pk}", "plan_category": "METAL",
            "production_date": timezone.localdate()}).data["data"]
        self.assertEqual([item["progress_percent"] for item in amounts], [60, 60])
        board_url = "/api/v1/workshop-director-workbench/"
        board = self.client.get(board_url, {"workshop": "METAL"}).data["data"]
        self.assertEqual((board["counts"]["working"], board["counts"]["planned"]), (1, 0))
        self.assertEqual(len(board["jobs"]), 1)
        card = board["jobs"][0]
        self.assertEqual(card["progress_percent"], amounts[0]["progress_percent"])
        self.assertEqual(card["order_quantities"][0]["quantity"], "250")
        for member in (self.schedule_product, plan):
            detail = self.client.get(board_url + "detail/", {"workshop": "METAL", "id": member.crafts.get().pk}).data["data"]
            self.assertEqual(detail["job"]["id"], card["id"])
            self.assertEqual(len(detail["reports"]), 1)
            self.assertEqual([(row["done"], row["target"]) for row in detail["operations"]], [("300", "500")])
        self.assertTrue(all(item["progress_scope"] == "TASK" for item in amounts))
        report["client_request_id"] = str(uuid.uuid4())
        self.assertEqual(self.client.post(root + "work-reports/", report, format="json").status_code, 400)

        payload["lines"][0]["declared_price"] = "3.0000"
        payload["lines"].append(dict(payload["lines"][0], bom_line_id=str(short_pipe.pk)))
        changed = self.client.post(f"{url}{group}/change/", payload, format="json", HTTP_IF_MATCH=approved["ETag"])
        self.assertEqual(changed.status_code, 201, changed.data)
        next_url = f"{url}{changed.data['data']['id']}/"
        waiting = self.client.post(next_url + "submit/", {}, format="json", HTTP_IF_MATCH=changed["ETag"])
        self.assertEqual(waiting.status_code, 200, waiting.data)
        tomorrow = timezone.localdate() + timedelta(days=1)
        effective = self.client.post(next_url + "approve/", {"effective_from": tomorrow.isoformat()},
                                     format="json", HTTP_IF_MATCH=waiting["ETag"])
        self.assertEqual(effective.status_code, 200, effective.data)
        self.assertEqual(WorkReportLine.objects.get().amount, Decimal("703.50"))
        self.assertEqual(WageScheme.objects.filter(task_column__group_id=group, effective_to=timezone.localdate()).count(), 2)

        from apps.workshop_reporting.models import EmployeeWorkAssignment, PendingWorkReport, WageSchemeLine
        short_job = WageSchemeLine.objects.get(scheme__task_column__group_id=changed.data["data"]["id"],
                                                bom_component_identity_snapshot=short_pipe.component_identity)
        EmployeeWorkAssignment.objects.create(schedule_product=plan, work_item=short_job.work_item, employee=self.worker)
        next_price = self.client.get(root + "work-reports/price-context/", {
            "schedule_product_id": self.schedule_product.pk, "product_line_id": self.product_line.pk, "workshop_id": self.workshop.pk,
            "craft_id": self.craft.pk, "production_date": tomorrow})
        self.assertEqual(next_price.status_code, 200, next_price.data)
        short_row = next(row for row in next_price.data["data"]["lines"] if row["id"] == str(short_job.pk))
        self.assertEqual(short_row["assigned_employees"][0]["workshop_employee_id"], str(self.worker.pk))
        for line in WageSchemeLine.objects.filter(scheme__task_column__group_id=group):
            PendingWorkReport.objects.create(punch_id=uuid.uuid4(), assignment_id=uuid.uuid4(),
                employee=self.worker, work_date=timezone.localdate(), schedule_product=line.scheme.schedule_product,
                scheme_line=line, scheme_revision=line.scheme.revision, quantity=3,
                task_number=self.task.task_number, operation_name=line.operation_name_snapshot)
        pending_url = root + "pending-work-reports/groups/"
        pending, = self.client.get(pending_url).data["data"]
        confirmed = self.client.post(f"{pending_url}{self.task.pk}/confirm/",
            {"date": pending["work_date"], "row_ids": [r["id"] for r in pending["rows"]]},
            format="json", HTTP_IF_MATCH=pending["etag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(len(confirmed.data["data"]["reports"]), 1)
        combined = WorkReportLine.objects.get(report_id=confirmed.data["data"]["reports"][0]["id"])
        self.assertEqual((combined.quantity, combined.amount), (6, Decimal("14.07")))

    def test_operation_referenced_by_work_item_cannot_be_deleted(self):
        from apps.workshop_reporting.models import WorkItem
        item = WorkItem.objects.create(product_line=self.product_line, workshop=self.workshop,
                                       craft=self.craft, operation=self.operation, unit=self.unit,
                                       identity_key="delete-reference", display_name="有工价的工序")
        url = f"/api/v1/workshop-config/operations/{self.operation.pk}/"
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(self.client.delete(url, HTTP_IF_MATCH=detail["ETag"]).status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.operation.status, "ACTIVE")

    def test_cutting_group_price_and_withdrawal_keep_the_same_application(self):
        workshop, _ = Workshop.objects.get_or_create(name="车缝车间")
        craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=workshop, name="裁剪组测试",
            plan_category=PlanCategory.CUTTING,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=craft, craft_type_snapshot=CraftType.INTERNAL,
            craft_name_snapshot=craft.name, plan_category=PlanCategory.CUTTING,
        )
        operation = Operation.objects.create(
            operation_number="WG-GROUP", product_name="前侧片方案", craft=craft, name="裁剪",
        )
        section = BomSection.objects.create(bom=self.bom, line_number=2, section_type=BomSectionType.FABRIC, title="裁剪明细")
        part = BomLine.objects.create(section=section, line_number=1, part_name="布套", component_kind="SEWN_PART",
                                      parts_per_product=1, unit="套")
        front = BomLine.objects.create(section=section, line_number=2, part_name="前片", parent_part=part,
                                       component_kind="CUT_PIECE", pieces_per_part=1, unit="张")
        side = BomLine.objects.create(section=section, line_number=3, part_name="侧片", parent_part=part,
                                      component_kind="CUT_PIECE", pieces_per_part=2, unit="张")
        schemes = "/api/v1/workshop-reporting/wage-schemes/"
        line = {"craft_id": str(craft.pk), "operation_id": str(operation.pk), "display_name": "",
                "bom_line_ids": [str(front.pk), str(side.pk)], "declared_price": "2"}
        payload = {
            "product_line_id": str(self.product_line.pk), "schedule_product_id": str(self.schedule_product.pk),
            "workshop_id": str(workshop.pk), "craft_ids": [str(craft.pk)], "operation_product_name": "前侧片方案",
            "lines": [line],
        }
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            MigrationExecutor(connection).migrate([("workshop_reporting", "0016_wageschemeline_component_snapshots")])
            blocked = self.client.post(schemes, payload, format="json")
            self.assertEqual(blocked.status_code, 409, blocked.data)
            self.assertEqual(blocked.data["error"]["code"], "DATABASE_MIGRATION_REQUIRED")
            self.assertFalse(WageScheme.objects.filter(scope_craft=craft).exists())
            transaction.set_rollback(True)
        created = self.client.post(schemes, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        saved = created.data["data"]["lines"][0]
        self.assertEqual(saved["required_quantity"], "100.0000")
        self.assertEqual(saved["counting_mode"], "GROUP")
        self.assertEqual([item["quantity_per_group"] for item in saved["cutting_components"]], [1, 2])
        detail = f"{schemes}{created.data['data']['id']}/"
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        original_storage = ("workshop_reporting", "0017_cutting_groups_and_scheme_withdrawals")
        executor = MigrationExecutor(connection)
        old_apps = executor.migrate([original_storage]).apps
        old_line = old_apps.get_model("workshop_reporting", "WageSchemeLine").objects.get(pk=saved["id"])
        self.assertEqual(old_line.cutting_components, saved["cutting_components"])
        MigrationExecutor(connection).migrate([("workshop_reporting", "0018_wage_scheme_cutting_group_storage")])
        self.assertEqual(self.client.get(detail).data["data"]["lines"][0]["cutting_components"], saved["cutting_components"])
        submitted = self.client.post(f"{detail}submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertTrue(self.client.get(detail).data["data"]["can_withdraw"])
        approver = get_user_model().objects.create_superuser(username="wage-director", password="test")
        Employee.objects.create(user=approver, employee_code="WAGE-DIRECTOR", display_name="厂长")
        other = APIClient()
        other.force_authenticate(approver)
        forbidden = other.post(f"{detail}withdraw/", {}, format="json", HTTP_IF_MATCH=submitted["ETag"])
        self.assertEqual(forbidden.status_code, 403, forbidden.data)
        withdrawn = self.client.post(f"{detail}withdraw/", {}, format="json", HTTP_IF_MATCH=submitted["ETag"])
        self.assertEqual(withdrawn.status_code, 200, withdrawn.data)
        self.assertEqual(withdrawn.data["data"]["lines"][0]["id"], saved["id"])
        self.assertEqual(withdrawn.data["data"]["events"][-1]["action"], "WITHDRAWN")
        self.assertEqual(other.get(schemes, {"status": "PENDING_APPROVAL"}).data["meta"]["total"], 0)
        changed = self.client.patch(detail, {"lines": [{
            **line, "work_item_id": saved["work_item_id"], "declared_price": "2.5",
            "bom_line_ids": list(reversed(line["bom_line_ids"])),
        }]}, format="json", HTTP_IF_MATCH=withdrawn["ETag"])
        self.assertEqual(changed.status_code, 200, changed.data)
        resubmitted = self.client.post(f"{detail}submit/", {}, format="json", HTTP_IF_MATCH=changed["ETag"])
        self.assertEqual(resubmitted.status_code, 200, resubmitted.data)
        queue = other.get(schemes, {"status": "PENDING_APPROVAL"})
        self.assertEqual(queue.data["meta"]["total"], 1)
        self.assertEqual(queue.data["data"][0]["id"], created.data["data"]["id"])
        approved = other.post(f"{detail}approve/", {}, format="json", HTTP_IF_MATCH=resubmitted["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(approved.data["data"]["lines"][0]["declared_price"], "2.5000")
        self.assertEqual(approved.data["data"]["lines"][0]["work_item_id"], saved["work_item_id"])
        worker = production_employee(workshop=workshop, position="裁剪工", name="裁剪员工", is_supervisor=False)
        report_url = "/api/v1/workshop-reporting/work-reports/"
        report_payload = {
            "client_request_id": str(uuid.uuid4()), "production_date": str(timezone.localdate()),
            "schedule_product_id": str(self.schedule_product.pk), "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"], "lines": [{
                "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(worker.pk), "quantity": "10",
            }],
        }
        report = self.client.post(report_url, report_payload, format="json")
        self.assertEqual(report.status_code, 201, report.data)
        self.assertEqual(report.data["data"]["total_amount"], "25.00")
        self.assertEqual(report.data["data"]["lines"][0]["unit_name"], "组")
        today = timezone.localdate()
        next_day = str(today + timedelta(days=1))
        change = self.client.post(f"{detail}change/", {
            "product_line_id": str(self.product_line.pk), "schedule_product_id": str(self.schedule_product.pk),
            "workshop_id": str(workshop.pk), "craft_ids": [str(craft.pk)], "operation_product_name": "前侧片方案",
            "lines": [{**line, "work_item_id": saved["work_item_id"], "previous_price": "2.5", "declared_price": "2"}],
        }, format="json", HTTP_IF_MATCH=approved["ETag"])
        self.assertEqual(change.status_code, 201, change.data)
        change_url = f"{schemes}{change.data['data']['id']}/"
        sent = self.client.post(f"{change_url}submit/", {}, format="json", HTTP_IF_MATCH=change["ETag"])
        self.assertEqual(sent.status_code, 200, sent.data)
        amended = other.post(f"{change_url}approve/", {"effective_from": next_day},
                             format="json", HTTP_IF_MATCH=sent["ETag"])
        self.assertEqual(amended.status_code, 200, amended.data)
        new_price = amended.data["data"]
        next_report = self.client.post(report_url, {
            **report_payload, "client_request_id": str(uuid.uuid4()), "production_date": next_day,
            "scheme_id": new_price["id"], "scheme_revision": new_price["revision"],
            "lines": [{**report_payload["lines"][0], "scheme_line_id": new_price["lines"][0]["id"]}],
        }, format="json")
        self.assertEqual(next_report.status_code, 201, next_report.data)
        self.assertEqual(next_report.data["data"]["total_amount"], "20.00")
        historic = self.client.get(f"{report_url}{report.data['data']['id']}/").data["data"]["lines"][0]
        self.assertEqual((historic["unit_price"], historic["amount"]), ("2.5000", "25.00"))

    def cutting_task(self):
        from copy import copy

        workshop, _ = Workshop.objects.get_or_create(name="车缝车间")
        craft = Craft.objects.create(craft_type=CraftType.INTERNAL, workshop=workshop, name="整单裁剪",
                                     plan_category=PlanCategory.CUTTING)
        operation = Operation.objects.create(operation_number="WG-CUT-SET", product_name="裁剪方案",
                                             craft=craft, name="整套")
        self.product_line.color_name_snapshot, self.product_line.quantity = "藏青", 1800
        self.product_line.save(update_fields=["color_name_snapshot", "quantity"])
        self.schedule_product.planned_quantity = self.schedule_product.source_quantity_snapshot = 1800
        self.schedule_product.save(update_fields=["planned_quantity", "source_quantity_snapshot"])
        self.bom.order_quantity = 1800
        self.bom.save(update_fields=["order_quantity"])
        other = copy(self.product_line)
        other.pk, other.line_number, other.color_name_snapshot, other.quantity = uuid.uuid4(), 2, "深灰", 3200
        other.save(force_insert=True)
        plan = copy(self.schedule_product)
        plan.pk, plan.line_number, plan.product_line = uuid.uuid4(), 2, other
        plan.planned_quantity = plan.source_quantity_snapshot = 3200
        plan.save(force_insert=True)
        bom = copy(self.bom)
        bom.pk, bom.product_line, bom.bom_number, bom.order_quantity = uuid.uuid4(), other, "BOM-WG-GRAY", 3200
        bom.save(force_insert=True)
        pieces = []
        for product, source, spec in ((self.schedule_product, self.bom, "未知"), (plan, bom, "同色")):
            ProductionScheduleProductCraft.objects.create(schedule_product=product, craft=craft,
                craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=craft.name, plan_category=PlanCategory.CUTTING)
            section = BomSection.objects.create(bom=source, line_number=2, section_type=BomSectionType.FABRIC, title="裁剪明细")
            part = BomLine.objects.create(section=section, line_number=1, part_name="布套", component_kind="SEWN_PART",
                                          parts_per_product=1, unit="套")
            for number, name, specification in ((2, "布面", ""), (3, "扶手内衬布", spec)):
                pieces.append(BomLine.objects.create(section=section, line_number=number, part_name=name, parent_part=part,
                    component_kind="CUT_PIECE", specification=specification, pieces_per_part=number - 1, unit="片"))
        payload = {
            "task_scope": True, "task_member_ids": [str(self.schedule_product.pk), str(plan.pk)],
            "schedule_product_id": str(self.schedule_product.pk), "product_line_id": str(self.product_line.pk),
            "workshop_id": str(workshop.pk), "craft_ids": [str(craft.pk)], "operation_product_name": operation.product_name,
            "lines": [{"craft_id": str(craft.pk), "operation_id": str(operation.pk), "display_name": "",
                       "counting_mode": "GROUP", "declared_price": "0.5"}],
        }
        return payload, plan, craft, pieces

    def test_cutting_task_matches_each_color_once_through_approval_and_team_report(self):
        payload, plan, craft, (seat, navy, gray_seat, gray) = self.cutting_task()
        root = "/api/v1/workshop-reporting/"
        schemes = root + "wage-schemes/"
        line, = payload["lines"]
        line["bom_line_ids"] = [str(piece.pk) for piece in (gray, seat, navy)]
        created = self.client.post(schemes, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"{schemes}{created.data['data']['id']}/"
        saved, = self.client.get(detail).data["data"]["lines"]
        self.assertEqual([p["quantity"] for p in saved["source_products"]], [1800, 3200])
        self.assertEqual(Decimal(saved["required_quantity"]), 5000)
        self.assertEqual(Decimal(saved["estimated_amount"]), 2500)
        self.assertEqual([part.get("source_label") for part in saved["cutting_components"]], ["深灰", None, "藏青"])
        self.assertEqual([part["component_identity"] for part in saved["cutting_components"]],
                         [str(piece.component_identity) for piece in (gray, seat, navy)])
        context = self.client.get(root + "context/", {"task_scope": "1", "schedule_product_id": plan.pk,
                                  "craft_id": craft.pk, "group_id": created.data["data"]["id"]}).data["data"]
        options = {item["component_identity"]: item["id"] for item in context["bom_items"]}
        line["bom_line_ids"] = [options[item["component_identity"]] for item in saved["cutting_components"]]
        line["work_item_id"] = saved["work_item_id"]
        edited = self.client.patch(detail, payload, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(edited.status_code, 200, edited.data)
        waiting = self.client.post(detail + "submit/", {}, format="json", HTTP_IF_MATCH=edited["ETag"])
        self.assertEqual(waiting.status_code, 200, waiting.data)
        self.assertEqual(waiting.data["data"]["lines"][0]["cutting_components"], saved["cutting_components"])
        # 同一选项原来两色共用，送审后其中一色加工要求变化仍需重新核对。
        BomLine.objects.filter(pk=gray_seat.pk).update(pieces_per_part=3)
        blocked = self.client.post(detail + "approve/", {}, format="json", HTTP_IF_MATCH=waiting["ETag"])
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertFalse(WageScheme.objects.filter(status="APPROVED").exists())
        BomLine.objects.filter(pk=gray_seat.pk).update(pieces_per_part=1)
        approved = self.client.post(detail + "approve/", {}, format="json", HTTP_IF_MATCH=waiting["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(Decimal(approved.data["data"]["estimated_total"]), 2500)
        history = self.client.get(schemes + "history-schemes/", {"workshop_id": craft.workshop_id})
        self.assertEqual(history.status_code, 200, history.data)
        previous, = history.data["data"]
        self.assertEqual(previous["lines"][0]["cutting_components"], saved["cutting_components"])
        reports = root + "work-reports/"
        today = timezone.localdate().isoformat()
        price = self.client.get(reports + "price-context/", {"schedule_product_id": plan.pk,
            "product_line_id": plan.product_line_id, "workshop_id": craft.workshop_id, "craft_id": craft.pk,
            "production_date": today})
        self.assertEqual(price.status_code, 200, price.data)
        wage = price.data["data"]
        work, = wage["lines"]
        self.assertEqual(work["cutting_components"], saved["cutting_components"])
        self.assertEqual(Decimal(work["required_quantity"]), 5000)
        workers = [production_employee(workshop=craft.workshop, position="裁剪工", name=name, is_supervisor=False)
                   for name in ("主裁", "副裁")]
        report = {"schedule_product_id": str(plan.pk), "scheme_id": wage["id"], "scheme_revision": wage["revision"],
                  "production_date": today, "client_request_id": str(uuid.uuid4()), "confirm_plan_completion": True,
                  "lines": [{"scheme_line_id": work["id"], "workshop_employee_id": str(worker.pk), "quantity": qty}
                            for worker, qty in zip(workers, ("2000", "3000"))]}
        for _ in range(2):
            response = self.client.post(reports, report, format="json")
            self.assertIn(response.status_code, (201, 200), response.data)
        self.assertEqual(WorkReport.objects.get().total_amount, Decimal("2500"))
        self.assertCountEqual(WorkReportLine.objects.values_list("amount", flat=True), [1000, 1500])
        done, = self.client.get(detail).data["data"]["lines"]
        self.assertEqual((Decimal(done["completed_quantity"]), Decimal(done["completed_amount"])), (5000, 2500))

    def test_cutting_task_disjoint_pieces_use_only_the_matching_bom(self):
        from ..models import WageSchemeLineCuttingGroup
        payload, _, _, (_, navy, _, gray) = self.cutting_task()
        payload["lines"][0]["bom_line_ids"] = [str(gray.pk), str(navy.pk)]
        url = "/api/v1/workshop-reporting/wage-schemes/"
        result = self.client.post(url, payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        item, = result.data["data"]["lines"]
        self.assertEqual(Decimal(item["required_quantity"]), 5000)
        self.assertEqual([part["source_label"] for part in item["cutting_components"]], ["深灰", "藏青"])
        actual = WageSchemeLineCuttingGroup.objects.order_by("line__scheme__product_line__line_number")
        self.assertEqual([[part["component_identity"] for part in group.components] for group in actual],
                         [[str(navy.component_identity)], [str(gray.component_identity)]])

    def test_cutting_task_keeps_single_color_scope_and_rejects_invalid_selections(self):
        payload, plan, _, (seat, navy, gray_seat, gray) = self.cutting_task()
        url = "/api/v1/workshop-reporting/wage-schemes/"
        line, = payload["lines"]
        for pieces in ((seat, gray_seat), (seat, navy, gray_seat)):
            line["bom_line_ids"] = [str(piece.pk) for piece in pieces]
            response = self.client.post(url, payload, format="json")
            self.assertEqual(response.status_code, 400, response.data)
        BomLine.objects.filter(pk=gray.pk).update(unit="")
        line["bom_line_ids"] = [str(seat.pk), str(gray.pk)]
        invalid = self.client.post(url, payload, format="json")
        self.assertEqual(invalid.status_code, 400, invalid.data)
        self.assertIn("缺少计数单位", str(invalid.data))
        self.assertFalse(WageScheme.objects.exists())
        BomLine.objects.filter(pk=gray.pk).update(unit="片")
        line["bom_line_ids"] = [str(gray.pk)]
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(WageScheme.objects.get().schedule_product_id, plan.pk)
        self.assertEqual(Decimal(response.data["data"]["lines"][0]["required_quantity"]), 3200)

    def test_cutting_choice_groups_names_without_losing_member_ids_or_quantities(self):
        payload, plan, craft, (_, navy, _, gray) = self.cutting_task()
        root = "/api/v1/workshop-reporting/"
        context = self.client.get(root + "context/", {"task_scope": "1", "schedule_product_id": plan.pk,
                                                       "craft_id": craft.pk}).data["data"]
        pieces = [row for row in context["bom_items"] if row["name"] == "扶手内衬布"]
        expected = {"label": "扶手内衬布（藏青、深灰）", "ids": [str(navy.pk), str(gray.pk)]}
        self.assertEqual([row["cutting_choice"] for row in pieces], [expected, expected])
        mobile = self.client.get(root + "wage-schemes/mobile-form/", {
            "schedule_product_id": plan.pk, "craft_id": craft.pk,
        }).data["data"]
        self.assertEqual([row["cutting_choice"] for row in mobile["bom_options"] if "cutting_choice" in row],
                         [expected, expected])
        payload["lines"][0]["bom_line_ids"] = expected["ids"]
        created = self.client.post(root + "wage-schemes/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        line, = created.data["data"]["lines"]
        self.assertEqual(Decimal(line["required_quantity"]), 5000)
        self.assertEqual(Decimal(line["estimated_amount"]), 2500)
        self.assertEqual(len(line["cutting_components"]), 2)
        summary, = line["cutting_summary"]
        self.assertEqual((summary["name"], summary["quantity_per_group"], summary["unit"]), ("扶手内衬布", 2, "片"))

    def test_sewing_task_groups_names_but_retains_each_bom_quantity(self):
        payload, plan, cutting, (seat, _, other_seat, _) = self.cutting_task()
        workshop = cutting.workshop
        craft = Craft.objects.create(craft_type=CraftType.INTERNAL, workshop=workshop, name="同名车缝",
                                     plan_category=PlanCategory.SEWING)
        unit, _ = ProductionUnit.objects.get_or_create(unit_name="套", catalog_owner=None, defaults={"unit_code": "WG-SET"})
        operation = Operation.objects.create(operation_number="WG-SEW-NAMES", product_name="车缝方案",
                                             craft=craft, name="修边", reporting_unit=unit)
        for product in (self.schedule_product, plan):
            ProductionScheduleProductCraft.objects.create(schedule_product=product, craft=craft,
                craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=craft.name, plan_category=craft.plan_category)
        BomLine.objects.filter(pk=seat.parent_part_id).update(specification="未知")
        BomLine.objects.filter(pk=other_seat.parent_part_id).update(specification="大号", parts_per_product=2)
        root = "/api/v1/workshop-reporting/"
        query = {"schedule_product_id": plan.pk, "craft_id": craft.pk}
        context = self.client.get(root + "context/", {**query, "task_scope": "1"}).data["data"]
        option, = [row for row in context["bom_items"] if row["component_kind"] == "SEWN_PART"]
        self.assertEqual(option["display_label"], "布套（藏青、深灰）")
        variant, = option["variants"]
        self.assertEqual(variant["label"], "布套")
        self.assertEqual([row["color"] for row in variant["products"]], ["藏青", "深灰"])
        self.assertEqual({row["id"]: row["quantity"] for row in variant["products"]}, option["task_quantities"])
        self.assertEqual(option["internal_sewing_quantity"], 1800 + 3200 * 2)
        schemes = root + "wage-schemes/"
        mobile, = self.client.get(schemes + "mobile-form/", query).data["data"]["bom_options"]
        self.assertEqual(mobile["name"], option["display_label"])
        self.assertEqual(Decimal(mobile["required_quantity"]), 8200)
        line = {"craft_id": str(craft.pk), "operation_id": str(operation.pk), "declared_price": "0.5",
                "counting_mode": "SET", "bom_line_id": option["id"], "display_name": option["label"]}
        payload.update(craft_ids=[str(craft.pk)], operation_product_name=operation.product_name, lines=[line])
        created = self.client.post(schemes, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"{schemes}{created.data['data']['id']}/"
        saved, = created.data["data"]["lines"]
        self.assertEqual(saved["display_name"], "布套")
        self.assertEqual(saved["order_quantity"], 5000)
        self.assertEqual(Decimal(saved["required_quantity"]), 8200)
        self.assertCountEqual(WageSchemeLine.objects.values_list("bom_component_identity_snapshot", "required_quantity_snapshot"),
                              [(seat.parent_part.component_identity, 1800), (other_seat.parent_part.component_identity, 6400)])
        line["work_item_id"] = saved["work_item_id"]
        updated = self.client.patch(detail, payload, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(updated.status_code, 200, updated.data)
        pending = self.client.post(detail + "submit/", {}, format="json", HTTP_IF_MATCH=updated["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        approved = self.client.post(detail + "approve/", {}, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(Decimal(approved.data["data"]["estimated_total"]), 4100)
        reports = root + "work-reports/"
        today = timezone.localdate().isoformat()
        current = self.client.get(reports + "price-context/", {
            **query, "product_line_id": plan.product_line_id, "workshop_id": workshop.pk, "production_date": today})
        self.assertEqual(current.status_code, 200, current.data)
        wage = current.data["data"]
        job, = wage["lines"]
        self.assertEqual(Decimal(job["required_quantity"]), 8200)
        worker = production_employee(workshop=workshop, position="车缝工", name="缝制甲", is_supervisor=False)
        report = {"schedule_product_id": str(plan.pk), "scheme_id": wage["id"], "scheme_revision": wage["revision"],
                  "production_date": today, "client_request_id": str(uuid.uuid4()),
                  "lines": [{"scheme_line_id": job["id"], "workshop_employee_id": str(worker.pk), "quantity": "100"}]}
        for _ in range(2):
            response = self.client.post(reports, report, format="json")
            self.assertIn(response.status_code, (201, 200), response.data)
        self.assertEqual(WorkReportLine.objects.get().amount, Decimal("50"))

    def check_task_team_report(self, category):
        from copy import copy

        assembly = category == PlanCategory.ASSEMBLY
        workshop, _ = Workshop.objects.get_or_create(name="装配车间" if assembly else "车缝车间")
        craft = Craft.objects.create(craft_type=CraftType.INTERNAL, workshop=workshop, name="整单多人测试",
                                     plan_category=category)
        unit, _ = ProductionUnit.objects.get_or_create(unit_name="套", catalog_owner=None, defaults={"unit_code": "WG-SET"})
        operation = Operation.objects.create(operation_number="WG-MULTI", product_name="整单试件", craft=craft,
            name="组装" if assembly else "包边", reporting_unit=None if assembly else unit)
        people = [production_employee(workshop=workshop, position="操作工", name=name, is_supervisor=False)
                  for name in ("组员甲", "组员乙")]
        other = copy(self.product_line)
        other.pk, other.color_name_snapshot, other.line_number = uuid.uuid4(), "藏青", 2
        other.save(force_insert=True)
        plan = copy(self.schedule_product)
        plan.pk, plan.product_line, plan.line_number = uuid.uuid4(), other, 2
        plan.save(force_insert=True)
        bom = copy(self.bom)
        bom.pk, bom.product_line, bom.bom_number = uuid.uuid4(), other, "BOM-WG-SECOND"
        bom.save(force_insert=True)
        line = {"craft_id": str(craft.pk), "operation_id": str(operation.pk),
                "display_name": "组装" if assembly else "椅套", "declared_price": "0.20"}
        for product, source in ((self.schedule_product, self.bom), (plan, bom)):
            ProductionScheduleProductCraft.objects.create(schedule_product=product, craft=craft,
                craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=craft.name, plan_category=category)
            if not assembly:
                section = BomSection.objects.create(bom=source, line_number=2, section_type=BomSectionType.FABRIC, title="裁剪明细")
                part = BomLine.objects.create(section=section, line_number=1, part_name="椅套",
                    component_kind="SEWN_PART", parts_per_product=1, unit="套")
                BomLine.objects.create(section=section, line_number=2, part_name="椅面",
                    component_kind="CUT_PIECE", parent_part=part, pieces_per_part=2, unit="片")
                if source == self.bom:
                    line.update(bom_line_id=str(part.pk), counting_mode="SET")
        root = "/api/v1/workshop-reporting/"
        members = [str(self.schedule_product.pk), str(plan.pk)]
        payload = {**self.scheme_payload(), "workshop_id": str(workshop.pk), "craft_ids": [str(craft.pk)],
                   "task_scope": True, "task_member_ids": members, "operation_product_name": "整单试件", "lines": [line]}
        created = self.client.post(root + "wage-schemes/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        url = f"{root}wage-schemes/{created.data['data']['id']}/"
        submitted = self.client.post(url + "submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        approved = self.client.post(url + "approve/", {}, format="json", HTTP_IF_MATCH=submitted["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        reports = root + "work-reports/"
        today = timezone.localdate().isoformat()
        price = self.client.get(reports + "price-context/", {"schedule_product_id": plan.pk, "product_line_id": other.pk,
            "workshop_id": workshop.pk, "craft_id": craft.pk, "production_date": today})
        self.assertEqual(price.status_code, 200, price.data)
        wage = price.data["data"]
        self.assertCountEqual(wage["task_member_ids"], members)
        work, = wage["lines"]
        self.assertEqual([p["quantity"] for p in work["source_products"]], [100, 100])
        self.assertEqual(Decimal(work["required_quantity"]), 200)
        selected = [{"workshop_employee_id": str(person.pk), "production_line": i + 1 if assembly else None}
                    for i, person in enumerate(people)]
        report = {"schedule_product_id": str(plan.pk), "scheme_id": wage["id"], "scheme_revision": wage["revision"],
                  "production_date": today, "client_request_id": str(uuid.uuid4()),
                  "assignment_changes": [{"scheme_line_id": work["id"], "previous": [], "selected": selected}],
                  "lines": [{**person, "scheme_line_id": work["id"], "quantity": quantity}
                            for person, quantity in zip(selected, ("60", "50"))]}
        for _ in range(2):
            saved = self.client.post(reports, report, format="json")
            self.assertIn(saved.status_code, (200, 201), saved.data)
        self.assertEqual(WorkReport.objects.get().total_amount, Decimal("22.00"))
        self.assertEqual(list(WorkReportLine.objects.order_by("line_number").values_list("quantity", flat=True)), [60, 50])
        report["client_request_id"] = str(uuid.uuid4())
        report.pop("assignment_changes")
        excessive = self.client.post(reports, report, format="json")
        self.assertEqual(excessive.status_code, 400, excessive.data)
        self.assertIn("超出 20", str(excessive.data))

    def test_sewing_task_report_counts_two_workers_once(self):
        self.check_task_team_report(PlanCategory.SEWING)

    def test_assembly_task_report_counts_two_workers_once(self):
        self.check_task_team_report(PlanCategory.ASSEMBLY)

    def test_assembly_team_counts_and_last_successful_roster(self):
        from apps.inventory.assembly_reporting_limits import assembly_reporting_limit

        workshop, _ = Workshop.objects.get_or_create(name="装配车间")
        craft = Craft.objects.create(craft_type=CraftType.INTERNAL, workshop=workshop, name="组装测试",
                                     plan_category=PlanCategory.ASSEMBLY)
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=craft, craft_type_snapshot=CraftType.INTERNAL,
            craft_name_snapshot=craft.name, plan_category=PlanCategory.ASSEMBLY,
        )
        operation = Operation.objects.create(
            operation_number="WG-ASSEMBLY-TEAM", product_name="装配队组", craft=craft, name="组装",
        )
        worker_a, worker_b = [
            production_employee(workshop=workshop, position="装配工", name=name, is_supervisor=False)
            for name in ("组员甲", "组员乙")
        ]
        schemes = "/api/v1/workshop-reporting/wage-schemes/"
        created = self.client.post(schemes, {
            **self.scheme_payload(), "workshop_id": str(workshop.pk), "craft_ids": [str(craft.pk)],
            "operation_product_name": "装配队组", "lines": [{
                "craft_id": str(craft.pk), "operation_id": str(operation.pk), "display_name": "组装",
                "declared_price": "2",
            }],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"{schemes}{created.data['data']['id']}/"
        submitted = self.client.post(f"{detail}submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        approved = self.client.post(f"{detail}approve/", {}, format="json", HTTP_IF_MATCH=submitted["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        scheme = approved.data["data"]
        today = timezone.localdate().isoformat()
        reports = "/api/v1/workshop-reporting/work-reports/"
        payload = {
            "client_request_id": str(uuid.uuid4()), "production_date": today,
            "schedule_product_id": str(self.schedule_product.pk), "scheme_id": scheme["id"],
            "scheme_revision": scheme["revision"], "confirm_plan_completion": True,
            "lines": [{"scheme_line_id": scheme["lines"][0]["id"], "workshop_employee_id": str(worker.pk),
                       "production_line": index, "quantity": "60"} for index, worker in enumerate((worker_a, worker_b), 1)],
        }
        rejected = self.client.post(reports, payload, format="json")
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertIn("超出 20", str(rejected.data))
        payload["lines"][1]["quantity"] = "40"
        saved = self.client.post(reports, payload, format="json")
        self.assertEqual(saved.status_code, 201, saved.data)
        self.assertEqual([line["amount"] for line in saved.data["data"]["lines"]], ["120.00", "80.00"])
        self.assertEqual(assembly_reporting_limit(self.product_line)["reported_minimum"], 100)
        context = self.client.get(f"{reports}price-context/", {
            "product_line_id": self.product_line.pk, "schedule_product_id": self.schedule_product.pk,
            "workshop_id": workshop.pk, "craft_id": craft.pk, "production_date": today,
        })
        line = context.data["data"]["lines"][0]
        self.assertEqual(line["cumulative_quantity"], "100.0000")
        self.assertEqual(line["last_employees"], [
            {"workshop_employee_id": str(worker_a.pk), "production_line": 1},
            {"workshop_employee_id": str(worker_b.pk), "production_line": 2},
        ])

    def test_scheme_approval_defaults_to_server_date_when_date_is_omitted(self):
        created = self.client.post("/api/v1/workshop-reporting/wage-schemes/", self.scheme_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        submitted = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/submit/",
            {}, format="json", HTTP_IF_MATCH=created["ETag"],
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)

        approved = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/approve/",
            {}, format="json", HTTP_IF_MATCH=submitted["ETag"],
        )

        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(approved.data["data"]["effective_from"], timezone.localdate())

    def test_scheme_approval_and_report_are_real_and_idempotent(self):
        approved = self.create_approved_scheme()
        self.assertRegex(approved.data["data"]["scheme_number"], r"^GJ-\d{6}-\d{6,}$")
        self.assertEqual(approved.data["data"]["lines"][0]["production_description"], "按定位线精准下料")
        self.assertEqual(approved.data["data"]["lines"][0]["note"], "首件确认后批量制作")
        request_id = str(uuid.uuid4())
        payload = {
            "client_request_id": request_id, "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk), "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"],
            "lines": [{
                "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(self.worker.pk), "quantity": "150.0000",
            }],
        }
        first = self.client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["data"]["total_amount"], "351.75")
        self.assertEqual(WorkReport.objects.count(), 1)
        repeated = self.client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json")
        self.assertEqual(repeated.status_code, 201, repeated.data)
        self.assertEqual(WorkReport.objects.count(), 1)
        changed = {**payload, "lines": [{**payload["lines"][0], "quantity": "151.0000"}]}
        conflict = self.client.post("/api/v1/workshop-reporting/work-reports/", changed, format="json")
        self.assertEqual(conflict.status_code, 409, conflict.data)
        line = WorkReportLine.objects.get()
        self.assertEqual(line.unit_price_snapshot, Decimal("2.3450"))
        self.assertEqual(line.quantity, Decimal("150.0000"))
        self.assertEqual(line.order_quantity_snapshot, self.product_line.quantity)
        report = WorkReport.objects.get()
        self.assertEqual(report.task_number_snapshot, "HT-WG-001")
        self.assertEqual(report.product_name_snapshot, "工价测试产品")
        self.task.task_number = "HT-WG-CHANGED"
        self.task.save(update_fields=["task_number", "updated_at"])
        self.employee.display_name = "已改名管理员"
        self.employee.save(update_fields=["display_name", "updated_at"])
        detail = self.client.get(f"/api/v1/workshop-reporting/work-reports/{report.pk}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["data"]["production_task"]["task_number"], "HT-WG-001")
        self.assertEqual(detail.data["data"]["product"]["name"], "工价测试产品")
        self.assertEqual(detail.data["data"]["recorder"], "工价测试管理员")
        reports = self.client.get("/api/v1/workshop-reporting/work-reports/", {
            "schedule_product_id": str(self.schedule_product.pk),
        })
        self.assertEqual(reports.status_code, 200, reports.data)
        self.assertEqual(reports.data["data"][0]["product"]["code"], "WG-CODE")
        self.assertEqual(reports.data["data"][0]["lines"][0]["cutting_length_mm"], 500)

    def test_existing_work_plan_reports_with_legacy_wage_schema(self):
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        MigrationExecutor(connection).migrate([("workshop_reporting", "0016_wageschemeline_component_snapshots")])
        scheme = self.create_approved_scheme().data["data"]
        date = timezone.localdate().isoformat()
        product_id = str(self.schedule_product.pk)
        api = "/api/v1/workshop-reporting/"
        report_payload = {
            "client_request_id": str(uuid.uuid4()), "production_date": date,
            "schedule_product_id": product_id, "scheme_id": scheme["id"], "scheme_revision": scheme["revision"],
            "lines": [{
                "scheme_line_id": scheme["lines"][0]["id"], "workshop_employee_id": str(self.worker.pk), "quantity": "1",
            }],
        }
        with CaptureQueriesContext(connection) as queries:
            status = self.client.get(f"{api}plan-wage-statuses/", {
                "schedule_product_ids": product_id, "plan_category": self.craft.plan_category, "production_date": date,
            })
            self.assertEqual(status.status_code, 200, status.data)
            self.assertTrue(status.data["data"][0]["can_report"], status.data)
            price = self.client.get(f"{api}work-reports/price-context/", {
                "product_line_id": str(self.product_line.pk), "schedule_product_id": product_id,
                "workshop_id": str(self.workshop.pk), "craft_id": str(self.craft.pk), "production_date": date,
            })
            self.assertEqual(price.status_code, 200, price.data)
            self.assertEqual(price.data["data"]["lines"][0]["cutting_components"], [])
            wage_detail = self.client.get(f"{api}wage-schemes/{scheme['id']}/")
            self.assertEqual(wage_detail.status_code, 200, wage_detail.data)
            report = self.client.post(f"{api}work-reports/", report_payload, format="json")
            self.assertEqual(report.status_code, 201, report.data)
            self.assertEqual(report.data["data"]["total_amount"], "2.35")
            detail = self.client.get(f"{api}work-reports/{report.data['data']['id']}/")
            self.assertEqual(detail.status_code, 200, detail.data)
        self.assertFalse(any("workshop_wage_scheme_cutting_group" in query["sql"] for query in queries))

    def test_legacy_wage_application_can_be_withdrawn_edited_and_resubmitted(self):
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        MigrationExecutor(connection).migrate([("workshop_reporting", "0016_wageschemeline_component_snapshots")])
        schemes = "/api/v1/workshop-reporting/wage-schemes/"
        created = self.client.post(schemes, self.scheme_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        path = f"{schemes}{created.data['data']['id']}/"
        submitted = self.client.post(f"{path}submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        withdrawn = self.client.post(f"{path}withdraw/", {}, format="json", HTTP_IF_MATCH=submitted["ETag"])
        self.assertEqual(withdrawn.status_code, 200, withdrawn.data)
        self.assertEqual(withdrawn.data["data"]["lines"][0]["id"], created.data["data"]["lines"][0]["id"])
        lines = self.scheme_payload()["lines"]
        lines[0]["declared_price"] = "2.5"
        edited = self.client.patch(path, {"lines": lines}, format="json", HTTP_IF_MATCH=withdrawn["ETag"])
        self.assertEqual(edited.status_code, 200, edited.data)
        resubmitted = self.client.post(f"{path}submit/", {}, format="json", HTTP_IF_MATCH=edited["ETag"])
        self.assertEqual(resubmitted.status_code, 200, resubmitted.data)
        self.assertEqual(resubmitted.data["data"]["lines"][0]["declared_price"], "2.5000")

    def test_reporting_context_includes_readonly_production_order(self):
        response = self.client.get(
            "/api/v1/workshop-reporting/context/",
            {"schedule_product_id": str(self.schedule_product.pk)},
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["schedule_product"]["order_number"], "WG-ORDER-001")
        self.assertEqual(response.data["data"]["schedule_product"]["product_code"], self.product_line.product_code_snapshot)
        self.assertEqual(response.data["data"]["schedule_product"]["product_specification"], self.product_line.specification_snapshot)
        self.assertEqual(response.data["data"]["schedule_product"]["product_color"], self.product_line.color_name_snapshot)
        listed = next(
            item for item in response.data["data"]["schedule_products"]
            if item["id"] == str(self.schedule_product.pk)
        )
        self.assertEqual(listed["order_number"], "WG-ORDER-001")
        self.assertEqual(listed["product_code"], self.product_line.product_code_snapshot)

    def test_mobile_wage_form_previews_quantities_and_shows_pending_after_submission(self):
        ProductionSchedule.objects.filter(pk=self.schedule.pk).update(created_at=datetime(2026, 1, 23, 16, 30, tzinfo=UTC))
        base = "/api/v1/workshop-reporting/wage-schemes/"
        query = {"task_number": self.task.task_number.lower()}
        pending = self.client.get(base + "mobile-targets/", {"page_size": 1})
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertEqual(pending.data["meta"]["total"], 1)
        self.assertEqual(pending.data["data"][0]["schedule_date"], "2026-01-24")
        self.assertIsNone(pending.data["data"][0]["scheme"])
        self.assertEqual(self.client.get(base + "mobile-targets/", {"task_number": "HT-WG"}).data["data"], [])
        targets = self.client.get(base + "mobile-targets/", query)
        self.assertEqual(targets.status_code, 200, targets.data)
        target, = targets.data["data"]
        self.assertEqual(target["task_number"], self.task.task_number)
        self.assertEqual(target["schedule_date"], "2026-01-24")
        self.assertEqual(target["product_line_id"], str(self.product_line.pk))
        self.assertIsNone(target["scheme"])

        form = self.client.get(base + "mobile-form/", {
            "schedule_product_id": target["schedule_product_id"], "craft_id": target["craft_id"],
        })
        self.assertEqual(form.status_code, 200, form.data)
        self.assertEqual(form.data["data"]["operations"][0]["id"], str(self.operation.pk))
        part, = form.data["data"]["bom_options"]
        self.assertEqual(part["id"], str(self.metal_bom_line.pk))
        self.assertEqual(part["required_quantity"], "200.0000")
        self.assertFalse(form.data["data"]["requires_product_name"])

        created = self.client.post(base, self.scheme_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        scheme_id = created.data["data"]["id"]
        draft = self.client.get(base + "mobile-targets/", query).data["data"][0]["scheme"]
        self.assertEqual(draft["id"], scheme_id)
        self.assertTrue(draft["can_edit"])
        self.assertEqual(self.client.get(base + "mobile-targets/").data["data"][0]["scheme"], draft)

        submitted = self.client.post(
            f"{base}{scheme_id}/submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"],
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        target, = self.client.get(base + "mobile-targets/", query).data["data"]
        self.assertEqual(target["scheme"]["id"], scheme_id)
        self.assertEqual(target["scheme"]["status"], WageSchemeStatus.PENDING_APPROVAL)
        self.assertFalse(target["scheme"]["can_edit"])
        self.assertEqual(self.client.get(base + "mobile-targets/").data["data"], [])

    @override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_mobile_wage_targets_require_both_create_and_submit_in_the_same_workshop(self):
        other_workshop, _ = Workshop.objects.get_or_create(name="装配车间")
        other_craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=other_workshop, name="工价权限测试装配", plan_category=PlanCategory.ASSEMBLY,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=other_craft, craft_type_snapshot=CraftType.INTERNAL,
            craft_name_snapshot=other_craft.name, plan_category=PlanCategory.ASSEMBLY,
        )
        user = get_user_model().objects.create_user(username="mobile-wage-supervisor")
        employee = Employee.objects.create(user=user, employee_code="MOBILE-WAGE", display_name="工价测试班组长")
        group = Group.objects.create(name="工价测试班组长")
        role = RoleProfile.objects.create(role_code="MOBILE_WAGE", display_name="工价测试班组长", auth_group=group)
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        for code, workshops in {
            "view_wagescheme": [self.workshop, other_workshop],
            "add_wagescheme": [self.workshop, other_workshop],
            "submit_wagescheme": [self.workshop],
        }.items():
            permission = Permission.objects.get(content_type__app_label="workshop_reporting", codename=code)
            group.permissions.add(permission)
            grant = RoleActionGrant.objects.create(role=role, permission=permission, scope="WORKSHOP")
            for workshop in workshops:
                RoleGrantResource.objects.create(grant=grant, workshop=workshop)
        self.client.force_authenticate(user)
        base = "/api/v1/workshop-reporting/wage-schemes/"
        response = self.client.get(base + "mobile-targets/", {"task_number": self.task.task_number})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([item["craft_id"] for item in response.data["data"]], [str(self.craft.pk)])
        listed = self.client.get(base + "mobile-targets/")
        self.assertEqual(listed.status_code, 200, listed.data)
        self.assertEqual([item["craft_id"] for item in listed.data["data"]], [str(self.craft.pk)])
        forbidden = self.client.get(base + "mobile-form/", {
            "schedule_product_id": str(self.schedule_product.pk), "craft_id": str(other_craft.pk),
        })
        self.assertEqual(forbidden.status_code, 404, forbidden.data)
        created = self.client.post(base, self.scheme_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(self.client.get(base + "mobile-targets/").data["data"], [])
        submitted = self.client.post(
            f"{base}{created.data['data']['id']}/submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"],
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertEqual(submitted.data["data"]["status"], WageSchemeStatus.PENDING_APPROVAL)

    def test_metal_context_uses_all_craft_operations_and_verified_bom_parts(self):
        other_operation = Operation.objects.create(
            operation_number="WG-OP-002", product_name="另一个目录品名", craft=self.craft,
            name="弯管", reporting_unit=self.unit,
        )
        BomLine.objects.create(
            section=self.bom_profile_section, line_number=2,
            part_name="前脚管", material="铁-中光", specification="20*1.0*500",
            cutting_length_mm=500, pieces_per_product=3, pieces_per_bar=10,
            raw_bar_length_m="6.00", suggested_bar_count=30, suggested_purchase_meters="180.00",
        )

        context = self.client.get(
            "/api/v1/workshop-reporting/context/",
            {"schedule_product_id": str(self.schedule_product.pk)},
        )

        self.assertEqual(context.status_code, 200, context.data)
        selected_craft = next(item for item in context.data["data"]["crafts"] if item["id"] == str(self.craft.pk))
        self.assertEqual(selected_craft["plan_category"], PlanCategory.METAL)
        self.assertEqual(
            context.data["data"]["schedule_product"]["order_quantity"],
            str(self.schedule_product.source_quantity_snapshot),
        )
        selected_bom = next(
            item for item in context.data["data"]["bom_items"]
            if item["id"] == str(self.metal_bom_line.pk)
        )
        self.assertEqual(selected_bom["label"], "前脚管-铁-20*1.0*500")
        self.assertEqual(selected_bom["display_label"], "前脚管-铁-20*1.0*500-500mm")
        self.assertEqual(selected_bom["material"], "铁")
        self.assertEqual(
            sorted(item["label"] for item in context.data["data"]["bom_items"]),
            ["前脚管-铁-20*1.0*500", "前脚管-铁-中光-20*1.0*500"],
        )
        self.assertEqual(selected_bom["pieces_per_product"], 2)
        self.assertEqual(selected_bom["source_type"], PlanCategory.METAL)
        self.assertEqual(selected_bom["component_kind"], "")
        self.assertIn("parts_per_product", selected_bom)
        self.assertIn("pieces_per_part", selected_bom)

        payload = self.scheme_payload()
        payload.pop("operation_product_name")
        payload["lines"][0]["operation_id"] = str(other_operation.pk)
        payload["lines"][0]["display_name"] = "前脚管-铁-20*1.0*500"
        created = self.client.post("/api/v1/workshop-reporting/wage-schemes/", payload, format="json")

        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["data"]["operation_product_name"], self.craft.name)
        self.assertEqual(created.data["data"]["lines"][0]["operation_id"], str(other_operation.pk))
        self.assertEqual(created.data["data"]["lines"][0]["display_name"], "前脚管-铁-20*1.0*500")
        self.assertEqual(created.data["data"]["lines"][0]["display_label"], "前脚管-铁-20*1.0*500-500mm")
        self.assertEqual(created.data["data"]["lines"][0]["cutting_length_mm"], 500)
        self.assertEqual(created.data["data"]["lines"][0]["required_quantity"], "200.0000")

    def test_metal_scheme_rejects_name_outside_verified_bom(self):
        payload = self.scheme_payload()
        payload["lines"][0]["bom_line_id"] = str(uuid.uuid4())

        response = self.client.post("/api/v1/workshop-reporting/wage-schemes/", payload, format="json")

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("BOM", str(response.data))

    def test_scheme_rejects_more_than_one_craft(self):
        other_craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=self.workshop, name="工价测试第二工艺",
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=other_craft,
            craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=other_craft.name,
        )
        payload = self.scheme_payload()
        payload["craft_ids"].append(str(other_craft.pk))

        response = self.client.post("/api/v1/workshop-reporting/wage-schemes/", payload, format="json")

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("只能选择一项工艺", str(response.data))

    def test_scheme_update_cannot_rename_existing_work_item(self):
        created = self.client.post(
            "/api/v1/workshop-reporting/wage-schemes/", self.scheme_payload(), format="json"
        )
        self.assertEqual(created.status_code, 201, created.data)
        replacement = BomLine.objects.create(
            section=self.bom_profile_section, line_number=2,
            part_name="后脚管", material="铁", specification="22*1.0*520",
            cutting_length_mm=520, pieces_per_product=2, pieces_per_bar=10,
            raw_bar_length_m="6.00", suggested_bar_count=20, suggested_purchase_meters="120.00",
        )
        payload = self.scheme_payload()
        payload["lines"][0]["work_item_id"] = created.data["data"]["lines"][0]["work_item_id"]
        payload["lines"][0]["bom_line_id"] = str(replacement.pk)
        payload["lines"][0]["display_name"] = "后脚管-铁-22*1.0*520"

        response = self.client.patch(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/",
            payload, format="json", HTTP_IF_MATCH=created["ETag"],
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("不能把原工作项改为其他 BOM 名称/部位", str(response.data))

    def test_permissions_etag_unit_and_line_rules(self):
        created = self.client.post("/api/v1/workshop-reporting/wage-schemes/", self.scheme_payload(), format="json")
        missing_etag = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/submit/", {}, format="json"
        )
        self.assertEqual(missing_etag.status_code, 428, missing_etag.data)
        void_payload = self.scheme_payload(); void_payload["lines"][0]["status"] = "VOID"
        void_draft = self.client.patch(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/",
            void_payload, format="json", HTTP_IF_MATCH=created["ETag"],
        )
        self.assertEqual(void_draft.status_code, 200, void_draft.data)
        void_blocked = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{void_draft.data['data']['id']}/submit/",
            {}, format="json", HTTP_IF_MATCH=void_draft["ETag"],
        )
        self.assertEqual(void_blocked.status_code, 400, void_blocked.data)
        self.operation.reporting_unit = None; self.operation.save(update_fields=["reporting_unit", "updated_at"])
        BomLine.objects.create(
            section=self.bom_profile_section, line_number=2,
            part_name="后脚管", specification="22*1.0*520",
        )
        draft_payload = self.scheme_payload()
        draft_payload["lines"][0]["display_name"] = "后脚管-22*1.0*520"
        draft = self.client.patch(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/",
            draft_payload, format="json", HTTP_IF_MATCH=void_draft["ETag"],
        )
        self.assertEqual(draft.status_code, 200, draft.data)
        submitted_without_unit = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{draft.data['data']['id']}/submit/", {}, format="json",
            HTTP_IF_MATCH=draft["ETag"],
        )
        self.assertEqual(submitted_without_unit.status_code, 200, submitted_without_unit.data)
        other_user = get_user_model().objects.create_user(username="wage-no-approve")
        Employee.objects.create(user=other_user, employee_code="WAGE-NO-APPROVE", display_name="无审批权限")
        other_user.user_permissions.set(Permission.objects.filter(codename="view_wagescheme"))
        other = APIClient(); other.force_authenticate(other_user)
        forbidden = other.post(
            f"/api/v1/workshop-reporting/wage-schemes/{created.data['data']['id']}/approve/",
            {"effective_from": timezone.localdate().isoformat()}, format="json", HTTP_IF_MATCH=created["ETag"],
        )
        self.assertEqual(forbidden.status_code, 403, forbidden.data)

    def test_day_summary_matches_detail_and_report_does_not_touch_inventory(self):
        approved = self.create_approved_scheme()
        plan_statuses = self.client.get(
            "/api/v1/workshop-reporting/plan-wage-statuses/",
            {
                "schedule_product_ids": str(self.schedule_product.pk),
                "production_date": timezone.localdate().isoformat(), "plan_category": "METAL",
            },
        )
        self.assertEqual(plan_statuses.status_code, 200, plan_statuses.data)
        self.assertTrue(plan_statuses.data["data"][0]["can_report"])
        self.assertEqual(plan_statuses.data["data"][0]["scheme_id"], approved.data["data"]["id"])
        self.assertEqual(plan_statuses.data["data"][0]["estimated_wage"], "469.0000")
        payload = {
            "client_request_id": str(uuid.uuid4()), "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk), "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"],
            "lines": [
                {"scheme_line_id": approved.data["data"]["lines"][0]["id"], "workshop_employee_id": str(self.worker.pk), "quantity": "3.0000"},
                {"scheme_line_id": approved.data["data"]["lines"][0]["id"], "workshop_employee_id": str(self.worker.pk), "quantity": "2.0000"},
            ],
        }
        self.product_line.quantity = 999
        self.product_line.save(update_fields=["quantity", "updated_at"])
        self.assertEqual(self.client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json").status_code, 201)
        days = self.client.get("/api/v1/workshop-reporting/work-report-days/")
        self.assertEqual(days.status_code, 200, days.data)
        self.assertEqual(days.data["data"][0]["total_amount"], "11.73")
        self.assertEqual(days.data["data"][0]["line_count"], 2)
        filtered_days = self.client.get(
            "/api/v1/workshop-reporting/work-report-days/",
            {"schedule_product_id": str(self.schedule_product.pk), "workshop_id": str(self.workshop.pk)},
        )
        self.assertEqual(filtered_days.status_code, 200, filtered_days.data)
        self.assertEqual(filtered_days.data["meta"]["total"], 1)
        wrong_workshop_days = self.client.get(
            "/api/v1/workshop-reporting/work-report-days/",
            {"schedule_product_id": str(self.schedule_product.pk), "workshop_id": str(uuid.uuid4())},
        )
        self.assertEqual(wrong_workshop_days.status_code, 200, wrong_workshop_days.data)
        self.assertEqual(wrong_workshop_days.data["meta"]["total"], 0)
        empty_days = self.client.get(
            "/api/v1/workshop-reporting/work-report-days/",
            {"schedule_product_id": str(uuid.uuid4())},
        )
        self.assertEqual(empty_days.status_code, 200, empty_days.data)
        self.assertEqual(empty_days.data["meta"]["total"], 0)
        detail = self.client.get(f"/api/v1/workshop-reporting/work-report-days/{timezone.localdate().isoformat()}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["data"][0]["total_amount"], "11.73")
        self.assertEqual(detail.data["data"][0]["lines"][0]["order_quantity_snapshot"], 100)
        self.assertEqual(detail.data["data"][0]["lines"][0]["cumulative_quantity"], "5.0000")
        self.assertEqual(detail.data["data"][0]["lines"][0]["required_quantity"], "200.0000")
        self.metal_bom_line.pieces_per_product = 9
        self.metal_bom_line.save(update_fields=["pieces_per_product", "updated_at"])
        stable_detail = self.client.get(
            f"/api/v1/workshop-reporting/work-report-days/{timezone.localdate().isoformat()}/"
        )
        self.assertEqual(stable_detail.data["data"][0]["lines"][0]["required_quantity"], "200.0000")
        filtered_detail = self.client.get(
            f"/api/v1/workshop-reporting/work-report-days/{timezone.localdate().isoformat()}/",
            {"schedule_product_id": str(self.schedule_product.pk)},
        )
        self.assertEqual(filtered_detail.status_code, 200, filtered_detail.data)
        self.assertEqual(filtered_detail.data["meta"]["total"], 1)
        empty_detail = self.client.get(
            f"/api/v1/workshop-reporting/work-report-days/{timezone.localdate().isoformat()}/",
            {"schedule_product_id": str(uuid.uuid4())},
        )
        self.assertEqual(empty_detail.status_code, 200, empty_detail.data)
        self.assertEqual(empty_detail.data["meta"]["total"], 0)
        price_context = self.client.get(
            "/api/v1/workshop-reporting/work-reports/price-context/",
            {
                "product_line_id": str(self.product_line.pk), "workshop_id": str(self.workshop.pk),
                "schedule_product_id": str(self.schedule_product.pk),
                "craft_id": str(self.craft.pk),
                "production_date": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(price_context.status_code, 200, price_context.data)
        self.assertEqual(price_context.data["data"]["lines"][0]["production_date_quantity"], "5.0000")
        self.assertEqual(price_context.data["data"]["lines"][0]["cumulative_quantity"], "5.0000")
        self.assertEqual(
            price_context.data["data"]["lines"][0]["last_workshop_employee_id"], str(self.worker.pk)
        )
        self.assertEqual(self.task.status, ProductionTaskStatus.IN_PRODUCTION)
        self.assertEqual(WageScheme.objects.get(pk=approved.data["data"]["id"]).status, WageSchemeStatus.APPROVED)

    def test_work_report_rejects_fractional_completion_count(self):
        approved = self.create_approved_scheme()
        response = self.client.post(
            "/api/v1/workshop-reporting/work-reports/",
            {
                "client_request_id": str(uuid.uuid4()),
                "production_date": timezone.localdate().isoformat(),
                "schedule_product_id": str(self.schedule_product.pk),
                "scheme_id": approved.data["data"]["id"],
                "scheme_revision": approved.data["data"]["revision"],
                "lines": [{
                    "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                    "workshop_employee_id": str(self.worker.pk),
                    "quantity": "0.5000",
                }],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(WorkReport.objects.count(), 0)

    def test_last_report_requires_confirmation_and_completes_only_current_plan(self):
        approved = self.create_approved_scheme()
        payload = {
            "client_request_id": str(uuid.uuid4()),
            "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk),
            "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"],
            "lines": [{
                "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(self.worker.pk),
                "quantity": "200",
            }],
        }
        blocked = self.client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json")
        self.assertEqual(blocked.status_code, 400, blocked.data)
        self.assertEqual(WorkReport.objects.count(), 0)

        payload["confirm_plan_completion"] = True
        completed = self.client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json")
        self.assertEqual(completed.status_code, 201, completed.data)
        self.assertTrue(completed.data["data"]["completed_plan"])
        execution = WorkshopPlanExecution.objects.get(
            schedule_product=self.schedule_product, craft=self.craft,
        )
        self.assertEqual(execution.status, WorkshopPlanStatus.COMPLETED)
        status_response = self.client.get("/api/v1/workshop-reporting/plan-wage-statuses/", {
            "schedule_product_ids": str(self.schedule_product.pk),
            "production_date": timezone.localdate().isoformat(),
            "plan_category": PlanCategory.METAL,
        })
        self.assertEqual(status_response.data["data"][0]["progress_percent"], 100)
        self.assertEqual(status_response.data["data"][0]["plan_status"], WorkshopPlanStatus.COMPLETED)
        self.assertFalse(status_response.data["data"][0]["can_report"])

    def test_cutting_uses_pieces_and_sewing_uses_parts(self):
        sewing_workshop, _ = Workshop.objects.get_or_create(name="车缝车间")
        set_unit, _ = ProductionUnit.objects.get_or_create(unit_name="套", catalog_owner=None, defaults={"unit_code": "WG-SET"})
        piece_unit, _ = ProductionUnit.objects.get_or_create(unit_name="片", catalog_owner=None, defaults={"unit_code": "WG-PIECE"})
        sewing_craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=sewing_workshop,
            name="工价测试车缝", plan_category=PlanCategory.SEWING,
        )
        sewing_operation = Operation.objects.create(
            operation_number="WG-SEW-SET", product_name="布套", craft=sewing_craft,
            name="整套车缝", reporting_unit=set_unit,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=sewing_craft,
            craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=sewing_craft.name,
            plan_category=PlanCategory.SEWING,
        )
        cutting_section = BomSection.objects.create(
            bom=self.bom, line_number=2, section_type=BomSectionType.FABRIC, title="裁剪明细",
        )
        sewing_part = BomLine.objects.create(
            section=cutting_section, line_number=1, part_name="椅套", specification="A款",
            component_kind="SEWN_PART", parts_per_product=3, unit="套",
        )
        cutting_piece = BomLine.objects.create(
            section=cutting_section, line_number=2, part_name="椅套面片", specification="A款",
            component_kind="CUT_PIECE", parent_part=sewing_part, pieces_per_part=4, unit="片",
        )
        legacy_line = BomLine.objects.create(
            section=cutting_section, line_number=3, part_name="旧裁片", specification="A款",
            cutting_pieces_per_set=4, cutting_sets_per_product=3, unit="套",
        )
        context = self.client.get(
            "/api/v1/workshop-reporting/context/",
            {"schedule_product_id": str(self.schedule_product.pk)},
        )
        self.assertEqual(context.status_code, 200, context.data)
        bom_items = {item["id"]: item for item in context.data["data"]["bom_items"]}
        self.assertNotIn(str(legacy_line.pk), bom_items)
        self.assertEqual(bom_items[str(sewing_part.pk)]["component_kind"], "SEWN_PART")
        self.assertEqual(bom_items[str(sewing_part.pk)]["parts_per_product"], 3)
        self.assertEqual(bom_items[str(sewing_part.pk)]["unit"], "套")
        self.assertEqual(bom_items[str(cutting_piece.pk)]["component_kind"], "CUT_PIECE")
        self.assertEqual(bom_items[str(cutting_piece.pk)]["parts_per_product"], 3)
        self.assertEqual(bom_items[str(cutting_piece.pk)]["pieces_per_part"], 4)
        sewing_payload = {
            "product_line_id": str(self.product_line.pk),
            "schedule_product_id": str(self.schedule_product.pk),
            "workshop_id": str(sewing_workshop.pk),
            "craft_ids": [str(sewing_craft.pk)],
            "operation_product_name": "布套",
            "remark": "车缝计数测试",
            "lines": [
                {
                    "craft_id": str(sewing_craft.pk), "operation_id": str(sewing_operation.pk),
                    "bom_line_id": str(sewing_part.pk), "display_name": "椅套-A款",
                    "counting_mode": "SET", "declared_price": "1", "status": "ACTIVE",
                },
            ],
        }
        response = self.client.post(
            "/api/v1/workshop-reporting/wage-schemes/", sewing_payload, format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        lines = response.data["data"]["lines"]
        self.assertEqual(lines[0]["required_quantity"], "300.0000")
        self.assertEqual(lines[0]["counting_mode"], "SET")

        wrong_unit_operation = Operation.objects.create(
            operation_number="WG-SEW-PIECE-UNIT", product_name="布套", craft=sewing_craft,
            name="错误单位车缝", reporting_unit=piece_unit,
        )
        wrong_unit = {**sewing_payload, "lines": [{
            **sewing_payload["lines"][0], "operation_id": str(wrong_unit_operation.pk),
        }]}
        sewing_url = f"/api/v1/workshop-reporting/wage-schemes/{response.data['data']['id']}/"
        wrong_unit_response = self.client.patch(
            sewing_url, wrong_unit, format="json", HTTP_IF_MATCH=response["ETag"],
        )
        self.assertEqual(wrong_unit_response.status_code, 200, wrong_unit_response.data)

        cutting_workshop = sewing_workshop
        cutting_craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=cutting_workshop,
            name="工价测试裁剪", plan_category=PlanCategory.CUTTING,
        )
        cutting_operation = Operation.objects.create(
            operation_number="WG-CUT-PIECE", product_name="布套", craft=cutting_craft,
            name="裁片裁剪", reporting_unit=piece_unit,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=cutting_craft,
            craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=cutting_craft.name,
            plan_category=PlanCategory.CUTTING,
        )
        cutting_payload = {
            **sewing_payload,
            "workshop_id": str(cutting_workshop.pk),
            "craft_ids": [str(cutting_craft.pk)],
            "lines": [{
                "craft_id": str(cutting_craft.pk), "operation_id": str(cutting_operation.pk),
                "bom_line_id": str(cutting_piece.pk), "display_name": "椅套面片-A款",
                "declared_price": "1", "status": "ACTIVE",
            }],
        }
        cutting_response = self.client.post(
            "/api/v1/workshop-reporting/wage-schemes/", cutting_payload, format="json",
        )
        self.assertEqual(cutting_response.status_code, 201, cutting_response.data)
        cutting_line = cutting_response.data["data"]["lines"][0]
        self.assertEqual(cutting_line["required_quantity"], "1200.0000")
        self.assertEqual(cutting_line["counting_mode"], "PIECE")

        wrong_kind = {**sewing_payload, "lines": [{
            "craft_id": str(sewing_craft.pk), "operation_id": str(sewing_operation.pk),
            "bom_line_id": str(cutting_piece.pk), "display_name": "椅套面片-A款",
            "counting_mode": "PIECE", "declared_price": "1", "status": "ACTIVE",
        }]}
        rejected = self.client.patch(
            sewing_url, wrong_kind, format="json", HTTP_IF_MATCH=wrong_unit_response["ETag"],
        )
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertIn("车缝部位", str(rejected.data))

    def test_schedule_list_progress_has_material_placeholder_and_weighted_work_progress(self):
        approved = self.create_approved_scheme()
        progress = self.client.get("/api/v1/workshop-reporting/schedule-progress-statuses/", {
            "schedule_ids": str(self.schedule.pk),
            "production_date": timezone.localdate().isoformat(),
        })
        self.assertEqual(progress.status_code, 200, progress.data)
        values = progress.data["data"][0]["progress"]
        self.assertEqual(values["MATERIAL"]["display"], "100%")
        self.assertEqual(values["METAL"]["display"], "0%")
        self.assertEqual(values["SEWING"]["display"], "—")
        self.assertEqual(values["ASSEMBLY"]["display"], "0%")

        report = {
            "client_request_id": str(uuid.uuid4()),
            "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk),
            "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"],
            "lines": [{
                "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(self.worker.pk), "quantity": "5",
            }],
        }
        self.assertEqual(
            self.client.post("/api/v1/workshop-reporting/work-reports/", report, format="json").status_code,
            201,
        )
        refreshed = self.client.get("/api/v1/workshop-reporting/schedule-progress-statuses/", {
            "schedule_ids": str(self.schedule.pk),
            "production_date": timezone.localdate().isoformat(),
        })
        self.assertEqual(refreshed.data["data"][0]["progress"]["METAL"]["display"], "3%")

    def test_progress_is_isolated_by_schedule_product(self):
        approved = self.create_approved_scheme()
        today = timezone.localdate()
        first_report = self.client.post(
            "/api/v1/workshop-reporting/work-reports/",
            {
                "client_request_id": str(uuid.uuid4()),
                "production_date": today.isoformat(),
                "schedule_product_id": str(self.schedule_product.pk),
                "scheme_id": approved.data["data"]["id"],
                "scheme_revision": approved.data["data"]["revision"],
                "lines": [{
                    "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                    "workshop_employee_id": str(self.worker.pk), "quantity": "5",
                }],
            },
            format="json",
        )
        self.assertEqual(first_report.status_code, 201, first_report.data)
        self.schedule.record_status = ScheduleStatus.VOID
        self.schedule.version += 1
        self.schedule.void_reason = "测试重新排产"
        self.schedule.voided_at = timezone.now()
        self.schedule.voided_by_employee = self.employee
        self.schedule.updated_by_employee = self.employee
        self.schedule.save()
        self.task.status = ProductionTaskStatus.READY
        self.task.save(update_fields=["status", "updated_at"])
        second_schedule = ProductionSchedule.objects.create(
            schedule_number="PC-WG-002", production_task=self.task, record_status=ScheduleStatus.ACTIVE,
            version=1, source_snapshot={"task_number": self.task.task_number}, source_revision_hash="d" * 64,
            client_request_id=uuid.uuid4(), request_payload_hash="e" * 64,
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        second_product = ProductionScheduleProduct.objects.create(
            schedule=second_schedule, product_line=self.product_line, line_number=1, planned_quantity=100,
            source_quantity_snapshot=100, unit=self.unit, unit_name_snapshot=self.unit.unit_name,
            material_inbound_date=today, metal_return_date=today + timedelta(days=1),
            sewing_return_date=today + timedelta(days=2), finished_inbound_date=today + timedelta(days=3),
            product_snapshot={"product_name": self.product_line.product_name_snapshot},
            source_revision_hash="f" * 64,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=second_product, craft=self.craft, craft_type_snapshot=CraftType.INTERNAL,
            craft_name_snapshot=self.craft.name, plan_category=PlanCategory.METAL,
        )
        plan_statuses = self.client.get("/api/v1/workshop-reporting/plan-wage-statuses/", {
            "schedule_product_ids": str(second_product.pk),
            "production_date": today.isoformat(), "plan_category": PlanCategory.METAL,
        })
        self.assertEqual(plan_statuses.status_code, 200, plan_statuses.data)
        self.assertEqual(plan_statuses.data["data"][0]["progress_percent"], 0)

        schedule_statuses = self.client.get("/api/v1/workshop-reporting/schedule-progress-statuses/", {
            "schedule_ids": str(second_schedule.pk),
            "production_date": today.isoformat(),
        })
        self.assertEqual(schedule_statuses.status_code, 200, schedule_statuses.data)
        self.assertEqual(schedule_statuses.data["data"][0]["progress"]["METAL"]["display"], "0%")

        second_report = self.client.post(
            "/api/v1/workshop-reporting/work-reports/",
            {
                "client_request_id": str(uuid.uuid4()),
                "production_date": today.isoformat(),
                "schedule_product_id": str(second_product.pk),
                "scheme_id": approved.data["data"]["id"],
                "scheme_revision": approved.data["data"]["revision"],
                "lines": [{
                    "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                    "workshop_employee_id": str(self.worker.pk), "quantity": "5",
                }],
            },
            format="json",
        )
        self.assertEqual(second_report.status_code, 201, second_report.data)

    def test_plan_viewer_can_read_progress_without_reporting_permissions(self):
        self.create_approved_scheme()
        plan_user = get_user_model().objects.create_user(username="plan-progress-viewer", password="test")
        Employee.objects.create(
            user=plan_user, employee_code="PLAN-PROGRESS", display_name="计划进度查看员",
        )
        plan_user.user_permissions.set(Permission.objects.filter(codename__in=[
            "view_productionschedule", "view_all_productionschedule",
        ]))
        self.client.force_authenticate(plan_user)

        response = self.client.get("/api/v1/workshop-reporting/plan-wage-statuses/", {
            "schedule_product_ids": str(self.schedule_product.pk),
            "production_date": timezone.localdate().isoformat(),
            "plan_category": PlanCategory.METAL,
        })

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"][0]["progress_percent"], 0)
        self.assertFalse(response.data["data"][0]["can_report"])

    def test_cloth_hole_is_not_a_plan_reporting_entry(self):
        response = self.client.get(
            "/api/v1/workshop-reporting/plan-wage-statuses/",
            {
                "schedule_product_ids": str(self.schedule_product.pk),
                "production_date": timezone.localdate().isoformat(),
                "plan_category": "KNOCK_HOLE",
            },
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["error"]["code"], "VALIDATION_ERROR")
        self.assertEqual(response.data["error"]["message"], "计划分类参数不正确。")

    def test_paused_completed_and_cancelled_tasks_allow_late_reporting(self):
        approved = self.create_approved_scheme()
        for task_status in (
            ProductionTaskStatus.PAUSED,
            ProductionTaskStatus.COMPLETED,
            ProductionTaskStatus.CANCELLED,
        ):
            self.task.status = task_status
            self.task.save(update_fields=["status", "updated_at"])
            response = self.client.post(
                "/api/v1/workshop-reporting/work-reports/",
                {
                    "client_request_id": str(uuid.uuid4()),
                    "production_date": timezone.localdate().isoformat(),
                    "schedule_product_id": str(self.schedule_product.pk),
                    "scheme_id": approved.data["data"]["id"],
                    "scheme_revision": approved.data["data"]["revision"],
                    "lines": [{
                        "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                        "workshop_employee_id": str(self.worker.pk),
                        "quantity": "1.0000",
                    }],
                },
                format="json",
            )
            self.assertEqual(response.status_code, 201, (task_status, response.data))

        self.assertEqual(WorkReport.objects.count(), 3)

    def test_work_report_can_be_directly_edited_with_etag(self):
        approved = self.create_approved_scheme()
        created = self.client.post(
            "/api/v1/workshop-reporting/work-reports/",
            {
                "client_request_id": str(uuid.uuid4()),
                "production_date": timezone.localdate().isoformat(),
                "schedule_product_id": str(self.schedule_product.pk),
                "scheme_id": approved.data["data"]["id"],
                "scheme_revision": approved.data["data"]["revision"],
                "lines": [{
                    "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                    "workshop_employee_id": str(self.worker.pk),
                    "quantity": "2.0000",
                }],
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        report_id = created.data["data"]["id"]
        detail = self.client.get(f"/api/v1/workshop-reporting/work-reports/{report_id}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        original_etag = detail["ETag"]
        original_number = detail.data["data"]["report_number"]

        tomorrow = timezone.localdate() + timedelta(days=1)
        change_payload = self.scheme_payload()
        change_payload["lines"][0]["work_item_id"] = approved.data["data"]["lines"][0]["work_item_id"]
        change_payload["lines"][0]["previous_price"] = approved.data["data"]["lines"][0]["declared_price"]
        change_payload["lines"][0]["declared_price"] = "3.0000"
        changed = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
            change_payload,
            format="json",
            HTTP_IF_MATCH=approved["ETag"],
        )
        self.assertEqual(changed.status_code, 201, changed.data)
        submitted = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{changed.data['data']['id']}/submit/",
            {},
            format="json",
            HTTP_IF_MATCH=changed["ETag"],
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        next_version = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{changed.data['data']['id']}/approve/",
            {"effective_from": tomorrow.isoformat()},
            format="json",
            HTTP_IF_MATCH=submitted["ETag"],
        )
        self.assertEqual(next_version.status_code, 200, next_version.data)
        edit_payload = {
            "production_date": tomorrow.isoformat(),
            "schedule_product_id": str(self.schedule_product.pk),
            "scheme_id": next_version.data["data"]["id"],
            "scheme_revision": next_version.data["data"]["revision"],
            "lines": [{
                "scheme_line_id": next_version.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(self.worker.pk),
                "quantity": "4.0000",
            }],
        }
        missing_etag = self.client.patch(
            f"/api/v1/workshop-reporting/work-reports/{report_id}/", edit_payload, format="json"
        )
        self.assertEqual(missing_etag.status_code, 428, missing_etag.data)

        self.task.status = ProductionTaskStatus.CANCELLED
        self.task.save(update_fields=["status", "updated_at"])
        edited = self.client.patch(
            f"/api/v1/workshop-reporting/work-reports/{report_id}/",
            edit_payload,
            format="json",
            HTTP_IF_MATCH=original_etag,
        )
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data["data"]["report_number"], original_number)
        self.assertEqual(edited.data["data"]["recorder"], "工价测试管理员")
        self.assertEqual(edited.data["data"]["updated_by"], "工价测试管理员")
        self.assertEqual(edited.data["data"]["revision"], 2)
        self.assertEqual(edited.data["data"]["production_date"], tomorrow)
        self.assertEqual(edited.data["data"]["scheme_version"], 2)
        self.assertEqual(edited.data["data"]["total_amount"], "12.00")
        self.assertEqual(edited.data["data"]["lines"][0]["quantity"], "4.0000")
        self.assertEqual(edited.data["data"]["lines"][0]["unit_price"], "3.0000")
        self.assertEqual(WorkReport.objects.count(), 1)

        days = self.client.get("/api/v1/workshop-reporting/work-report-days/")
        self.assertEqual(days.status_code, 200, days.data)
        self.assertEqual(days.data["data"][0]["production_date"], tomorrow)
        self.assertEqual(days.data["data"][0]["last_saved_at"], edited.data["data"]["updated_at"])

        invalid_payload = deepcopy(edit_payload)
        invalid_payload["lines"].append({
            "scheme_line_id": next_version.data["data"]["lines"][0]["id"],
            "workshop_employee_id": str(uuid.uuid4()),
            "quantity": "1.0000",
        })
        invalid = self.client.patch(
            f"/api/v1/workshop-reporting/work-reports/{report_id}/",
            invalid_payload,
            format="json",
            HTTP_IF_MATCH=edited["ETag"],
        )
        self.assertEqual(invalid.status_code, 400, invalid.data)
        unchanged = WorkReport.objects.get(pk=report_id)
        self.assertEqual(unchanged.revision, 2)
        self.assertEqual(unchanged.total_amount, Decimal("12.00"))
        self.assertEqual(list(unchanged.lines.values_list("quantity", flat=True)), [Decimal("4.0000")])

        wrong_product_payload = deepcopy(edit_payload)
        wrong_product_payload["schedule_product_id"] = str(uuid.uuid4())
        wrong_product = self.client.patch(
            f"/api/v1/workshop-reporting/work-reports/{report_id}/",
            wrong_product_payload,
            format="json",
            HTTP_IF_MATCH=edited["ETag"],
        )
        self.assertEqual(wrong_product.status_code, 400, wrong_product.data)

        stale = self.client.patch(
            f"/api/v1/workshop-reporting/work-reports/{report_id}/",
            edit_payload,
            format="json",
            HTTP_IF_MATCH=original_etag,
        )
        self.assertEqual(stale.status_code, 412, stale.data)

        view_only_user = get_user_model().objects.create_user(username="wage-report-view-only")
        Employee.objects.create(
            user=view_only_user, employee_code="WAGE-REPORT-VIEW", display_name="报工只读账号"
        )
        view_only_user.user_permissions.set(Permission.objects.filter(codename__in=[
            "view_workreport", "view_all_workreport",
        ]))
        view_only_client = APIClient(); view_only_client.force_authenticate(view_only_user)
        forbidden = view_only_client.patch(
            f"/api/v1/workshop-reporting/work-reports/{report_id}/",
            edit_payload,
            format="json",
            HTTP_IF_MATCH=edited["ETag"],
        )
        self.assertEqual(forbidden.status_code, 403, forbidden.data)

    def test_different_craft_can_have_its_own_root_scheme(self):
        self.create_approved_scheme()
        other_craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=self.workshop, name="工价测试其他工艺",
        )
        other_operation = Operation.objects.create(
            operation_number="WG-OP-002", product_name="工价测试产品", craft=other_craft,
            name="钻孔", reporting_unit=self.unit,
        )
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=other_craft,
            craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=other_craft.name,
        )
        payload = self.scheme_payload()
        payload["craft_ids"] = [str(other_craft.pk)]
        payload["lines"][0]["craft_id"] = str(other_craft.pk)
        payload["lines"][0]["operation_id"] = str(other_operation.pk)
        created = self.client.post(
            "/api/v1/workshop-reporting/wage-schemes/", payload, format="json"
        )
        self.assertEqual(created.status_code, 201, created.data)

    def test_database_rejects_overlapping_approved_versions_in_same_scope(self):
        approved = self.create_approved_scheme()
        payload = self.scheme_payload()
        payload["lines"][0]["work_item_id"] = approved.data["data"]["lines"][0]["work_item_id"]
        changed = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
            payload, format="json", HTTP_IF_MATCH=approved["ETag"],
        )
        self.assertEqual(changed.status_code, 201, changed.data)
        with self.assertRaises(IntegrityError), transaction.atomic():
            WageScheme.objects.filter(pk=changed.data["data"]["id"]).update(
                status=WageSchemeStatus.APPROVED,
                effective_from=timezone.localdate(),
                approved_by_employee=self.employee,
                approved_at=timezone.now(),
            )

    def test_second_root_draft_in_same_scope_is_rejected(self):
        first = self.client.post(
            "/api/v1/workshop-reporting/wage-schemes/", self.scheme_payload(), format="json"
        )
        self.assertEqual(first.status_code, 201, first.data)
        second = self.client.post(
            "/api/v1/workshop-reporting/wage-schemes/", self.scheme_payload(), format="json"
        )
        self.assertEqual(second.status_code, 409, second.data)
        self.assertEqual(WageScheme.objects.filter(parent_scheme__isnull=True).count(), 1)

    def test_change_version_preserves_work_item_and_source_line(self):
        approved = self.create_approved_scheme()
        payload = self.scheme_payload()
        payload["lines"][0]["work_item_id"] = approved.data["data"]["lines"][0]["work_item_id"]
        payload["lines"][0]["previous_price"] = approved.data["data"]["lines"][0]["declared_price"]
        changed = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
            payload, format="json", HTTP_IF_MATCH=approved["ETag"],
        )
        self.assertEqual(changed.status_code, 201, changed.data)
        self.assertEqual(changed.data["data"]["version"], 2)
        duplicate = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
            payload, format="json", HTTP_IF_MATCH=approved["ETag"],
        )
        self.assertEqual(duplicate.status_code, 412, duplicate.data)
        changed_line = WageSchemeLine.objects.get(scheme_id=changed.data["data"]["id"])
        self.assertEqual(str(changed_line.work_item_id), approved.data["data"]["lines"][0]["work_item_id"])
        self.assertEqual(str(changed_line.source_line_id), approved.data["data"]["lines"][0]["id"])
        self.assertEqual(changed_line.production_description, "按定位线精准下料")
        self.assertEqual(changed_line.note, "首件确认后批量制作")

    def test_scheme_list_filters_change_type_and_orders_by_updated_at(self):
        approved = self.create_approved_scheme()
        payload = self.scheme_payload()
        payload["lines"][0]["work_item_id"] = approved.data["data"]["lines"][0]["work_item_id"]
        payload["lines"][0]["previous_price"] = approved.data["data"]["lines"][0]["declared_price"]
        changed = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
            payload, format="json", HTTP_IF_MATCH=approved["ETag"],
        )
        self.assertEqual(changed.status_code, 201, changed.data)

        result = self.client.get("/api/v1/workshop-reporting/wage-schemes/", {
            "scheme_type": "CHANGE",
            "workshop_id": str(self.workshop.pk),
            "ordering": "-updated_at",
        })
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["meta"]["total"], 1)
        self.assertEqual(result.data["data"][0]["id"], changed.data["data"]["id"])
        self.assertIsNotNone(result.data["data"][0]["parent_scheme"])

        now = timezone.now()
        WageScheme.objects.filter(pk=approved.data["data"]["id"]).update(updated_at=now - timedelta(minutes=1))
        WageScheme.objects.filter(pk=changed.data["data"]["id"]).update(updated_at=now)
        ordered = self.client.get("/api/v1/workshop-reporting/wage-schemes/", {
            "workshop_id": str(self.workshop.pk),
            "updated_from": (timezone.localdate() - timedelta(days=1)).isoformat(),
            "updated_to": (timezone.localdate() + timedelta(days=1)).isoformat(),
            "ordering": "-updated_at",
        })
        self.assertEqual(ordered.status_code, 200, ordered.data)
        self.assertEqual(ordered.data["meta"]["total"], 2)
        self.assertEqual(ordered.data["data"][0]["id"], changed.data["data"]["id"])
        self.assertEqual(ordered.data["data"][1]["id"], approved.data["data"]["id"])

    def test_change_approval_same_day_supersedes_previous_version(self):
        today = timezone.localdate()
        approved = self.create_approved_scheme()
        payload = self.scheme_payload()
        payload["lines"][0]["work_item_id"] = approved.data["data"]["lines"][0]["work_item_id"]
        payload["lines"][0]["previous_price"] = approved.data["data"]["lines"][0]["declared_price"]
        payload["lines"][0]["declared_price"] = "3.0000"
        changed = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
            payload, format="json", HTTP_IF_MATCH=approved["ETag"],
        )
        self.assertEqual(changed.status_code, 201, changed.data)
        submitted = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{changed.data['data']['id']}/submit/",
            {}, format="json", HTTP_IF_MATCH=changed["ETag"],
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        same_day = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{changed.data['data']['id']}/approve/",
            {}, format="json", HTTP_IF_MATCH=submitted["ETag"],
        )
        self.assertEqual(same_day.status_code, 200, same_day.data)
        previous = WageScheme.objects.get(pk=approved.data["data"]["id"])
        self.assertEqual(previous.status, WageSchemeStatus.SUPERSEDED)
        self.assertTrue(previous.events.filter(
            action="UPDATED", comment__contains="已被替代"
        ).exists())

        current_price = self.client.get("/api/v1/workshop-reporting/work-reports/price-context/", {
            "product_line_id": str(self.product_line.pk), "workshop_id": str(self.workshop.pk),
            "craft_id": str(self.craft.pk),
            "production_date": today.isoformat(),
        })
        self.assertEqual(current_price.status_code, 200, current_price.data)
        self.assertEqual(current_price.data["data"]["id"], changed.data["data"]["id"])

    def test_change_approval_closes_previous_day_and_keeps_cross_date_pricing(self):
        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)
        approved = self.create_approved_scheme()
        payload = self.scheme_payload()
        payload["lines"][0]["work_item_id"] = approved.data["data"]["lines"][0]["work_item_id"]
        payload["lines"][0]["previous_price"] = approved.data["data"]["lines"][0]["declared_price"]
        payload["lines"][0]["declared_price"] = "3.0000"
        changed = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
            payload, format="json", HTTP_IF_MATCH=approved["ETag"],
        )
        self.assertEqual(changed.status_code, 201, changed.data)
        submitted = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{changed.data['data']['id']}/submit/",
            {}, format="json", HTTP_IF_MATCH=changed["ETag"],
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        next_day = self.client.post(
            f"/api/v1/workshop-reporting/wage-schemes/{changed.data['data']['id']}/approve/",
            {"effective_from": tomorrow.isoformat()}, format="json", HTTP_IF_MATCH=submitted["ETag"],
        )
        self.assertEqual(next_day.status_code, 200, next_day.data)
        previous = WageScheme.objects.get(pk=approved.data["data"]["id"])
        self.assertEqual(previous.effective_to, today)
        self.assertTrue(previous.events.filter(
            action="UPDATED", comment__contains="旧版自动截止"
        ).exists())
        self.assertEqual(next_day.data["data"]["parent_scheme"]["id"], str(previous.pk))

        old_price = self.client.get("/api/v1/workshop-reporting/work-reports/price-context/", {
            "product_line_id": str(self.product_line.pk), "workshop_id": str(self.workshop.pk),
            "craft_id": str(self.craft.pk),
            "production_date": today.isoformat(),
        })
        self.assertEqual(old_price.status_code, 200, old_price.data)
        self.assertEqual(old_price.data["data"]["id"], str(previous.pk))
        new_price = self.client.get("/api/v1/workshop-reporting/work-reports/price-context/", {
            "product_line_id": str(self.product_line.pk), "workshop_id": str(self.workshop.pk),
            "craft_id": str(self.craft.pk),
            "production_date": tomorrow.isoformat(),
        })
        self.assertEqual(new_price.status_code, 200, new_price.data)
        self.assertEqual(new_price.data["data"]["id"], changed.data["data"]["id"])
        self.assertEqual(new_price.data["data"]["lines"][0]["declared_price"], "3.0000")

    def test_report_permissions_use_report_scope_not_wage_scope(self):
        approved = self.create_approved_scheme()
        report_user = get_user_model().objects.create_user(username="report-all-user")
        Employee.objects.create(user=report_user, employee_code="REPORT-ALL", display_name="全车间报工员")
        report_user.user_permissions.set(Permission.objects.filter(codename__in=[
            "add_workreport", "view_workreport", "view_all_workreport", "view_all_productiontask",
        ]))
        report_client = APIClient(); report_client.force_authenticate(report_user)
        context = report_client.get(
            "/api/v1/workshop-reporting/context/",
            {"schedule_product_id": str(self.schedule_product.pk), "purpose": "work_report"},
        )
        self.assertEqual(context.status_code, 200, context.data)
        payload = {
            "client_request_id": str(uuid.uuid4()), "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk), "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"],
            "lines": [{
                "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(self.worker.pk), "quantity": "1.0000",
            }],
        }
        created = report_client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)

        wage_only_user = get_user_model().objects.create_user(username="wage-all-report-scoped")
        Employee.objects.create(user=wage_only_user, employee_code="WAGE-ALL-REPORT-SCOPED", display_name="仅工价全车间")
        wage_only_user.user_permissions.set(Permission.objects.filter(codename__in=[
            "add_workreport", "view_workreport", "view_all_wagescheme", "view_all_productiontask",
        ]))
        wage_only_client = APIClient(); wage_only_client.force_authenticate(wage_only_user)
        payload["client_request_id"] = str(uuid.uuid4())
        forbidden = wage_only_client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json")
        self.assertEqual(forbidden.status_code, 403, forbidden.data)


@override_settings(MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class LegacyWorkshopFallbackTests(TestCase):
    def test_permission_without_role_scope_or_global_permission_sees_no_workshop(self):
        Workshop.objects.get_or_create(name="金工车间")
        user = get_user_model().objects.create_user(username="legacy-workshop-reader")
        employee = Employee.objects.create(user=user, employee_code="LEGACY-WORKSHOP", display_name="旧权限查看员")
        permissions = Permission.objects.filter(content_type__app_label="workshop_reporting")
        user.user_permissions.add(*permissions.filter(codename__in=["view_workreport", "view_wagescheme"]))

        def request():
            return SimpleNamespace(user=get_user_model().objects.get(pk=user.pk), employee=employee,
                                   parser_context={}, method="GET")

        self.assertEqual(list(allowed_workshop_ids(request(), for_work_reports=True)), [])
        self.assertEqual(list(allowed_workshop_ids(request())), [])
        user.user_permissions.add(permissions.get(codename="view_all_workreport"))
        self.assertIsNone(allowed_workshop_ids(request(), for_work_reports=True))
        self.assertEqual(list(allowed_workshop_ids(request())), [])


class WorkshopReportingConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        with transaction.atomic():
            WorkshopReportingApiTests.setUp(self)

    scheme_payload = WorkshopReportingApiTests.scheme_payload
    create_approved_scheme = WorkshopReportingApiTests.create_approved_scheme

    def test_two_concurrent_changes_create_only_one_child_version(self):
        approved = self.create_approved_scheme()
        payload = self.scheme_payload()
        payload["lines"][0]["work_item_id"] = approved.data["data"]["lines"][0]["work_item_id"]
        payload["lines"][0]["previous_price"] = approved.data["data"]["lines"][0]["declared_price"]
        barrier = Barrier(2)

        def create_change():
            close_old_connections()
            client = APIClient()
            client.force_authenticate(self.user)
            try:
                barrier.wait(timeout=10)
                response = client.post(
                    f"/api/v1/workshop-reporting/wage-schemes/{approved.data['data']['id']}/change/",
                    deepcopy(payload), format="json", HTTP_IF_MATCH=approved["ETag"],
                )
                return response.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = sorted(executor.map(lambda _: create_change(), range(2)))

        self.assertEqual(statuses, [201, 412])
        source = WageScheme.objects.get(pk=approved.data["data"]["id"])
        self.assertEqual(source.change_versions.count(), 1)
        self.assertEqual(source.change_versions.get().version, 2)

    def test_two_concurrent_report_edits_only_apply_one_revision(self):
        approved = self.create_approved_scheme()
        payload = {
            "client_request_id": str(uuid.uuid4()),
            "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk),
            "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"],
            "lines": [{
                "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(self.worker.pk),
                "quantity": "1.0000",
            }],
        }
        created = self.client.post("/api/v1/workshop-reporting/work-reports/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        report_id = created.data["data"]["id"]
        detail = self.client.get(f"/api/v1/workshop-reporting/work-reports/{report_id}/")
        etag = detail["ETag"]
        barrier = Barrier(2)

        def edit_report(quantity):
            close_old_connections()
            client = APIClient(); client.force_authenticate(self.user)
            edit_payload = {
                "production_date": timezone.localdate().isoformat(),
                "schedule_product_id": str(self.schedule_product.pk),
                "scheme_id": approved.data["data"]["id"],
                "scheme_revision": approved.data["data"]["revision"],
                "lines": [{
                    "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                    "workshop_employee_id": str(self.worker.pk),
                    "quantity": quantity,
                }],
            }
            try:
                barrier.wait(timeout=10)
                response = client.patch(
                    f"/api/v1/workshop-reporting/work-reports/{report_id}/",
                    edit_payload,
                    format="json",
                    HTTP_IF_MATCH=etag,
                )
                return response.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(edit_report, quantity) for quantity in ("3.0000", "4.0000")]
            statuses = sorted(future.result(timeout=20) for future in futures)

        self.assertEqual(statuses, [200, 412])
        report = WorkReport.objects.get(pk=report_id)
        self.assertEqual(report.revision, 2)
        self.assertIn(report.lines.get().quantity, {Decimal("3.0000"), Decimal("4.0000")})

    def test_schedule_void_and_report_create_do_not_deadlock(self):
        approved = self.create_approved_scheme()
        schedule_detail = self.client.get(f"/api/v1/production-schedules/{self.schedule.pk}/")
        self.assertEqual(schedule_detail.status_code, 200, schedule_detail.data)
        schedule_etag = schedule_detail["ETag"]
        report_payload = {
            "client_request_id": str(uuid.uuid4()),
            "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk),
            "scheme_id": approved.data["data"]["id"],
            "scheme_revision": approved.data["data"]["revision"],
            "lines": [{
                "scheme_line_id": approved.data["data"]["lines"][0]["id"],
                "workshop_employee_id": str(self.worker.pk),
                "quantity": "1.0000",
            }],
        }
        barrier = Barrier(2)

        def create_report():
            close_old_connections()
            client = APIClient(); client.force_authenticate(self.user)
            try:
                barrier.wait(timeout=10)
                return client.post(
                    "/api/v1/workshop-reporting/work-reports/", deepcopy(report_payload), format="json"
                ).status_code
            finally:
                connections.close_all()

        def void_current_schedule():
            close_old_connections()
            client = APIClient(); client.force_authenticate(self.user)
            try:
                barrier.wait(timeout=10)
                return client.post(
                    f"/api/v1/production-schedules/{self.schedule.pk}/void/",
                    {"reason": "并发锁顺序测试"},
                    format="json",
                    HTTP_IF_MATCH=schedule_etag,
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            report_future = executor.submit(create_report)
            void_future = executor.submit(void_current_schedule)
            report_status = report_future.result(timeout=20)
            void_status = void_future.result(timeout=20)

        self.assertIn(report_status, {201, 400})
        self.assertEqual(void_status, 200)
