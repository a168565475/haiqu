import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.models import RoleActionGrant, RoleGrantResource
from apps.access_control.production_role_templates import DIRECTORS, templates
from apps.access_control.services import replace_grants
from apps.access_control.tests.test_resource_scopes import grant_workshop_role
from apps.core.api.concurrency import etag_for_instance
from apps.files.models import BusinessFile, FileScanStatus
from apps.inventory.models import FinishedGoodsReceipt, Warehouse, WarehouseLocation, WarehouseZone
from apps.inventory.tests.assembly_reporting_fixture import seed_reported_assembly
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.production_scheduling.models import ProductionScheduleProductCraft, ScheduleStatus
from apps.production_tasks.models import ProductionTaskStatus
from apps.workshop_config.constants import FIXED_WORKSHOP_NAMES
from apps.workshop_config.models import Craft, CraftType, PlanCategory, RecordStatus, Workshop
from apps.workshop_config.tests.factories import production_employee
from apps.workshop_reporting.tests import test_work_report_task_selection as fixtures

from ..selectors import ISSUE_ADD, ISSUE_SUBMIT, ISSUE_VIEW, REPORT_ADD, REPORT_VIEW, plan_links


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class MobilePlanApiTests(APITestCase):
    setUp = fixtures.WorkReportTaskSelectionTests.setUp
    scheme_payload = fixtures.WorkReportTaskSelectionTests.scheme_payload
    create_approved_scheme = fixtures.WorkReportTaskSelectionTests.create_approved_scheme
    create_report = fixtures.WorkReportTaskSelectionTests.create_report
    copy_values = fixtures.WorkReportTaskSelectionTests.copy_values
    copy_row = fixtures.WorkReportTaskSelectionTests.copy_row
    add_product = fixtures.WorkReportTaskSelectionTests.add_product
    add_task = fixtures.WorkReportTaskSelectionTests.add_task
    copy_report = fixtures.WorkReportTaskSelectionTests.copy_report
    url = "/api/v1/workshop-mobile/plans/"
    context_url = "/api/v1/workshop-mobile/context/"

    def detail_url(self, scheduled=None):
        return f"{self.url}{(scheduled or self.schedule_product).pk}/"

    def detail_params(self, workshop=None, category="METAL"):
        return {"plan_category": category, "workshop_id": str((workshop or self.workshop).pk)}

    def scoped_client(self, grants, scope="WORKSHOP"):
        suffix = uuid.uuid4().hex[:10].upper()
        user = get_user_model().objects.create_user(username=f"mobile-{suffix}", password="test")
        employee = Employee.objects.create(user=user, employee_code=f"MOBILE-{suffix}", display_name="手机测试班组长")
        group = Group.objects.create(name=f"MOBILE-{suffix}")
        role = RoleProfile.objects.create(role_code=f"MOBILE_{suffix}", display_name="手机测试班组长", auth_group=group)
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        for code, workshops in grants.items():
            app, codename = code.split(".")
            permission = Permission.objects.get(content_type__app_label=app, codename=codename)
            group.permissions.add(permission)
            grant = RoleActionGrant.objects.create(role=role, permission=permission, scope=scope)
            for workshop in workshops:
                RoleGrantResource.objects.create(grant=grant, workshop=workshop)
        client = APIClient()
        client.force_authenticate(user)
        return client, user

    def legacy_client(self, codes):
        client, user = self.scoped_client({})
        for code in codes:
            app, codename = code.split(".")
            user.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=codename))
        return client, user

    def add_workshop(self):
        workshop, _ = Workshop.objects.get_or_create(name="装配车间")
        craft = Craft.objects.create(craft_type=CraftType.INTERNAL, workshop=workshop, name="手机装配工艺", plan_category=PlanCategory.ASSEMBLY)
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=craft,
            craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=craft.name, plan_category=PlanCategory.ASSEMBLY)
        return workshop, craft

    def test_task_options_match_the_plan_search_and_workshop_scope(self):
        url = "/api/v1/workshop-mobile/plan-task-options/"
        client, _ = self.scoped_client({REPORT_VIEW: [self.workshop]})
        number = self.schedule_product.schedule.production_task.task_number
        for params in ({}, {"search": number}, {"plan_category": "METAL"}):
            response = client.get(url, params)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual([row["task_number"] for row in response.data["data"]], [number])
            self.assertTrue(response.data["data"][0]["product_names"])
        self.assertEqual(client.get(url, {"plan_category": "ASSEMBLY"}).data["data"], [])
        self.assertEqual(client.get(url, {"search": "没有这一单"}).data["data"], [])
        other, _ = self.scoped_client({REPORT_VIEW: [self.add_workshop()[0]]})
        self.assertEqual(other.get(url, {"plan_category": "METAL"}).data["data"], [])
        self.assertEqual(self.scoped_client({})[0].get(url).status_code, 403)

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True)
    def login_with_confirmed_role(self, role_code, workshop=None, *, receipt_workshop=None):
        role = RoleProfile.objects.filter(role_code=role_code).first()
        if role is None:
            role = RoleProfile.objects.create(role_code=role_code, display_name=role_code,
                                              auth_group=Group.objects.create(name=f"mobile-role-{role_code}"))
        workshops = dict(Workshop.objects.filter(name__in=DIRECTORS.values()).values_list("name", "pk"))
        grants = templates(workshops)[role_code]
        if receipt_workshop is not None:
            for grant in grants:
                if grant["permission"] == "inventory.add_finishedgoodsreceipt":
                    grant["resource_ids"] = [str(receipt_workshop.pk)]
        request = SimpleNamespace(user=self.user, headers={"If-Match": etag_for_instance(role)}, META={})
        replace_grants(request, role.pk, grants,
                       reviewed_group_permission_ids=list(role.auth_group.permissions.values_list("pk", flat=True)))
        password = uuid.uuid4().hex
        user = get_user_model().objects.create_user(username=f"mobile-role-{role_code}", password=password)
        employee = Employee.objects.create(user=user, employee_code=f"MOBILE-{role_code}", display_name=role_code,
                                           workshop=workshop, workshop_is_supervisor=workshop is not None)
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        client = APIClient(enforce_csrf_checks=True)
        csrf = client.get("/api/auth/me/")
        self.assertEqual(csrf.status_code, 200, csrf.data)
        login_response = client.post("/api/auth/login/", {"username": user.username, "password": password},
                                     format="json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(login_response.status_code, 200, login_response.data)
        self.assertEqual(str(login_response.data["user"]["employee"]["id"]), str(employee.pk))
        self.assertFalse(login_response.data["user"]["is_superuser"])
        client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        return client

    def test_warehouse_and_assembly_roles_use_independent_plan_permissions(self):
        assembly, _ = self.add_workshop()
        scheme = seed_reported_assembly(self.product_line, self.employee, plan=self.schedule_product, quantity=10)
        warehouse_user = self.login_with_confirmed_role("WAREHOUSE_KEEPER")
        workshop_user = self.login_with_confirmed_role("ASSEMBLY_DIRECTOR", assembly)

        for client, categories in ((warehouse_user, {"METAL", "ASSEMBLY"}), (workshop_user, {"ASSEMBLY"})):
            response = client.get(self.url)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertCountEqual([row["plan_category"] for row in response.data["data"]], categories)
        self.assertEqual(warehouse_user.get(self.detail_url(), self.detail_params()).status_code, 200)
        self.assertEqual(workshop_user.get(self.detail_url(), self.detail_params()).status_code, 404)
        self.assertEqual(workshop_user.get(self.url, self.detail_params()).data["data"], [])
        self.assertEqual(warehouse_user.get("/api/v1/production-schedules/").status_code, 403)

        params = self.detail_params(assembly, "ASSEMBLY")
        for client, actions in ((warehouse_user, (True, False, False, False, False)),
                                (workshop_user, (True, True, True, True, True))):
            detail = client.get(self.detail_url(), params)
            self.assertEqual(detail.status_code, 200, detail.data)
            row = detail.data["data"]
            self.assertEqual(tuple(row[key] for key in
                             ("can_view_issues", "can_issue", "can_view_reports", "can_report", "can_receive_finished")),
                             actions)
            self.assertFalse(row["can_receive_semi"])
            if client is warehouse_user:
                self.assertIsNone(row["progress"])
                self.assertEqual(row["reporting_crafts"], [])
                self.assertEqual(row["reporting_employees"], [])
            else:
                self.assertTrue(row["reporting_employees"])
                self.assertTrue(all(person["workshop_id"] == str(assembly.pk) for person in row["reporting_employees"]))

        issues = "/api/v1/material-issues/"
        self.assertEqual(warehouse_user.get(issues).status_code, 200)
        self.assertEqual(warehouse_user.post(issues, {}, format="json").status_code, 403)
        requirement_response = workshop_user.get(f"{issues}requirements/", {
            **params, "production_task_id": self.task.pk, "product_line_id": self.product_line.pk,
        })
        self.assertEqual(requirement_response.status_code, 200, requirement_response.data)

        reports = "/api/v1/workshop-reporting/work-reports/"
        receipt = "/api/v1/assembly-finished-receipts/"
        scope = {"schedule_product_id": str(self.schedule_product.pk)}
        today = timezone.localdate().isoformat()
        line = scheme.lines.get()
        report_payload = {**scope, "production_date": today, "client_request_id": str(uuid.uuid4()),
                          "scheme_id": str(scheme.pk), "scheme_revision": scheme.revision, "lines": [{
                              "scheme_line_id": str(line.pk), "quantity": "2", "production_line": 1,
                              "workshop_employee_id": str(line.report_lines.get().workshop_employee_id),
                          }]}
        self.assertEqual(warehouse_user.post(reports, report_payload, format="json").status_code, 403)
        reported = workshop_user.post(reports, report_payload, format="json")
        self.assertEqual(reported.status_code, 201, reported.data)

        self.assertEqual(warehouse_user.get(f"{receipt}preview/", scope).status_code, 403)
        preview = workshop_user.get(f"{receipt}preview/", scope)
        self.assertEqual(preview.status_code, 200, preview.data)
        receipt_payload = {**scope, "request_id": str(uuid.uuid4()), "receipt_date": today, "received_quantity": 3}
        self.assertEqual(warehouse_user.post(receipt, receipt_payload, format="json").status_code, 403)
        saved = workshop_user.post(receipt, receipt_payload, format="json", HTTP_IF_MATCH=preview["ETag"])
        self.assertEqual(saved.status_code, 201, saved.data)
        record = FinishedGoodsReceipt.objects.get(pk=saved.data["data"]["id"])
        self.assertEqual((record.status, record.remaining_quantity, record.location_id), ("PENDING", 0, None))
        finished_warehouse = Warehouse.objects.create(warehouse_number="MOBILE-ROLE-FG", warehouse_name="测试成品仓",
                                                       warehouse_type="FINISHED")
        zone = WarehouseZone.objects.create(warehouse=finished_warehouse, zone_name="测试库区")
        location = WarehouseLocation.objects.create(zone=zone, location_number="A01")
        confirm_url = f"{receipt}{record.pk}/confirm/"
        location_payload = {"location_id": str(location.pk)}
        self.assertEqual(workshop_user.post(confirm_url, location_payload, format="json", HTTP_IF_MATCH=saved["ETag"]).status_code, 403)
        confirmed = warehouse_user.post(confirm_url, location_payload, format="json", HTTP_IF_MATCH=saved["ETag"])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        record.refresh_from_db()
        self.assertEqual((record.status, record.remaining_quantity, record.location_id), ("CONFIRMED", 3, location.pk))

        replay = workshop_user.post(receipt, receipt_payload, format="json", HTTP_IF_MATCH=preview["ETag"])
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(replay.data["data"]["id"], str(record.pk))
        RoleGrantResource.objects.filter(
            grant__role__role_code="ASSEMBLY_DIRECTOR",
            grant__permission__content_type__app_label="inventory",
            grant__permission__codename="add_finishedgoodsreceipt",
        ).update(workshop=self.workshop)
        denied_replay = workshop_user.post(receipt, receipt_payload, format="json", HTTP_IF_MATCH=preview["ETag"])
        self.assertEqual(denied_replay.status_code, 404, denied_replay.data)
        self.assertEqual(FinishedGoodsReceipt.objects.count(), 1)

    def test_receipt_action_scope_applies_to_options_preview_and_submit(self):
        assembly, _ = self.add_workshop()
        seed_reported_assembly(self.product_line, self.employee, plan=self.schedule_product, quantity=10)
        client = self.login_with_confirmed_role("ASSEMBLY_DIRECTOR", assembly, receipt_workshop=self.workshop)
        detail = client.get(self.detail_url(), self.detail_params(assembly, "ASSEMBLY"))
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertFalse(detail.data["data"]["can_receive_finished"])
        scope = {"schedule_product_id": str(self.schedule_product.pk)}
        receipt = "/api/v1/assembly-finished-receipts/"
        options = client.get("/api/v1/workshop-mobile/finished-receipt-options/", scope)
        preview = client.get(f"{receipt}preview/", scope)
        candidates = client.get(f"{receipt}candidates/")
        submitted = client.post(receipt, {
            **scope, "request_id": str(uuid.uuid4()), "receipt_date": timezone.localdate().isoformat(), "received_quantity": 1,
        }, format="json", HTTP_IF_MATCH=preview.get("ETag", '"unavailable"'))
        for name, response in (("options", options), ("preview", preview), ("submit", submitted)):
            with self.subTest(action=name):
                self.assertEqual(response.status_code, 404, response.data)
        self.assertEqual(candidates.status_code, 200, candidates.data)
        self.assertEqual(candidates.data["data"]["items"], [])
        self.assertFalse(FinishedGoodsReceipt.objects.exists())

    def test_card_keeps_real_plan_identity_and_quantity_without_amounts(self):
        self.create_report()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["meta"]["total"], 1)
        row = response.data["data"][0]
        self.assertEqual(row["schedule_product_id"], str(self.schedule_product.pk))
        self.assertEqual(row["product_line_id"], str(self.product_line.pk))
        self.assertEqual(row["task_number"], self.task.task_number)
        self.assertEqual(Decimal(row["product"]["quantity"]), Decimal("100"))
        self.assertEqual(row["progress"]["percentage"], 1)
        self.assertEqual(Decimal(row["progress"]["reported_quantity"]), Decimal("2"))
        self.assertTrue(row["can_issue"])
        self.assertTrue(row["can_report"])
        self.assertNotIn("amount", str(response.data))
        self.assertNotIn("declared_price", str(response.data))

    def test_issue_only_grant_does_not_reveal_reports_or_cross_workshop(self):
        self.create_report()
        image = BusinessFile.objects.create(original_name="mobile-plan.png", storage_key="mobile-plan.png", content_type="image/png",
            size_bytes=1, uploaded_by_employee=self.employee, scan_status=FileScanStatus.CLEAN)
        self.product_line.image_file = image
        self.product_line.save(update_fields=["image_file"])
        other_workshop, _ = self.add_workshop()
        client, user = self.scoped_client({code: [self.workshop] for code in (ISSUE_VIEW, ISSUE_ADD, ISSUE_SUBMIT)})
        response = client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["meta"]["total"], 1)
        row = response.data["data"][0]
        self.assertTrue(row["can_issue"])
        self.assertFalse(row["can_report"])
        self.assertFalse(row["can_open_report"])
        self.assertFalse(row["can_view_reports"])
        self.assertIsNone(row["progress"])
        self.assertEqual(row["reporting_crafts"], [])
        self.assertIn("/material-issues/product-images/", row["product"]["image_url"])
        report_image = self.client.get(self.url).data["data"][0]["product"]["image_url"]
        self.assertIn("/work-report-tasks/", report_image)
        self.assertFalse(user.has_perm("production_scheduling.view_productionschedule"))
        detail = client.get(self.detail_url(), self.detail_params())
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertIn(str(self.worker.pk), [item["id"] for item in detail.data["data"]["recipients"]])
        self.assertEqual(detail.data["data"]["reporting_employees"], [])
        self.assertEqual(client.get(self.detail_url(), self.detail_params(other_workshop, "ASSEMBLY")).status_code, 404)
        image.scan_status = FileScanStatus.INFECTED
        image.save(update_fields=["scan_status"])
        self.assertIsNone(client.get(self.url).data["data"][0]["product"]["image_url"])

    def test_read_scope_cannot_borrow_write_scope_or_other_module_scope(self):
        other_workshop, _ = self.add_workshop()
        client, _ = self.scoped_client({ISSUE_VIEW: [self.workshop], ISSUE_ADD: [other_workshop], ISSUE_SUBMIT: [other_workshop], REPORT_VIEW: [other_workshop]})
        response = client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        metal = next(row for row in response.data["data"] if row["plan_category"] == "METAL")
        assembly = next(row for row in response.data["data"] if row["plan_category"] == "ASSEMBLY")
        self.assertFalse(metal["can_issue"])
        self.assertIsNone(metal["progress"])
        self.assertFalse(assembly["can_view_issues"])
        self.assertFalse(assembly["can_issue"])

    def test_empty_resources_cannot_select_any_plan(self):
        client, _ = self.scoped_client({ISSUE_VIEW: [], REPORT_VIEW: []})
        response = client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"], [])
        self.assertEqual(client.get(self.detail_url(), self.detail_params()).status_code, 404)

    def test_report_view_and_add_are_separate_and_people_are_workshop_scoped(self):
        self.create_approved_scheme()
        other_workshop, _ = self.add_workshop()
        other_worker = production_employee(workshop=other_workshop, position="操作工", name="其他车间员工", is_supervisor=False)
        client, user = self.scoped_client({REPORT_VIEW: [self.workshop], REPORT_ADD: [other_workshop]})
        response = client.get(self.detail_url(), self.detail_params())
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data["data"]
        self.assertFalse(data["can_report"])
        self.assertFalse(data["can_open_report"])
        self.assertIsNotNone(data["progress"])
        self.assertEqual(data["recipients"], [])
        self.assertIn(str(self.worker.pk), [item["id"] for item in data["reporting_employees"]])
        self.assertNotIn(str(other_worker.pk), [item["id"] for item in data["reporting_employees"]])
        self.assertFalse(user.has_perm("production_tasks.view_productiontask"))

    def test_missing_scheme_completion_and_task_state_are_explicit(self):
        missing = self.client.get(self.url).data["data"][0]
        self.assertFalse(missing["can_report"])
        self.assertTrue(missing["can_open_report"])
        self.assertIsNone(missing["progress"]["percentage"])
        self.assertIn("已批准", missing["report_reason"])
        self.create_approved_scheme()
        self.task.status = ProductionTaskStatus.PAUSED
        self.task.save(update_fields=["status", "updated_at"])
        paused = self.client.get(self.url).data["data"][0]
        self.assertFalse(paused["can_issue"])
        # 既有报工服务允许暂停任务补报，手机读取不能暗加新业务限制。
        self.assertTrue(paused["can_report"])
        scheme = self.client.get("/api/v1/workshop-reporting/work-reports/price-context/", {
            "product_line_id": str(self.product_line.pk), "schedule_product_id": str(self.schedule_product.pk),
            "workshop_id": str(self.workshop.pk), "craft_id": str(self.craft.pk), "production_date": timezone.localdate().isoformat(),
        }).data["data"]
        saved = self.client.post("/api/v1/workshop-reporting/work-reports/", {
            "client_request_id": str(uuid.uuid4()), "production_date": timezone.localdate().isoformat(),
            "schedule_product_id": str(self.schedule_product.pk), "scheme_id": scheme["id"], "scheme_revision": scheme["revision"],
            "confirm_plan_completion": True,
            "lines": [{"scheme_line_id": scheme["lines"][0]["id"], "workshop_employee_id": str(self.worker.pk), "quantity": "200"}],
        }, format="json")
        self.assertEqual(saved.status_code, 201, saved.data)
        completed = self.client.get(self.url).data["data"][0]
        self.assertFalse(completed["can_report"])
        self.assertFalse(completed["can_open_report"])
        self.assertIn("完成", completed["report_reason"])

    def test_search_filters_pagination_and_removed_sources(self):
        task, _, _, _ = self.add_task()
        first = self.client.get(self.url, {"page_size": 1})
        second = self.client.get(self.url, {"page_size": 1, "page": 2})
        self.assertEqual(first.data["meta"]["total"], 2)
        self.assertNotEqual(first.data["data"][0]["key"], second.data["data"][0]["key"])
        searched = self.client.get(self.url, {"search": task.task_number})
        self.assertEqual([row["production_task_id"] for row in searched.data["data"]], [str(task.pk)])
        self.assertEqual(self.client.get(self.url, {"status": "IN_PRODUCTION"}).data["meta"]["total"], 1)
        self.schedule.record_status = ScheduleStatus.VOID
        self.schedule.version += 1
        self.schedule.void_reason = "手机定向测试"
        self.schedule.voided_at = timezone.now()
        self.schedule.voided_by_employee = self.employee
        self.schedule.save()
        self.assertEqual(self.client.get(self.detail_url(), self.detail_params()).status_code, 404)

    def test_desktop_and_mobile_page_by_task_and_return_all_matching_task_members(self):
        _, second = self.add_product(self.task, self.schedule, 2)
        second.product_snapshot = {**second.product_snapshot, "product_name": "折叠凳", "color_name": "藏青"}
        second.save(update_fields=["product_snapshot"])
        other_task, _, _, _ = self.add_task()
        for url, category, member_id in (
            (self.url, "plan_category", "schedule_product_id"),
            ("/api/v1/production-schedule-items/", "category", "id"),
        ):
            with self.subTest(url=url):
                filters = {category: "METAL", "page_by": "task", "page_size": 1}
                for term in ("藏青", "折叠凳", self.task.task_number):
                    response = self.client.get(url, {**filters, "search": term})
                    self.assertEqual(response.status_code, 200, response.data)
                    self.assertEqual(response.data["meta"]["total"], 1)
                    self.assertEqual([row[member_id] for row in response.data["data"]],
                                     [str(self.schedule_product.pk), str(second.pk)])
                pages = [self.client.get(url, {**filters, "page": n}).data for n in (1, 2)]
                self.assertEqual([page["meta"]["total"] for page in pages], [2, 2])
                self.assertCountEqual([{r["production_task_id"] for r in page["data"]} for page in pages],
                                      [{str(self.task.pk)}, {str(other_task.pk)}])
                self.assertEqual(self.client.get(url, {category: "METAL"}).data["meta"]["total"], 3)
                self.assertEqual(self.client.get(url, {category: "METAL", "page_by": "invalid"}).status_code, 400)

        second.metal_return_date = self.schedule_product.metal_return_date + timedelta(days=2)
        second.save(update_fields=["metal_return_date"])
        desktop = "/api/v1/production-schedule-items/"
        query = {"page_by": "task", "category": "METAL", "search": self.task.task_number}
        matching_date = self.client.get(desktop, {**query, "date_from": second.metal_return_date}).data
        self.assertEqual([row["id"] for row in matching_date["data"]], [str(self.schedule_product.pk), str(second.pk)])
        exact_plan = self.client.get(desktop, {**query, "schedule_product_id": second.pk}).data
        self.assertEqual([row["id"] for row in exact_plan["data"]], [str(second.pk)])

    def test_task_group_never_returns_or_matches_a_hidden_member(self):
        _, second = self.add_product(self.task, self.schedule, 2)
        second.product_snapshot = {**second.product_snapshot, "color_name": "仓蓝"}
        second.save(update_fields=["product_snapshot"])
        _, craft = self.add_workshop()
        second.crafts.update(craft=craft, craft_name_snapshot=craft.name, plan_category="ASSEMBLY")
        client, _ = self.scoped_client({REPORT_VIEW: [self.workshop],
                                        "production_scheduling.view_productionschedule": [self.workshop]})
        for url, params, member_id in (
            (self.url, {}, "schedule_product_id"),
            ("/api/v1/production-schedule-items/", {"category": "METAL"}, "id"),
        ):
            with self.subTest(url=url):
                filters = {**params, "page_by": "task"}
                found = client.get(url, {**filters, "search": self.task.task_number})
                self.assertEqual(found.status_code, 200, found.data)
                self.assertEqual([row[member_id] for row in found.data["data"]], [str(self.schedule_product.pk)])
                self.assertEqual(client.get(url, {**filters, "search": "仓蓝"}).data["meta"]["total"], 0)

    def test_input_and_authentication_boundaries(self):
        anonymous = APIClient()
        self.assertEqual(anonymous.get(self.url).status_code, 401)
        client, _ = self.scoped_client({})
        self.assertEqual(client.get(self.url).status_code, 403)
        for params in ({"page_size": 101}, {"page": 0}, {"workshop_id": "invalid"}, {"plan_category": "INVALID"},
                       {"status": "INVALID"}, {"production_date": "not-a-date"}, {"search": "x" * 201}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, params).status_code, 400)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 400)
        self.assertEqual(self.client.get(f"{self.url}{uuid.uuid4()}/", self.detail_params()).status_code, 404)

    def test_cards_do_not_add_queries_per_product(self):
        self.client.get(self.url)
        with CaptureQueriesContext(connection) as baseline:
            self.client.get(self.url)
        for number in range(2, 12):
            self.add_product(self.task, self.schedule, number)
        with CaptureQueriesContext(connection) as expanded:
            response = self.client.get(self.url)
        self.assertEqual(response.data["meta"]["total"], 11)
        self.assertLessEqual(len(expanded), len(baseline) + 2)

    def test_disappearing_scope_between_pagination_and_read_is_safe(self):
        for detail in (False, True):
            with self.subTest(detail=detail), patch("apps.workshop_mobile.selectors.visible_plan_links", side_effect=[plan_links(), plan_links().none()]):
                response = self.client.get(self.detail_url() if detail else self.url, self.detail_params() if detail else {})
                if detail:
                    self.assertEqual(response.status_code, 404, response.data)
                else:
                    self.assertEqual(response.status_code, 200, response.data)
                    self.assertEqual(response.data["data"], [])

    def test_price_context_isolates_selected_schedule_but_preserves_legacy_total(self):
        original_report = self.create_report()
        self.schedule.record_status = ScheduleStatus.VOID
        self.schedule.version += 1
        self.schedule.void_reason = "手机累计隔离测试"
        self.schedule.voided_at = timezone.now()
        self.schedule.voided_by_employee = self.employee
        self.schedule.save()
        self.task.status = ProductionTaskStatus.READY
        self.task.save(update_fields=["status", "updated_at"])
        new_schedule = self.copy_row(self.schedule, schedule_number="PC-MOBILE-NEW", record_status=ScheduleStatus.ACTIVE,
            client_request_id=uuid.uuid4(), void_reason="", voided_at=None, voided_by_employee_id=None)
        new_product = self.copy_row(self.schedule_product, schedule_id=new_schedule.pk)
        ProductionScheduleProductCraft.objects.create(schedule_product=new_product, craft=self.craft,
            craft_type_snapshot=CraftType.INTERNAL, craft_name_snapshot=self.craft.name, plan_category=PlanCategory.METAL)
        self.copy_report(original_report, scheduled=new_product, quantity="3")
        self.task.status = ProductionTaskStatus.IN_PRODUCTION
        self.task.save(update_fields=["status", "updated_at"])
        url = "/api/v1/workshop-reporting/work-reports/price-context/"
        params = {"product_line_id": str(self.product_line.pk), "workshop_id": str(self.workshop.pk),
                  "craft_id": str(self.craft.pk), "production_date": timezone.localdate().isoformat()}
        legacy = self.client.get(url, params)
        self.assertEqual(legacy.status_code, 200, legacy.data)
        self.assertEqual(Decimal(legacy.data["data"]["lines"][0]["cumulative_quantity"]), Decimal("5"))
        selected = self.client.get(url, {**params, "schedule_product_id": str(new_product.pk)})
        self.assertEqual(selected.status_code, 200, selected.data)
        self.assertEqual(Decimal(selected.data["data"]["lines"][0]["cumulative_quantity"]), Decimal("3"))
        self.assertEqual(Decimal(selected.data["data"]["lines"][0]["production_date_quantity"]), Decimal("3"))
        self.assertEqual(self.client.get(url, {**params, "schedule_product_id": str(uuid.uuid4())}).status_code, 404)

    def test_report_history_category_uses_schedule_snapshot_and_preserves_old_contract(self):
        report = self.create_report()
        url = "/api/v1/workshop-reporting/work-reports/"
        params = {"schedule_product_id": str(self.schedule_product.pk), "workshop_id": str(self.workshop.pk)}
        for category in (None, "METAL"):
            query = params if category is None else {**params, "plan_category": category}
            response = self.client.get(url, query)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual([row["id"] for row in response.data["data"]], [str(report.pk)])
        self.assertEqual(self.client.get(url, {**params, "plan_category": "CUTTING"}).data["data"], [])
        self.assertEqual(self.client.get(url, {**params, "plan_category": "INVALID"}).status_code, 400)
        self.add_workshop()
        self.schedule_product.crafts.filter(craft=self.craft).update(
            removed_at=timezone.now(), removed_by_employee=self.employee,
        )
        response = self.client.get(url, {**params, "plan_category": "METAL"})
        self.assertEqual([row["id"] for row in response.data["data"]], [str(report.pk)])

    def test_superuser_context_includes_active_workshops_without_plans_and_keeps_list_contract(self):
        empty_workshop, _ = Workshop.objects.get_or_create(name="车缝车间")
        Workshop.objects.get_or_create(name="敲布孔")
        response = self.client.get(self.context_url)
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data["data"]["workshop_filter"]
        self.assertTrue(data["enabled"])
        names = [item["name"] for item in data["options"]]
        expected = [name for name in FIXED_WORKSHOP_NAMES if Workshop.objects.filter(name=name, status=RecordStatus.ACTIVE).exists()]
        self.assertEqual(names, expected)
        self.assertIn(str(empty_workshop.pk), [item["id"] for item in data["options"]])
        self.assertEqual(data["default_id"], str(self.workshop.pk))
        self.assertEqual(self.client.get(self.url, {"workshop_id": str(empty_workshop.pk)}).data["data"], [])
        self.add_workshop()
        self.assertEqual(self.client.get(self.url).data["meta"]["total"], 2)

    def test_module_read_scope_enables_switch_without_granting_write_actions(self):
        for permission in (ISSUE_VIEW, REPORT_VIEW):
            with self.subTest(permission=permission):
                client, _ = self.scoped_client({permission: []}, scope="MODULE")
                response = client.get(self.context_url)
                self.assertEqual(response.status_code, 200, response.data)
                data = response.data["data"]["workshop_filter"]
                self.assertTrue(data["enabled"])
                self.assertEqual(len(data["options"]), Workshop.objects.filter(status=RecordStatus.ACTIVE).count())
                row = client.get(self.url).data["data"][0]
                self.assertFalse(row["can_issue"])
                self.assertFalse(row["can_open_report"])

    def test_workshop_only_single_multiple_and_empty_scopes_hide_switch(self):
        other_workshop, _ = self.add_workshop()
        for workshops in ([], [self.workshop], [self.workshop, other_workshop]):
            with self.subTest(count=len(workshops)):
                client, _ = self.scoped_client({ISSUE_VIEW: workshops, REPORT_VIEW: workshops})
                response = client.get(self.context_url)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["data"]["workshop_filter"], {"enabled": False, "options": [], "default_id": None})
                self.assertEqual(client.get(self.url).data["meta"]["total"], len(workshops))

    def test_context_rejects_missing_view_permission_and_inactive_identity(self):
        self.assertEqual(APIClient().get(self.context_url).status_code, 401)
        for grants in ({}, {ISSUE_ADD: []}, {REPORT_ADD: []}):
            client, _ = self.scoped_client(grants, scope="MODULE")
            self.assertEqual(client.get(self.context_url).status_code, 403)
        client, user = self.scoped_client({ISSUE_VIEW: []}, scope="MODULE")
        user.is_active = False
        user.save(update_fields=["is_active"])
        self.assertEqual(client.get(self.context_url).status_code, 403)
        for inactive_field in ("status", "archived_at"):
            client, user = self.scoped_client({ISSUE_VIEW: []}, scope="MODULE")
            employee = user.employee_profile
            setattr(employee, inactive_field, "INACTIVE" if inactive_field == "status" else timezone.now())
            employee.save(update_fields=[inactive_field])
            self.assertEqual(client.get(self.context_url).status_code, 403)

    def test_wide_write_scope_does_not_enable_read_switch(self):
        client, user = self.scoped_client({ISSUE_VIEW: [self.workshop], REPORT_ADD: []})
        RoleActionGrant.objects.filter(role__employee_assignments__employee__user=user,
            permission__codename="add_workreport").update(scope="MODULE")
        self.assertFalse(client.get(self.context_url).data["data"]["workshop_filter"]["enabled"])

    def test_legacy_reporting_global_scope_differs_from_assigned_workshops(self):
        client, user = self.legacy_client([REPORT_VIEW])
        grant_workshop_role(user.employee_profile, [REPORT_VIEW], [self.workshop])
        self.assertFalse(client.get(self.context_url).data["data"]["workshop_filter"]["enabled"])
        global_client, _ = self.legacy_client([REPORT_VIEW, "workshop_reporting.view_all_workreport"])
        response = global_client.get(self.context_url)
        self.assertTrue(response.data["data"]["workshop_filter"]["enabled"])
        self.assertEqual(len(response.data["data"]["workshop_filter"]["options"]), Workshop.objects.filter(status=RecordStatus.ACTIVE).count())

    def test_legacy_issue_switch_follows_task_scope_not_issue_view_all_name(self):
        client, _ = self.legacy_client([ISSUE_VIEW, "material_issues.view_all_materialissue"])
        self.assertFalse(client.get(self.context_url).data["data"]["workshop_filter"]["enabled"])
        self.assertEqual(client.get(self.url).data["data"], [])
        global_client, _ = self.legacy_client([ISSUE_VIEW, "production_tasks.view_all_productiontask"])
        self.assertTrue(global_client.get(self.context_url).data["data"]["workshop_filter"]["enabled"])
        self.assertEqual(global_client.get(self.url).data["meta"]["total"], 1)

    @override_settings(MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
    def test_legacy_context_when_resource_switches_are_disabled(self):
        client, _ = self.legacy_client([ISSUE_VIEW])
        self.assertFalse(client.get(self.context_url).data["data"]["workshop_filter"]["enabled"])
        for codes in ([ISSUE_VIEW, "production_tasks.view_all_productiontask"],
                      [REPORT_VIEW, "workshop_reporting.view_all_workreport"]):
            client, _ = self.legacy_client(codes)
            self.assertTrue(client.get(self.context_url).data["data"]["workshop_filter"]["enabled"])

    def test_manual_workshop_filter_cannot_expand_scoped_list_or_context(self):
        other_workshop, _ = self.add_workshop()
        client, _ = self.scoped_client({ISSUE_VIEW: [self.workshop], REPORT_VIEW: [self.workshop]})
        response = client.get(self.context_url, {"workshop_id": str(other_workshop.pk)})
        self.assertEqual(response.data["data"]["workshop_filter"], {"enabled": False, "options": [], "default_id": None})
        self.assertEqual(client.get(self.url, {"workshop_id": str(other_workshop.pk)}).data["data"], [])
        self.assertEqual(client.get(self.url, {"workshop_id": "invalid"}).status_code, 400)
        self.assertEqual(client.get(self.detail_url(), self.detail_params(other_workshop, "ASSEMBLY")).status_code, 404)

    def test_list_calculates_permissions_and_visible_plans_once(self):
        from apps.access_control import sales_policy
        codes = {ISSUE_VIEW: [self.workshop], REPORT_VIEW: [self.workshop], ISSUE_ADD: [self.workshop], ISSUE_SUBMIT: [self.workshop]}
        worker, _ = self.scoped_client(codes)
        for name, client in (("全部权限", self.client), ("车间权限", worker)):
            with self.subTest(name), patch.object(sales_policy, "effective_access", wraps=sales_policy.effective_access) as calculated, \
                    CaptureQueriesContext(connection) as queries:
                response = client.get(self.url, {"page_by": "task", "search": self.task.task_number})
            self.assertEqual(response.status_code, 200, response.data)
            self.assertTrue(response.data["data"])
            self.assertEqual(calculated.call_count, 1)
            # 可见范围只算一次，翻页计数和取本页都在结果里进行；读取内容前核对一次，本页半成品入库权限一次。
            heavy = [item for item in queries if "tube_outsourcing_order" in item["sql"]
                     and 'FROM "production_schedule_product_craft"' in item["sql"].split("WHERE")[0]]
            self.assertLessEqual(len(heavy), 3)
