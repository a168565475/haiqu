from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db.models.deletion import ProtectedError
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APITestCase

from apps.access_control.models import RoleGrantResource
from apps.access_control.tests.test_resource_scopes import grant_workshop_role
from apps.attendance.models import PersonalPunch
from apps.attendance.punch_views import PunchSubmission
from apps.core.api.exceptions import Conflict
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import WeComBinding, WeComConfig
from apps.workshop_config.models import Workshop
from apps.workshop_config.tests.factories import production_employee
from ..models import EmployeeWorkAssignment, PendingWorkReport, WageSchemeLine, WorkReport, WorkReportLine
from ..punch_reports import personal_assignments, prepare_punch_rows, save_punch_rows
from . import test_workshop_reporting_api as fixtures


class PunchWorkReportTests(APITestCase):
    scheme_payload = fixtures.WorkshopReportingApiTests.scheme_payload
    create_approved_scheme = fixtures.WorkshopReportingApiTests.create_approved_scheme
    route = "/api/v1/workshop-reporting/pending-work-reports/"

    def setUp(self):
        fixtures.WorkshopReportingApiTests.setUp(self)
        scheme = self.create_approved_scheme().data["data"]
        self.line = WageSchemeLine.objects.get(pk=scheme["lines"][0]["id"])
        self.assignment = EmployeeWorkAssignment.objects.create(employee=self.worker,
            schedule_product=self.schedule_product, work_item=self.line.work_item)
        self.today = timezone.localdate()

    def prepare(self, quantity):
        return prepare_punch_rows(self.worker, self.today, [{"assignment_id": self.assignment.pk, "quantity": quantity}])

    def capture(self, quantity):
        date, punch, prepared = self.today, uuid4(), self.prepare(quantity)
        save_punch_rows(self.worker, date, punch, prepared)
        save_punch_rows(self.worker, date, punch, prepared)
        return PendingWorkReport.objects.get(punch_id=punch)

    def login_punch_employee(self, employee):
        member_id = str(employee.pk)
        user = get_user_model().objects.create_user("punch-" + member_id)
        user.user_permissions.add(Permission.objects.get(content_type__app_label="inventory", codename="view_materialinbound"))
        employee.user = user
        employee.save(update_fields=["user"])
        config, _ = WeComConfig.objects.update_or_create(singleton=1, defaults={
            "corp_id": "test-corp", "enabled": True, "secret_ciphertext": encrypt_secret("test-only")})
        WeComBinding.objects.create(corp_id=config.corp_id, user_id=member_id, employee=employee, source="MANUAL")
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(user)
        session = client.session
        session["wecom_punch_identity"] = {"corp_id": config.corp_id, "user_id": member_id, "employee_id": member_id}
        session.save()
        client.get("/api/auth/me/")
        return client

    def assign_role(self, employee, code, *, ended=False):
        role, _ = RoleProfile.objects.get_or_create(role_code=code, defaults={
            "display_name": code, "auth_group": Group.objects.get_or_create(name="punch-" + code)[0],
        })
        now = timezone.now()
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role,
            effective_from=now-timedelta(days=2), effective_to=now-timedelta(days=1) if ended else None)

    @override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()], CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "wecom": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "punch-joint-api"},
    })
    def test_employee_checkout_persists_only_pending_lines_until_supervisor_confirms(self):
        self.worker.workshop_is_supervisor = True
        self.worker.workshop_position = "班组长"
        self.worker.save(update_fields=["workshop_is_supervisor", "workshop_position"])
        self.assign_role(self.worker, "METAL_DIRECTOR", ended=True)
        client = self.login_punch_employee(self.worker)
        assigned = client.get("/api/v1/workshop-reporting/my-punch-assignments/")
        self.assertEqual(assigned.status_code, 200, assigned.data)
        self.assertEqual([row["assignment_id"] for row in assigned.data["data"]["assignments"]], [str(self.assignment.pk)])
        assigned_row = assigned.data["data"]["assignments"][0]
        self.assertEqual(assigned_row["product_base_name"], self.product_line.product_name_snapshot)
        self.assertNotEqual(assigned_row["product_base_name"], assigned_row["product_name"])
        coords = {"latitude": 30.12, "longitude": 120.12}
        with patch("apps.attendance.punch_services.AttendanceClient") as client_type:
            upstream = client_type.return_value
            upstream.get_member_punch_rule.return_value = ("班组", [{"name": "厂区", "detail": "测试",
                                                          "radius_m": 100, **coords}], "")
            upstream.get_records.return_value = []
            path = "/api/v1/attendance/punch/"
            status = client.get(path)
            self.assertEqual(status.status_code, 200, status.data)
            body = {"shift": "evening", "report_lines": [{"assignment_id": str(self.assignment.pk), "quantity": 4}], **coords}
            headers = {"HTTP_IF_MATCH": status["ETag"], "HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
            missing = client.post(path, {**body, "report_lines": []}, format="json", **headers)
            self.assertIn(missing.status_code, (400, 409), missing.data)
            upstream.add_punch_record.assert_not_called()
            self.assertFalse(PendingWorkReport.objects.exists())
            response = client.post(path, body, format="json", **headers)
            self.assertEqual(response.status_code, 200, response.data)
            observed = upstream.add_punch_record.call_args.args[0]
            self.assertNotIn("report_lines", observed)
            self.assertNotIn("quantity", observed)
            self.assertIn(client.post(path, body, format="json", **headers).status_code, (409, 412))
            upstream.add_punch_record.assert_called_once()
        self.assertFalse(WorkReportLine.objects.exists())
        row = self.client.get(self.route).data["data"][0]
        self.assertEqual(row["quantity"], 4)
        result = self.client.post(self.route + row["id"] + "/confirm/", {}, format="json", HTTP_IF_MATCH=row["etag"])
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(WorkReportLine.objects.get().quantity, 4)

    @override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()], CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "wecom": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "punch-without-report"},
    })
    def test_exempt_roles_and_staff_without_work_can_clock_out_without_a_work_report(self):
        employees = [
            production_employee(workshop=self.workshop, position="操作工", name="无派工员工"),
            Employee.objects.create(employee_code="PUNCH-OFFICE", display_name="办公室员工"),
        ]
        for code in ("FACTORY_MANAGER", "METAL_DIRECTOR", "SEWING_DIRECTOR", "ASSEMBLY_DIRECTOR"):
            employee = production_employee(workshop=self.workshop, position="生产岗位", name=code)
            EmployeeWorkAssignment.objects.create(employee=employee, schedule_product=self.schedule_product,
                                                  work_item=self.assignment.work_item)
            self.assign_role(employee, code)
            employees.append(employee)
        coords = {"latitude": 30.12, "longitude": 120.12}
        path = "/api/v1/attendance/punch/"
        with patch("apps.attendance.punch_services.AttendanceClient") as client_type:
            upstream = client_type.return_value
            upstream.get_member_punch_rule.return_value = ("班组", [{"name": "厂区", "detail": "测试",
                                                          "radius_m": 100, **coords}], "")
            upstream.get_records.return_value = []
            for employee in employees:
                with self.subTest(employee=employee.display_name):
                    client = self.login_punch_employee(employee)
                    assigned = client.get("/api/v1/workshop-reporting/my-punch-assignments/")
                    self.assertEqual(assigned.status_code, 200, assigned.data)
                    self.assertEqual(assigned.data["data"]["assignments"], [])
                    status = client.get(path)
                    self.assertEqual(status.status_code, 200, status.data)
                    result = client.post(path, {"shift": "evening", **coords}, format="json",
                        HTTP_IF_MATCH=status["ETag"], HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
                    self.assertEqual(result.status_code, 200, result.data)
                    receipt = PersonalPunch.objects.get(employee=employee, direction="OUT")
                    self.assertEqual((receipt.status, receipt.report_rows), (PersonalPunch.Status.ACCEPTED, []))
            self.assertEqual(upstream.add_punch_record.call_count, len(employees))
        self.assertFalse(PendingWorkReport.objects.exists())

    @override_settings(MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_permission_scopes_match_workshop_and_price_change_keeps_original_quantity(self):
        pending = self.capture(7)
        other_shop, _ = Workshop.objects.get_or_create(name="装配车间")
        user = get_user_model().objects.create_user("limited-punch-reviewer")
        employee = Employee.objects.create(user=user, display_name="主管", employee_code="PUNCH-LIMITED")
        permissions = Permission.objects.filter(content_type__app_label="workshop_reporting",
                                                codename__in=["view_workreport", "add_workreport"])
        user.user_permissions.add(*permissions)
        grants = grant_workshop_role(employee, ["workshop_reporting.view_workreport", "workshop_reporting.add_workreport"],
                                     [other_shop])
        browser = APIClient()
        browser.force_authenticate(user)
        self.assertEqual(browser.get(self.route).data["meta"]["total"], 0)
        self.assertEqual(browser.get(self.route + "count/").data["data"]["count"], 0)
        self.assertEqual(browser.post(self.route + str(pending.pk) + "/confirm/", {}, format="json",
                                      HTTP_IF_MATCH='"version"').status_code, 404)
        RoleGrantResource.objects.filter(grant__in=grants).update(workshop=self.workshop)
        row = browser.get(self.route).data["data"][0]
        self.line.scheme.revision += 1
        self.line.scheme.save(update_fields=["revision"])
        self.assignment.delete()
        response = browser.post(self.route + row["id"] + "/confirm/", {}, format="json", HTTP_IF_MATCH=row["etag"])
        self.assertEqual(response.status_code, 409, response.data)
        pending.refresh_from_db()
        self.assertIsNone(pending.confirmed_at)
        self.assertEqual(pending.quantity, 7)
        self.assertFalse(WorkReport.objects.exists())

    def test_nested_integer_and_frozen_assignment(self):
        for quantity, expected in ((0, True), (4, True), (True, False), (2.5, False), ("2", False), (-1, False)):
            data = {"latitude": 30, "longitude": 120, "shift": "evening",
                    "report_lines": [{"assignment_id": str(self.assignment.pk), "quantity": quantity}]}
            self.assertEqual(PunchSubmission(data=data).is_valid(), expected)
        rows = personal_assignments(self.worker, self.today)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["assignment_id"], str(self.assignment.pk))
        self.assertEqual(rows[0]["task_number"], self.task.task_number)
        self.assertEqual(Decimal(rows[0]["completed_quantity"]), 0)
        self.assertEqual(prepare_punch_rows(self.employee, self.today, []), [])
        with self.assertRaises(Conflict):
            prepare_punch_rows(self.employee, self.today, [{"assignment_id": self.assignment.pk, "quantity": 1}])
        with self.assertRaises(Conflict):
            prepare_punch_rows(self.worker, self.today, [])
        with self.assertRaises(ValidationError):
            self.prepare(int(Decimal(rows[0]["required_quantity"])) + 1)
        self.assertFalse(PendingWorkReport.objects.exists())
        pending = self.capture(7)
        self.assignment.delete()
        row = self.client.get(self.route).data["data"][0]
        self.assertEqual((row["id"], row["quantity"]), (str(pending.pk), 7))

    def test_unapplied_pending_migration_has_actionable_response(self):
        with patch("apps.workshop_reporting.punch_reports.pending_schema_ready", return_value=False):
            for url in (self.route, self.route + "count/"):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 409, response.data)
                self.assertEqual(response.data["error"]["code"], "DATABASE_MIGRATION_REQUIRED")

    @override_settings(WORK_REPORT_DELETION_ENABLED=True, WORK_REPORT_HISTORY_ENABLED=True,
                       MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
    def test_current_schema_protects_captured_price_and_retains_deleted_report_receipt(self):
        row = self.capture(4)
        with self.assertRaises(ProtectedError) as protected:
            WageSchemeLine.objects.filter(pk=row.scheme_line_id).delete()
        self.assertIn(row, protected.exception.protected_objects)
        listing = self.client.get(self.route).data["data"][0]
        accepted = self.client.post(self.route + str(row.pk) + "/confirm/", {}, format="json", HTTP_IF_MATCH=listing["etag"])
        self.assertEqual(accepted.status_code, 200, accepted.data)
        url = "/api/v1/workshop-reporting/work-reports/" + accepted.data["data"]["report_id"] + "/"
        header = self.client.get(url)["ETag"]
        deleted = self.client.delete(url, {"reason": "测试撤销报工"}, format="json", HTTP_IF_MATCH=header)
        self.assertEqual(deleted.status_code, 204, deleted.data)
        row.refresh_from_db()
        self.assertIsNone(row.report_id)
        self.assertIsNotNone(row.confirmed_at)

    def test_confirm_once_and_find_the_checked_zero(self):
        self.assertFalse(WorkReportLine.objects.exists())
        for quantity in (3, 0):
            pending = self.capture(quantity)
            self.assertEqual(self.client.get(self.route + "count/").data["data"]["count"], 1)
            row = next(r for r in self.client.get(self.route).data["data"] if r["id"] == str(pending.pk))
            url = self.route + row["id"] + "/confirm/"
            self.assertEqual(self.client.post(url, {}, format="json").status_code, 428)
            self.assertEqual(self.client.post(url, {}, format="json", HTTP_IF_MATCH='"old"').status_code, 412)
            self.assertEqual(self.client.post(url, {"quantity": 2}, format="json", HTTP_IF_MATCH=row["etag"]).status_code, 400)
            saved = self.client.post(url, {}, format="json", HTTP_IF_MATCH=row["etag"])
            self.assertEqual(saved.status_code, 200, saved.data)
            self.assertEqual(saved.data["data"]["status"], "CONFIRMED")
            self.assertEqual(bool(saved.data["data"]["report_id"]), bool(pending.quantity))
            replay = self.client.post(url, {}, format="json", HTTP_IF_MATCH=row["etag"])
            self.assertEqual(replay.data, saved.data)
        final_lines = WorkReportLine.objects.filter(report__production_date=self.today)
        self.assertEqual(list(final_lines.values_list("workshop_employee_id", "quantity")), [(self.worker.pk, 3)])
        self.assertEqual(WorkReport.objects.count(), 1)
        self.assertEqual(self.client.get(self.route).data["meta"]["total"], 0)
        checked = self.client.get(self.route, {"status": "CONFIRMED", "date": self.today.isoformat()})
        self.assertEqual(checked.data["meta"]["total"], 2)
        self.assertEqual(self.client.get(self.route + "count/").data["data"]["count"], 0)
        self.assertEqual(self.client.get(self.route, {"date": str(self.today - timedelta(days=1)),
                                                     "status": "CONFIRMED"}).data["meta"]["total"], 0)

    def test_final_quota_checked_again_and_unprivileged_employee_cannot_confirm(self):
        required = int(Decimal(self.prepare(0)[0]["required_quantity"]))
        waiting, late_rows = self.capture(required), self.prepare(1)
        listing = {row["id"]: row for row in self.client.get(self.route).data["data"]}
        url = self.route + str(waiting.pk) + "/confirm/"
        etag = listing[str(waiting.pk)]["etag"]
        outsider = get_user_model().objects.create_user("no-report-permission")
        Employee.objects.create(user=outsider, display_name="测试", employee_code="PUNCH-NO-ACCESS")
        browser = APIClient()
        browser.force_authenticate(outsider)
        self.assertEqual(browser.get(self.route).status_code, 403)
        self.assertEqual(browser.get(self.route + "count/").status_code, 403)
        self.assertEqual(browser.post(url, {}, format="json", HTTP_IF_MATCH=etag).status_code, 403)
        confirm = self.client.post(url, {}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(confirm.status_code, 400, confirm.data)
        self.assertIn("confirm_plan_completion", confirm.data["error"]["field_errors"])
        accepted = self.client.post(url, {"confirm_plan_completion": True}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(accepted.status_code, 200, accepted.data)
        punch_id = uuid4()
        save_punch_rows(self.worker, self.today, punch_id, late_rows)
        last = PendingWorkReport.objects.get(punch_id=punch_id)
        listing = {row["id"]: row for row in self.client.get(self.route).data["data"]}
        remaining = self.client.post(self.route + str(last.pk) + "/confirm/", {},
                                     format="json", HTTP_IF_MATCH=listing[str(last.pk)]["etag"])
        self.assertEqual(remaining.status_code, 400, remaining.data)
        last.refresh_from_db()
        self.assertIsNone(last.confirmed_at)
