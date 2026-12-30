"""新版考勤月表工作台单元测试：矩阵聚合、人工修正、工资估算、自动员工同步、Excel 导出。"""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
import uuid

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.access_control.models import RoleActionGrant
from apps.attendance.models import (
    AttendanceDayOverride,
    AttendanceMember,
    AttendanceMonth,
    AttendancePerson,
    AttendanceRecord,
    AttendanceRuleSchedule,
    AttendanceSalaryAdjustment,
    AttendanceSyncRun,
    AttendanceWorkbenchConfig,
    EmployeePayrollProfile,
    PayrollItem,
)
from apps.attendance.source import BEIJING
from apps.attendance.workbench_selectors import build_matrix, directory_nodes
from apps.attendance.workbench_services import (
    build_nightly_report_text,
    export_matrix_xlsx,
    send_nightly_attendance_push,
    sync_wecom_employees_auto,
)
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeOrganizationAssignment, EmployeeRoleAssignment, OrganizationUnit, RoleProfile
from apps.wecom.client import WeComError
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import NotificationEvent, WeComBinding, WeComConfig, WeComDepartmentMapping
from apps.wecom.notification_selectors import inbox_queryset, recipient_payload, recipient_target, unread_count
from apps.workshop_config.models import Workshop


@override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()], ACCESS_MANAGEMENT_ENABLED=True)
class AttendanceWorkbenchTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("wb-admin", "wb@example.com", "pass123456")
        self.employee = Employee.objects.create(
            user=self.user,
            employee_code="EMP-WB-001",
            display_name="管理员",
        )
        self.config, _ = WeComConfig.objects.update_or_create(
            singleton=1,
            defaults={
                "corp_id": "ww-test-corp",
                "agent_id": "1000010",
                "erp_origin": "https://example.test",
                "enabled": True,
                "secret_ciphertext": encrypt_secret("test-only"),
            },
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.period = AttendanceMonth.objects.create(corp_id="ww-test-corp", month="2026-11")
        self.run = AttendanceSyncRun.objects.create(
            period=self.period,
            idempotency_key=uuid.uuid4(),
            config_version="v1",
            requested_by="test",
            status=AttendanceSyncRun.Status.SUCCESS,
            scanned_members=1,
            finished_at=timezone.now(),
        )
        self.period.active_run = self.run
        self.period.save(update_fields=["active_run"])

        self.person = AttendancePerson.objects.create(corp_id="ww-test-corp", user_id="zhangsan")
        self.member = AttendanceMember.objects.create(
            run=self.run, person=self.person, user_id="zhangsan", name="张三"
        )

        # 2026-11-02 (周一) 正常上下班打卡
        AttendanceRecord.objects.create(
            run=self.run,
            kind="raw",
            step_index=0,
            row_index=0,
            user_id="zhangsan",
            date=date(2026, 11, 2),
            payload={
                "name": "张三",
                "department_name": "生产部",
                "checkin_time": datetime(2026, 11, 2, 8, 1, tzinfo=BEIJING).isoformat(),
                "checkin_type": "上班打卡",
                "group_name": "工厂班次",
                "exceptions": [],
            },
        )
        AttendanceRecord.objects.create(
            run=self.run,
            kind="raw",
            step_index=0,
            row_index=1,
            user_id="zhangsan",
            date=date(2026, 11, 2),
            payload={
                "name": "张三",
                "department_name": "生产部",
                "checkin_time": datetime(2026, 11, 2, 17, 35, tzinfo=BEIJING).isoformat(),
                "checkin_type": "下班打卡",
                "group_name": "工厂班次",
                "exceptions": [],
            },
        )
        AttendanceRecord.objects.create(
            run=self.run,
            kind="daily",
            step_index=1,
            row_index=0,
            user_id="zhangsan",
            date=date(2026, 11, 2),
            payload={
                "name": "张三",
                "department_name": "生产部",
                "group_name": "工厂班次",
                "schedule_name": "白班",
                "checkin_count": 2,
                "standard_work_sec": 28800,
                "regular_work_sec": 30600,
                "exceptions": [],
                "sp_items": [],
                "ot_info": None,
            },
        )

    def test_daily_advances_preserve_manual_amount_on_edit_clear_and_payroll_refresh(self):
        WeComBinding.objects.create(
            corp_id=self.config.corp_id, user_id=self.member.user_id, member_name=self.member.name,
            employee=self.employee, source="AUTO",
        )
        EmployeePayrollProfile.objects.create(employee=self.employee, is_factory_payroll=True, base_salary=10000)
        root = "/api/v1/attendance/"
        month = {"month": self.period.month}
        generate = root + "payroll/generate/"
        self.assertEqual(self.client.post(generate, month, format="json").status_code, 200)
        item = PayrollItem.objects.get(user_id=self.member.user_id)
        result = self.client.put(
            root + f"payroll/items/{item.pk}/", {"post_tax_deduction": 200}, format="json"
        )
        self.assertEqual(result.status_code, 200)
        item.refresh_from_db()
        baseline = item.net_salary
        original_tax = item.income_tax_amount

        def edit_day(day, changes, expected):
            override = {"user_id": self.member.user_id, "work_date": f"2026-11-{day:02d}", **changes}
            response = self.client.put(root + "matrix/override/", override, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            item.refresh_from_db()
            self.assertEqual(item.post_tax_deduction, Decimal(expected))
            self.assertEqual(item.income_tax_amount, original_tax)
            self.assertEqual(item.net_salary, baseline - Decimal(expected) + 200)

        edit_day(2, {"advance_amount": 100, "advance_reason": "当日预支"}, 300)
        edit_day(3, {"advance_amount": "20.25"}, "320.25")
        edit_day(2, {"advance_amount": 150}, "370.25")
        for _ in range(2):
            self.assertEqual(self.client.post(generate, month, format="json").status_code, 200)
            item.refresh_from_db()
            self.assertEqual(item.post_tax_deduction, Decimal("370.25"))
            self.assertEqual(len(item.attendance_deduction_detail["daily_advances"]), 2)
        edit_day(3, {"clear": True}, 350)
        edit_day(2, {"advance_amount": 0}, 200)
        self.assertEqual(self.client.post(root + "payroll/status/", {**month, "status": "CONFIRMED"},
                                          format="json").status_code, 200)
        edit_day(2, {"advance_amount": 75}, 200)

    def test_fine_and_advance_use_only_deltas_in_draft_and_never_touch_locked_payroll(self):
        WeComBinding.objects.create(corp_id=self.config.corp_id, user_id=self.member.user_id,
                                    employee=self.employee, source="AUTO", member_name=self.member.name)
        EmployeePayrollProfile.objects.create(employee=self.employee, is_factory_payroll=True, base_salary=12500)
        root = "/api/v1/attendance/"
        month = {"month": self.period.month, "pay_date": "2026-12-08"}
        generate = root + "payroll/generate/"
        self.assertEqual(self.client.post(generate, month, format="json").status_code, 200)
        item = PayrollItem.objects.get()
        edit = root + f"payroll/items/{item.pk}/"
        manual = {"fine_amount": 80, "post_tax_deduction": 200}
        self.assertEqual(self.client.put(edit, manual, format="json").status_code, 200)
        item.refresh_from_db()
        gross = item.gross_salary
        day = {"user_id": item.user_id, "work_date": "2026-11-02"}
        for changes, fine, advance in [
            ({"fine_amount": 40, "advance_amount": 100}, 120, 300),
            ({"fine_amount": 10, "advance_amount": 80}, 90, 280),
            ({"clear": True}, 80, 200),
        ]:
            self.assertEqual(self.client.put(root + "matrix/override/", {**day, **changes}, format="json").status_code, 200)
            for refresh in (False, True, True):
                if refresh:
                    self.assertEqual(self.client.post(generate, month, format="json").status_code, 200)
                item.refresh_from_db()
                self.assertEqual((item.fine_amount, item.post_tax_deduction), (fine, advance))
                self.assertEqual(item.gross_salary, gross + 80 - fine)
                self.assertEqual(item.net_salary, item.gross_salary - item.income_tax_amount - advance)
        status = root + "payroll/status/"
        self.assertEqual(self.client.post(status, {**month, "status": "CONFIRMED"}, format="json").status_code, 200)
        self.assertEqual(self.client.post(generate, month, format="json").status_code, 409)
        self.assertEqual(self.client.put(edit, {"fine_amount": 1}, format="json").status_code, 409)
        self.assertEqual(self.client.put(root + "matrix/override/", {**day, "fine_amount": 33, "advance_amount": 60},
                                         format="json").status_code, 200)
        item.refresh_from_db()
        self.assertEqual((item.fine_amount, item.post_tax_deduction), (80, 200))

    def test_departure_prorates_once_and_preserves_manual_adjustment(self):
        employee = Employee.objects.create(employee_code="LEAVE_TEST", display_name="测试离职员工")
        WeComBinding.objects.create(corp_id=self.config.corp_id, user_id=self.member.user_id,
                                    employee=employee, source="AUTO", member_name=self.member.name)
        EmployeePayrollProfile.objects.create(employee=employee, is_factory_payroll=True, base_salary=12500)
        month = {"month": self.period.month}

        def refresh():
            result = self.client.post("/api/v1/attendance/payroll/generate/", month, format="json")
            self.assertEqual(result.status_code, 200, result.data)
            return PayrollItem.objects.get()
        self.assertEqual(refresh().base_salary, 12500)
        employee.left_at = date(2026, 11, 14)
        employee.save(update_fields=["left_at"])
        # 11 月共 25 个应出勤日，14 日止 12 个。
        for _ in range(2):
            item = refresh()
            self.assertEqual(item.base_salary, 6000)
            self.assertEqual(item.full_attendance_bonus, 0)
            self.assertEqual(item.attendance_deduction_detail["active_workdays"], 12)
        AttendanceSalaryAdjustment.objects.create(
            corp_id=self.config.corp_id, month=self.period.month, user_id=self.member.user_id,
            base_salary=6600, full_attendance_bonus=0, updated_by_employee=self.employee,
        )
        self.assertEqual(refresh().base_salary, 6600)

    def test_payroll_department_filters_match_visible_rows_and_totals(self):
        company = OrganizationUnit.objects.get(unit_code="HAIQU")
        production = OrganizationUnit.objects.create(unit_code="DEPT_PRODUCTION", unit_name="生产部", parent=company)
        self.employee.workshop = Workshop.objects.get(name="金工车间")
        self.employee.save(update_fields=["workshop"])
        EmployeeOrganizationAssignment.objects.create(
            employee=self.employee, organization_unit=production, effective_from=timezone.now(),
        )
        WeComBinding.objects.create(corp_id=self.config.corp_id, user_id=self.member.user_id,
                                    employee=self.employee, source="AUTO", member_name=self.member.name)
        EmployeePayrollProfile.objects.create(employee=self.employee, is_factory_payroll=True, base_salary=12500)
        root = "/api/v1/attendance/payroll/"
        month = {"month": self.period.month}
        self.assertEqual(self.client.post(root + "generate/", month, format="json").status_code, 200)
        item = PayrollItem.objects.get()
        for key in [str(production.pk), "workshop:金工车间"]:
            data = self.client.get(root, {**month, "directory": key}).json()["data"]
            self.assertEqual(data["summary"]["employee_count"], 1)
            self.assertEqual(data["summary"]["net_salary_total"], float(item.net_salary))
            self.assertEqual(data["items"][0]["workshop_name"], "金工车间")
        other = self.client.get(root, {**month, "directory": "workshop:装配车间"}).json()["data"]
        self.assertEqual(other["items"], [])
        self.assertEqual(other["summary"]["net_salary_total"], 0)
        self.assertEqual(self.client.get(root + "export/", {**month, "directory": "workshop:未知"}).status_code, 400)

    @patch("apps.attendance.workbench_services.WeComClient")
    def test_submission_is_past_month_only_unique_and_notifies_only_cashier(self, client_cls):
        cashier = Employee.objects.create(employee_code="TEST_FINANCE", display_name="邵晓丽")
        for uid, emp in [("test_cashier", cashier), ("test_admin", self.employee)]:
            WeComBinding.objects.create(corp_id=self.config.corp_id, user_id=uid, member_name=emp.display_name,
                                        employee=emp, source="AUTO")
        root = "/api/v1/attendance/"
        submit = root + "matrix/submit/"
        month = {"month": self.period.month}
        with patch("apps.attendance.workbench_services.timezone.now", return_value=datetime(2026, 12, 1, tzinfo=BEIJING)):
            for value in ["2026-12", "2027-01", "2026-10"]:
                self.assertEqual(self.client.post(submit, {"month": value}, format="json").status_code, 409)
            self.assertEqual(self._employee_client().post(submit, month, format="json").status_code, 403)
            self.assertEqual(AttendanceMonth.objects.count(), 1)
            client_cls.assert_not_called()
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(submit, month, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                client_cls.assert_not_called()
            send = client_cls.return_value.send_text
            send.assert_called_once()
            self.assertEqual(send.call_args.args[0], "test_cashier")
            self.assertIn("/payroll?month=2026-11", send.call_args.args[1])
            self.assertEqual(self.client.post(submit, month, format="json").status_code, 409)
            self.assertEqual(send.call_count, 1)
            submitted = self.client.get(root + "payroll/", month).json()["data"]["attendance_submission"]
            self.assertTrue(submitted["submitted"])
            self.assertEqual(submitted["submitted_by_name"], self.employee.display_name)
            self.assertFalse(PayrollItem.objects.exists())
            self.assertEqual(self.client.post(submit, {**month, "action": "RECALL"}, format="json").status_code, 200)
            self.assertFalse(self.client.get(root + "matrix/", month).json()["data"]["submission"]["submitted"])
            self.assertEqual(AuditLog.objects.filter(object_type="ATTENDANCE_MONTH_SUBMISSION").count(), 2)

    def _finance_recipient(self, *, bound=True):
        user = get_user_model().objects.create_user("month-test-finance")
        user.user_permissions.add(Permission.objects.get(content_type__app_label="attendance", codename="view_payroll"))
        person = Employee.objects.create(user=user, employee_code="MONTH_FINANCE", display_name="测试月表收件人")
        if bound:
            WeComBinding.objects.create(corp_id=self.config.corp_id, user_id="test_month_finance",
                                        member_name=person.display_name, employee=person, source="MANUAL")
        return person

    def _submit_for_notice(self):
        with patch("apps.attendance.notices.MONTH_RECIPIENT_NAME", "测试月表收件人"), \
                patch("apps.attendance.workbench_services.timezone.now", return_value=datetime(2026, 12, 1, tzinfo=BEIJING)), \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/v1/attendance/matrix/submit/",
                                        {"month": self.period.month, "remark": "测试说明"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response.json()["data"]["wecom_notified"]

    @override_settings(WECOM_NOTIFICATIONS_ENABLED=True)
    @patch("apps.attendance.workbench_services.WeComClient")
    def test_month_notice_on_sends_both_and_only_wecom_has_url(self, client):
        person = self._finance_recipient()
        self.assertEqual(self._submit_for_notice(), [person.display_name])
        row = inbox_queryset(person.pk).get()
        self.assertEqual(row.event.event_code, "ATTENDANCE_MONTH_SUBMITTED")
        self.assertEqual(row.event.rendered_title, "2026-11 考勤月表已提交")
        body = "2026-11 考勤月表已由管理员核对并提交给财务。\n请前往 ERP「行政 → 工资管理」核算该月工资。\n行政说明：测试说明"
        self.assertEqual(row.event.rendered_body, body)
        client.return_value.send_text.assert_called_once_with("test_month_finance", body + "\nhttps://example.test/payroll?month=2026-11")

    @override_settings(WECOM_NOTIFICATIONS_ENABLED=False, MODULE_ACCESS_ENABLED=True)
    @patch("apps.attendance.workbench_services.WeComClient")
    def test_month_notice_off_checks_recipient_and_current_payroll_access(self, client):
        person = self._finance_recipient()
        self.assertEqual(self._submit_for_notice(), [person.display_name])
        client.assert_not_called()
        row = inbox_queryset(person.pk).get()
        shown = recipient_payload(row, person.user)
        self.assertEqual(shown["channel_status"], {"IN_APP": {"status": "ACCEPTED", "error_code": ""}})
        self.assertEqual(shown["target"], {"target_key": "factory-payroll", "route_name": "factory-payroll",
                                          "object_id": str(self.period.pk), "params": {"month": self.period.month}})
        self.assertEqual(unread_count(person.pk), 1)
        self.assertIsNone(recipient_target(row, self.user))
        person.user.user_permissions.clear()
        hidden = recipient_payload(row, person.user)
        self.assertEqual(hidden["title"], "通知内容不可访问")
        self.assertNotIn("测试说明", hidden["body"])
        self.assertIsNone(hidden["target"])
        self.assertIsNone(recipient_target(row, person.user))
        self.assertEqual(unread_count(person.pk), 0)

    @override_settings(WECOM_NOTIFICATIONS_ENABLED=True)
    @patch("apps.attendance.workbench_services.WeComClient")
    def test_month_notice_without_binding_ignores_departed_namesake(self, client):
        person = self._finance_recipient(bound=False)
        Employee.objects.create(employee_code="MONTH_LEFT", display_name=person.display_name, status="LEFT")
        self.assertEqual(self._submit_for_notice(), [person.display_name])
        client.assert_not_called()
        self.assertEqual(unread_count(person.pk), 1)

    @override_settings(WECOM_NOTIFICATIONS_ENABLED=True)
    @patch("apps.attendance.workbench_services.WeComClient")
    def test_month_notice_same_name_does_not_choose_the_bound_employee(self, client):
        person = self._finance_recipient()
        Employee.objects.create(employee_code="MONTH_OTHER", display_name=person.display_name)
        self.assertEqual(self._submit_for_notice(), [])
        client.assert_not_called()
        self.assertFalse(NotificationEvent.objects.filter(event_code="ATTENDANCE_MONTH_SUBMITTED").exists())

    @override_settings(WECOM_NOTIFICATIONS_ENABLED=True)
    @patch("apps.attendance.workbench_services.WeComClient")
    def test_month_notice_wecom_failure_keeps_erp_recipient(self, client):
        person = self._finance_recipient()
        client.return_value.send_text.side_effect = WeComError("UPSTREAM_UNAVAILABLE", "测试发送失败")
        with self.assertLogs("apps.attendance.workbench_services", level="WARNING"):
            self.assertEqual(self._submit_for_notice(), [person.display_name])
        self.assertEqual(unread_count(person.pk), 1)

    @override_settings(WECOM_NOTIFICATIONS_ENABLED=False)
    def test_off_nightly_push_skips_before_configuration(self):
        with patch("apps.attendance.workbench_services.get_config") as config, \
                patch("apps.attendance.workbench_services.WeComClient") as client:
            result = send_nightly_attendance_push(user_ids=["test_nightly"])
        self.assertEqual(result, {"sent": 0, "skipped_reason": "企业微信通知已停用"})
        config.assert_not_called()
        client.assert_not_called()

    def test_tax_settings_validate_employee_and_global_rules_and_preserve_manual_amounts(self):
        root = "/api/v1/attendance/"
        url = root + "social-security/"
        batch = {"month": self.period.month, "pay_date": "2027-01-10"}
        WeComBinding.objects.create(
            corp_id=self.config.corp_id, user_id=self.member.user_id, member_name=self.member.name,
            employee=self.employee, source="AUTO",
        )
        EmployeePayrollProfile.objects.create(employee=self.employee, is_factory_payroll=True, base_salary=10000)
        self.assertEqual(self.client.post(root + "payroll/generate/", batch, format="json").status_code, 200)
        item = PayrollItem.objects.get(user_id=self.member.user_id)
        settings = {"employee_id": str(self.employee.pk), "income_tax_enabled": False}
        self.assertEqual(self.client.put(url, {"employee_tax_settings": [settings]}, format="json").status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.income_tax_amount, 0)
        self.assertEqual(item.net_salary, item.gross_salary)
        settings.update(income_tax_enabled=True, special_additional_deduction=1200)
        scheme = {"enabled": True, "monthly_threshold": 6000}
        payload = {"tax_scheme": scheme, "employee_tax_settings": [settings]}
        self.assertEqual(self.client.put(url, payload, format="json").status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.special_additional_deduction, 1200)
        self.assertEqual(item.attendance_deduction_detail["tax_detail"]["cum_standard_deduction"], 6000)
        self.assertEqual(item.income_tax_amount, (item.gross_salary - 7200) * Decimal("0.03"))
        self.assertGreater(item.income_tax_amount, 0)
        reader = self._employee_client("attendance.view_payroll", attendance=False)
        self.assertEqual(reader.put(url, payload, format="json").status_code, 403)
        self.assertEqual(self.client.put(url, {"tax_scheme": {**scheme, "monthly_threshold": -1}},
                                          format="json").status_code, 400)
        self.assertEqual(self.client.put(url, {"employee_tax_settings": [{**settings, "income_tax_enabled": "??"}]},
                                          format="json").status_code, 400)
        response = self.client.get(url).data["data"]
        self.assertEqual(response["tax_scheme"], scheme)
        self.assertEqual(len(response["tax_brackets"]), 7)
        self.assertEqual(self.client.put(root + f"payroll/items/{item.pk}/", {"income_tax_amount": 58},
                                         format="json").status_code, 200)
        self.assertEqual(self.client.put(url, {"tax_scheme": {**scheme, "enabled": False}},
                                         format="json").status_code, 200)
        item.refresh_from_db()
        self.assertTrue(item.manual_income_tax)
        self.assertEqual(item.income_tax_amount, 58)

    def test_fixed_wecom_group_schedule_falls_back_and_respects_erp_override(self):
        record = self.run.records.get(kind="daily")
        record.payload["group_name"] = "固定班"
        record.save(update_fields=["payload"])
        AttendanceWorkbenchConfig.objects.update_or_create(
            corp_id=self.config.corp_id, defaults={"cached_wecom_rules": [
                {"groupid": 1, "groupname": "固定班", "grouptype": 1, "checkindate": [
                    {"workdays": [1, 2, 3, 4, 5], "checkintime": [{"work_sec": 28800, "off_work_sec": 61200}]}
                ]},
            ]},
        )
        row = build_matrix("2026-11")["employees"][0]
        self.assertEqual(row["schedule_rule_name"], "固定班")
        self.assertIn("2026-11-07", row["rest_dates"])
        self.assertNotIn("2026-11-02", row["rest_dates"])
        AttendanceRuleSchedule.objects.create(
            corp_id=self.config.corp_id, month=date(2026, 11, 1), name="生产排班", departments=["生产部"],
            days=[{"date": "2026-11-02", "kind": "REST"}, {"date": "2026-11-07", "kind": "WORK"}],
        )
        row = build_matrix("2026-11")["employees"][0]
        self.assertEqual(row["schedule_rule_name"], "生产排班")
        self.assertNotIn("2026-11-07", row["rest_dates"])

    def test_department_falls_back_to_binding_snapshot_only_without_attendance_department(self):
        binding = WeComBinding.objects.create(
            corp_id=self.config.corp_id,
            user_id=self.member.user_id,
            member_name=self.member.name,
            employee=self.employee,
            source="AUTO",
            department_snapshot=[{"id": 2, "name": "采购部"}, {"id": 3, "name": None}, {"id": 4, "name": "仓库"}],
        )
        self.assertEqual(build_matrix("2026-11")["employees"][0]["department_name"], "生产部")
        for record in self.run.records.all():
            record.payload.pop("department_name")
            record.save(update_fields=["payload"])

        matrix = build_matrix("2026-11", department="仓库")
        self.assertCountEqual(matrix["departments"], ["采购部", "仓库"])
        self.assertEqual(matrix["employees"][0]["department_name"], "采购部；仓库")
        binding.department_snapshot = {"names": ["旧部门"]}
        binding.save(update_fields=["department_snapshot"])
        self.assertEqual(build_matrix("2026-11", department="旧部门")["employees"], [])
        all_employees = build_matrix("2026-11", department="旧部门", factory_only=False)
        self.assertEqual(all_employees["employees"][0]["department_name"], "旧部门")

    @patch("apps.attendance.workbench_selectors.timezone.now", return_value=datetime(2026, 12, 1, tzinfo=BEIJING))
    def test_remark_keeps_automatic_attendance_until_missing_punch_is_filled(self, _now):
        AttendanceRecord.objects.create(
            run=self.run, kind="raw", step_index=2, row_index=0, user_id=self.member.user_id,
            date=date(2026, 11, 3),
            payload={"checkin_time": datetime(2026, 11, 3, 8, 3, tzinfo=BEIJING).isoformat(),
                     "checkin_type": "上班打卡", "exceptions": ["迟到"]},
        )
        for day, payload in (
            (3, {"exceptions": [{"type": 1, "count": 1}, {"type": 3, "count": 1}]}),
            (4, {"sp_items": [{"type": 1, "name": "事假", "count": 1, "duration": 14400}]}),
            (5, {"exceptions": [{"type": 4, "count": 1}]}),
        ):
            AttendanceRecord.objects.create(
                run=self.run, kind="daily", step_index=3, row_index=day, user_id=self.member.user_id,
                date=date(2026, 11, day), payload=payload,
            )

        original = build_matrix("2026-11")["employees"][0]
        for day in (3, 4, 5, 6):
            AttendanceDayOverride.objects.create(
                corp_id=self.config.corp_id, user_id=self.member.user_id, work_date=date(2026, 11, day),
                punch_in="08:03" if day == 3 else "", remark="待核对",
            )
        noted = build_matrix("2026-11")["employees"][0]
        cells = noted["cells"]
        self.assertTrue(cells["2026-11-03"]["in_warn"])
        self.assertTrue(cells["2026-11-03"]["missing_punch"])
        self.assertEqual(cells["2026-11-04"]["leave_kind"], "HALF")
        self.assertTrue(cells["2026-11-05"]["absent_flag"])
        self.assertTrue(cells["2026-11-06"]["is_empty"])
        self.assertEqual(cells["2026-11-06"]["override"]["remark"], "待核对")
        for key in ("attendance_days", "abnormal_days", "missing_count", "salary"):
            self.assertEqual(noted[key], original[key])

        correction = AttendanceDayOverride.objects.get(user_id=self.member.user_id, work_date=date(2026, 11, 3))
        correction.punch_out = "17:30"
        correction.save(update_fields=["punch_out"])
        corrected = build_matrix("2026-11")["employees"][0]
        self.assertFalse(corrected["cells"]["2026-11-03"]["missing_punch"])
        self.assertTrue(corrected["cells"]["2026-11-03"]["in_warn"])
        self.assertEqual(corrected["cells"]["2026-11-03"]["out_time"], "17:30")
        self.assertEqual(corrected["salary"]["deduct_days"], original["salary"]["deduct_days"] - 0.5)

    def test_approved_leave_and_trip_hide_only_unconfirmed_missing_punches(self):
        daily = AttendanceRecord.objects.get(run=self.run, kind="daily")
        punch_in, punch_out = AttendanceRecord.objects.filter(run=self.run, kind="raw").order_by("row_index")
        day = daily.date.isoformat()

        def read_day(kind, name, exceptions=()):
            daily.payload["sp_items"] = [{"type": kind, "name": name, "count": 1, "duration": 14400}]
            daily.payload["exceptions"] = [{"type": t, "count": 1} for t in exceptions]
            daily.save(update_fields=["payload"])
            return build_matrix(self.period.month)["employees"][0]["cells"][day]

        punch_out.payload["exceptions"] = ["未打卡"]
        punch_out.save(update_fields=["payload"])
        for kind, name in [(1, "事假"), (3, "出差")]:
            with self.subTest(name=name):
                cell = read_day(kind, name)
                self.assertEqual((cell["label"], cell["in_time"], cell["out_time"]), (name, "08:01", ""))
                self.assertFalse(cell["out_warn"] or cell["is_abnormal"])
                self.assertEqual(cell["raw_punches"][1]["exceptions"], ["未打卡"])
                genuine = read_day(kind, name, [3])
                self.assertEqual(genuine["out_time"], "缺卡")
                self.assertTrue(genuine["out_warn"] and genuine["is_abnormal"])
                self.assertTrue(read_day(kind, name, [1])["in_warn"])
                self.assertTrue(read_day(kind, name, [2])["out_warn"])

        punch_in.payload["exceptions"] = ["未打卡"]
        punch_in.save(update_fields=["payload"])
        daily.payload.update(checkin_count=0, regular_work_sec=0)
        for kind, name in [(1, "病假"), (3, "外出")]:
            cell = read_day(kind, name)
            self.assertEqual((cell["in_time"], cell["out_time"]), ("", ""))
            self.assertFalse(cell["in_warn"] or cell["out_warn"] or cell["is_abnormal"])
            self.assertEqual(len(cell["raw_punches"]), 2)
        trip = build_matrix(self.period.month)["employees"][0]
        self.assertEqual((trip["attendance_days"], trip["total_hours"]), (1, 0))
        AttendanceDayOverride.objects.create(
            corp_id=self.config.corp_id, user_id=self.member.user_id, work_date=daily.date, punch_in="09:15",
        )
        self.assertEqual(read_day(3, "外出")["in_time"], "09:15")

    def _employee_client(self, *permissions, attendance=True):
        code = "WB_" + uuid.uuid4().hex[:10].upper()
        user = get_user_model().objects.create_user(code.lower())
        employee = Employee.objects.create(user=user, employee_code=code, display_name="考勤员")
        group = Group.objects.create(name=code)
        role = RoleProfile.objects.create(auth_group=group, role_code=code, display_name=code)
        if attendance:
            permissions = ("attendance.view_attendance", *permissions)
        for key in permissions:
            app, codename = key.split(".")
            permission = Permission.objects.get(content_type__app_label=app, codename=codename)
            RoleActionGrant.objects.create(role=role, permission=permission, scope="MODULE")
            group.permissions.add(permission)
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def _export_rows(self, client, **params):
        response = client.get("/api/v1/attendance/matrix/export/", {"month": self.period.month, **params})
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        self.assertGreater(len(response.content), 1000)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            return list(workbook.active.values)
        finally:
            workbook.close()

    def test_matrix_and_excel_place_piece_workers_last_even_after_workshop_filter(self):
        department = OrganizationUnit.objects.create(
            unit_code="DEPT_PRODUCTION", unit_name="生产部", parent=OrganizationUnit.objects.get(unit_code="HAIQU"),
        )
        for number, pay_type, workshop in [
            ("01", "PIECE", "金工车间"), ("02", "HOURLY", "装配车间"), ("03", "HOURLY", "金工车间"),
            ("04", "PIECE", "金工车间"), ("05", "HOURLY", "金工车间"),
        ]:
            uid = self.member.user_id if number == "01" else f"sort{number}"
            name = f"员工{number}"
            if number != "01":
                person = AttendancePerson.objects.create(corp_id=self.config.corp_id, user_id=uid)
                AttendanceMember.objects.create(run=self.run, person=person, user_id=uid, name=name)
            employee = Employee.objects.create(
                employee_code=f"WB_SORT_{number}", display_name=name, workshop=Workshop.objects.get(name=workshop),
            )
            EmployeeOrganizationAssignment.objects.create(
                employee=employee, organization_unit=department, effective_from=timezone.now(),
            )
            WeComBinding.objects.create(
                corp_id=self.config.corp_id, user_id=uid, member_name=name, employee=employee, source="AUTO",
                department_snapshot=[{"id": 5, "name": "生产部"}],
            )
            EmployeePayrollProfile.objects.create(employee=employee, is_factory_payroll=True, pay_type=pay_type)

        for directory, expected in [
            ("all", ["员工03", "员工05", "员工02", "员工01", "员工04"]),
            ("workshop:金工车间", ["员工03", "员工05", "员工01", "员工04"]),
        ]:
            with self.subTest(directory=directory):
                params = {"directory": directory, "factory_only": False, "include_empty": True}
                response = self.client.get("/api/v1/attendance/matrix/", {"month": self.period.month, **params})
                self.assertEqual(response.status_code, 200)
                self.assertEqual([r["name"] for r in response.json()["data"]["employees"]], expected)
                rows = self._export_rows(self.client, **params)
                self.assertEqual([r[1] for r in rows[3:] if r[1]], expected)

    def test_matrix_directory_groups_by_current_erp_assignment_and_exports_one_workshop(self):
        company = OrganizationUnit.objects.get(unit_code="HAIQU")
        production = OrganizationUnit.objects.create(unit_code="DEPT_PRODUCTION", unit_name="生产部", parent=company)
        group = OrganizationUnit.objects.create(unit_code="WB_GROUP", unit_name="金工组", parent=production)
        employee = Employee.objects.create(
            employee_code="WB_METAL", display_name="金工员工", workshop=Workshop.objects.get(name="金工车间"),
            workshop_position="金工",
        )
        WeComBinding.objects.create(
            corp_id=self.config.corp_id, user_id=self.member.user_id, member_name=self.member.name,
            employee=employee, source="AUTO", department_snapshot=[{"id": 5, "name": "装配车间"}],
        )
        for department in (production, group):
            EmployeeOrganizationAssignment.objects.create(
                employee=employee, organization_unit=department, effective_from=timezone.now(),
            )
        unbound = AttendancePerson.objects.create(corp_id=self.config.corp_id, user_id="unbound")
        AttendanceMember.objects.create(run=self.run, person=unbound, user_id=unbound.user_id, name="未绑定员工")
        # 挂在生产部下面的部门：算生产部的人，不算“未分配车间”
        clerk = {"department_ids": [str(group.pk)], "workshop_name": ""}
        units = {str(unit.pk): {"id": str(unit.pk), "unit_code": unit.unit_code, "parent_id": str(unit.parent_id)} for unit in (production, group)}
        self.assertEqual(directory_nodes(clerk, units), {str(group.pk), str(production.pk)})
        self.assertIn("workshop:", directory_nodes({**clerk, "department_ids": [str(production.pk)]}, units))

        params = {"factory_only": False, "include_empty": True}
        path = "/api/v1/attendance/matrix/"
        query = {"month": self.period.month, **params}
        data = self.client.get(path, query).json()["data"]
        self.assertEqual(data["summary"]["employee_count"], 2)
        summaries = data["directory_summaries"]
        self.assertEqual(summaries["none"]["employee_count"], 1)
        self.assertEqual(summaries[str(production.pk)]["employee_count"], 1)
        self.assertNotIn(str(company.pk), summaries)
        self.assertNotIn("workshop:装配车间", summaries)
        node = "workshop:金工车间"
        self.assertEqual(summaries[node], summaries[str(group.pk)])
        selected = self.client.get(path, {**query, "directory": node}).json()["data"]
        self.assertEqual(selected["summary"], summaries[node])
        row, = selected["employees"]
        self.assertEqual(row["department_name"], "生产部")
        self.assertCountEqual(row["department_ids"], [str(production.pk), str(group.pk)])
        self.assertEqual(row["workshop_name"], "金工车间")
        self.assertEqual(self.client.get(path, {**query, "search": "金工车间"}).json()["data"]["employees"], [row])
        self.assertEqual(self.client.get(path, {**query, "search": "金工组"}).json()["data"]["employees"], [row])
        rows = self._export_rows(self.client, **params, directory=node)
        self.assertEqual([r[1] for r in rows[3:] if r[1]], [employee.display_name])
        self.assertEqual(self.client.get(path, {**query, "directory": "workshop:未知"}).status_code, 400)

    @override_settings(MODULE_ACCESS_ENABLED=True)
    def test_attendance_operator_can_read_and_export_attendance_but_not_payroll_or_config(self):
        client = self._employee_client("attendance.sync_attendance")
        response = client.get("/api/v1/attendance/matrix/", {"month": self.period.month})
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertIs(data["can_sync_employees"], False)
        self.assertNotIn("config", data)
        self.assertNotIn("deduction_rule", data)
        self.assertNotIn("social_security_personal", data["employees"][0])
        self.assertNotIn("total_salary", data["summary"])
        self.assertNotIn("total_salary", data["directory_summaries"]["none"])
        self.assertNotIn("salary", data["employees"][0])
        self.assertEqual(data["employees"][0]["total_hours"], 8.5)
        rows = self._export_rows(client)
        headers, employee = rows[2:4]
        self.assertEqual(headers[32:], ("总出勤(天)", "应出勤(天)", "总工时(h)", "加班(h)", "日扣款(元)", "备注 / 扣款事由"))
        self.assertEqual(employee[32:], (1, 25, 8.5, 0, 0, None))

        salary = {"month": self.period.month, "user_id": self.member.user_id, "base_salary": "4600.00"}
        self.assertEqual(client.put("/api/v1/attendance/matrix/salary/", salary, format="json").status_code, 403)
        config = {"default_base_salary": "4600.00", "nightly_push_enabled": False}
        self.assertEqual(client.put("/api/v1/attendance/workbench-config/", config, format="json").status_code, 403)
        self.assertFalse(AttendanceSalaryAdjustment.objects.exists())
        self.assertFalse(AttendanceWorkbenchConfig.objects.exists())

    @override_settings(MODULE_ACCESS_ENABLED=True)
    @patch("apps.attendance.workbench_services.WeComDirectoryClient")
    @patch("apps.attendance.services.AttendanceClient")
    def test_employee_sync_requires_all_three_grants_and_enabled_config(self, attendance, directory):
        url = "/api/v1/attendance/quick-sync/"
        query = {"month": self.period.month}
        with_employees = {**query, "sync_employees": True}
        operator = self._employee_client("attendance.sync_attendance")
        self.assertEqual(operator.post(url, with_employees, format="json").status_code, 403)
        grants = ("attendance.sync_attendance", "access_control.manage_accounts", "organizations.manage_organization")
        for missing in grants:
            with self.subTest(missing=missing):
                client = self._employee_client(*(key for key in grants if key != missing))
                self.assertIs(client.get("/api/v1/attendance/matrix/", query).json()["data"]["can_sync_employees"], False)
                self.assertEqual(client.post(url, with_employees, format="json").status_code, 403)
                if missing == "attendance.sync_attendance":
                    self.assertEqual(client.post(url, query, format="json").status_code, 403)

        manager = self._employee_client(*grants)
        config_url = "/api/v1/attendance/workbench-config/"
        disabled = self.client.put(config_url, {"auto_sync_employees": False}, format="json")
        self.assertEqual(disabled.status_code, 200)
        self.assertIs(manager.get("/api/v1/attendance/matrix/", query).json()["data"]["can_sync_employees"], False)
        self.assertEqual(manager.post(url, with_employees, format="json").status_code, 403)
        self.assertEqual(self.client.post(url, with_employees, format="json").status_code, 403)
        attendance.assert_not_called()
        directory.assert_not_called()

        source = attendance.return_value
        source.get_scope.return_value = {"allow_partys": {"partyid": [1]}}
        source.get_departments.return_value = [{"id": 1, "parentid": 0}]
        source.get_department_members.return_value = [{"userid": self.member.user_id, "name": self.member.name}]
        source.get_records.return_value = []
        synced = operator.post(url, {**query, "sync_employees": False}, format="json")
        self.assertEqual(synced.status_code, 200, synced.json())
        self.assertEqual(synced.json()["data"]["status"], "SUCCESS")
        self.assertIsNone(synced.json()["data"]["employee_sync"])
        directory.assert_not_called()

        enabled = self.client.put(config_url, {"auto_sync_employees": True}, format="json")
        self.assertEqual(enabled.status_code, 200)
        self.assertIs(manager.get("/api/v1/attendance/matrix/", query).json()["data"]["can_sync_employees"], True)
        directory.return_value.read_directory.return_value = {"corp_id": self.config.corp_id, "departments": [], "members": []}
        self.assertEqual(manager.post(url, with_employees, format="json").status_code, 200)
        directory.return_value.read_directory.assert_called_once()

    @override_settings(MODULE_ACCESS_ENABLED=True)
    def test_department_schedule_saves_calendar_and_audit_actor(self):
        client = self._employee_client("attendance.manage_schedule")
        url = "/api/v1/attendance/rule-schedules/"
        days = [{"date": f"2026-11-{d:02}", "kind": "REST", "periods": []} for d in range(1, 31)]
        data = {"month": self.period.month, "name": "生产排班", "departments": ["生产部"], "days": days}
        invalid = {**data, "days": [days[1], *days[1:]]}
        self.assertEqual(client.post(url, invalid, format="json").status_code, 400)
        response = client.post(url, data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        rule = AttendanceRuleSchedule.objects.get(pk=response.data["data"]["id"])
        self.assertEqual(rule.days, days)
        actor = Employee.objects.get(display_name="考勤员")
        self.assertEqual(rule.updated_by_employee_id, actor.pk)
        detail = f"{url}{rule.pk}/"
        update = client.put(detail, {**data, "name": "生产排班调整"}, format="json")
        self.assertEqual(update.status_code, 200, update.data)
        self.assertEqual(client.delete(detail).status_code, 200)
        logs = AuditLog.objects.filter(object_type="ATTENDANCE_RULE_SCHEDULE", object_id=rule.pk)
        self.assertCountEqual(logs.values_list("action", flat=True), ["CREATE", "UPDATE", "DELETE"])
        self.assertFalse(logs.exclude(actor_employee=actor).exists())

    @override_settings(MODULE_ACCESS_ENABLED=True)
    def test_payroll_role_preserves_untouched_custom_social_security(self):
        payroll = self._employee_client("attendance.view_payroll", "attendance.manage_payroll", attendance=False)
        viewer = self._employee_client("attendance.view_payroll", attendance=False)
        operator = self._employee_client("attendance.sync_attendance", "attendance.manage_schedule")
        profile = EmployeePayrollProfile.objects.create(employee=self.employee, social_security_personal=Decimal("267.89"))
        target = Employee.objects.create(employee_code="WB_JOIN", display_name="新参保员工")
        url = "/api/v1/attendance/social-security/"
        data = {"employee_tiers": [{"employee_id": str(target.pk), "tier": "FULL"}]}
        self.assertEqual(operator.get(url).status_code, 403)
        self.assertEqual(viewer.put(url, data, format="json").status_code, 403)
        self.assertEqual(payroll.get("/api/v1/attendance/matrix/", {"month": self.period.month}).status_code, 403)
        self.assertEqual(payroll.get("/api/v1/attendance/payroll-profiles/").status_code, 200)
        response = payroll.put(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["updated"], 1)
        profile.refresh_from_db()
        self.assertEqual(profile.social_security_personal, Decimal("267.89"))
        enrolled = EmployeePayrollProfile.objects.get(employee=target)
        self.assertEqual(enrolled.social_security_personal, Decimal("537.81"))
        tiers = {row["employee_id"]: row["tier"] for row in viewer.get(url).json()["data"]["employees"]}
        self.assertEqual(tiers[str(target.pk)], "FULL")
        self.assertEqual(tiers[str(self.employee.pk)], "CUSTOM")

    @override_settings(MODULE_ACCESS_ENABLED=True)
    def test_bulk_payroll_update_audits_real_profiles_without_disclosing_amounts(self):
        payroll = self._employee_client("attendance.view_payroll", "attendance.manage_payroll", attendance=False)
        second = Employee.objects.create(employee_code="WB_SECOND", display_name="第二位员工")
        profile = EmployeePayrollProfile.objects.create(employee=self.employee, social_security_personal=Decimal("123.45"))
        items = [
            {"employee_id": str(self.employee.pk), "base_salary": "4500.00"},
            {"employee_id": str(second.pk), "base_salary": "3900.00"},
        ]
        result = payroll.put("/api/v1/attendance/payroll-profiles/bulk/", {"items": items}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["data"]["saved"], 2)
        profile.refresh_from_db()
        self.assertEqual(profile.base_salary, Decimal("4500.00"))
        self.assertEqual(profile.social_security_personal, Decimal("123.45"))
        created = EmployeePayrollProfile.objects.get(employee=second)
        self.assertEqual(created.base_salary, Decimal("3900.00"))
        logs = AuditLog.objects.filter(object_type="EMPLOYEE_PAYROLL_PROFILE", action="BULK_UPSERT")
        self.assertCountEqual(logs.values_list("object_id", flat=True), [profile.pk, created.pk])
        for log in logs:
            self.assertEqual(log.after_data, {"fields": ["base_salary"]})

    @override_settings(MODULE_ACCESS_ENABLED=True)
    def test_employment_status_for_employee_without_login_does_not_require_wecom(self):
        operator = self._employee_client("attendance.sync_attendance")
        target = Employee.objects.create(employee_code="WB_NO_LOGIN", display_name="无登录员工")
        url = f"/api/v1/attendance/payroll-profiles/{target.pk}/employment-status/"
        for action, expected in (("LEAVE", "LEFT"), ("REINSTATE", "ACTIVE")):
            response = operator.post(url, {"action": action, "sync_to_wecom": False}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            target.refresh_from_db()
            self.assertEqual((target.status, target.workshop_status), (expected, expected))
            self.assertIsNone(target.user_id)
            self.assertTrue(response.data["data"]["wecom_sync"]["skipped"])

    def test_matrix_api_and_override_and_salary(self):
        resp = self.client.get("/api/v1/attendance/matrix/", {"month": "2026-11"})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()["data"]
        self.assertEqual(data["month"], "2026-11")
        self.assertIs(data["can_sync_employees"], True)
        self.assertIn("default_base_salary", data["config"])
        self.assertIn("total_salary", data["summary"])
        self.assertEqual(len(data["employees"]), 1)
        emp = data["employees"][0]
        self.assertEqual(emp["salary"]["final_salary"], data["summary"]["total_salary"])
        self.assertEqual(emp["name"], "张三")
        self.assertEqual(emp["cells"]["2026-11-02"]["in_time"], "08:01")
        self.assertEqual(emp["cells"]["2026-11-02"]["out_time"], "17:35")
        self.assertEqual(emp["cells"]["2026-11-02"]["hours"], 8.5)

        # 保存人工修正（2026-11-03 外勤免扣）
        ov_resp = self.client.put(
            "/api/v1/attendance/matrix/override/",
            {
                "user_id": "zhangsan",
                "work_date": "2026-11-03",
                "punch_in": "08:00",
                "punch_out": "17:30",
                "status_override": "OUTSIDE",
                "remark": "去供应商验货",
            },
            format="json",
        )
        self.assertEqual(ov_resp.status_code, 200)
        override = AttendanceDayOverride.objects.get(user_id="zhangsan", work_date=date(2026, 11, 3))
        clear = self.client.put(
            "/api/v1/attendance/matrix/override/",
            {"user_id": "zhangsan", "work_date": "2026-11-03", "clear": True},
            format="json",
        )
        self.assertEqual(clear.status_code, 200)
        self.assertFalse(AttendanceDayOverride.objects.filter(pk=override.pk).exists())
        audit = AuditLog.objects.get(object_type="ATTENDANCE_DAY_OVERRIDE", action="CLEAR")
        self.assertEqual(audit.object_id, override.pk)
        self.assertEqual(audit.actor_employee_id, self.employee.pk)

        # 保存月度奖金与基础工资
        sal_resp = self.client.put(
            "/api/v1/attendance/matrix/salary/",
            {"month": "2026-11", "user_id": "zhangsan", "base_salary": "4500.00", "bonus": "200.00"},
            format="json",
        )
        self.assertEqual(sal_resp.status_code, 200)
        adj = AttendanceSalaryAdjustment.objects.get(month="2026-11", user_id="zhangsan")
        self.assertEqual(adj.base_salary, Decimal("4500.00"))
        self.assertEqual(adj.bonus, Decimal("200.00"))
        salary_log = AuditLog.objects.get(object_type="ATTENDANCE_SALARY_ADJUSTMENT")
        self.assertEqual(set(salary_log.after_data), {"month", "user_id", "fields"})
        self.assertIn("base_salary", salary_log.after_data["fields"])
        config = {"default_base_salary": "3700.00", "nightly_push_user_ids": ["test-recipient"]}
        self.assertEqual(self.client.put("/api/v1/attendance/workbench-config/", config, format="json").status_code, 200)
        config_log = AuditLog.objects.get(object_type="ATTENDANCE_WORKBENCH_CONFIG")
        self.assertEqual(config_log.after_data, {"fields": sorted(config)})

        # 导出 Excel
        rows = self._export_rows(self.client)
        headers, employee = rows[2:4]
        self.assertEqual(headers[32:], (
            "总出勤(天)", "应出勤(天)", "总工时(h)", "加班(h)", "日扣款(元)", "考勤扣款(天)", "估算工资(元)", "备注 / 扣款事由",
        ))
        salary = build_matrix(self.period.month)["employees"][0]["salary"]
        self.assertEqual(employee[32:], (1, 25, 8.5, 0, 0, salary["deduct_days"], salary["final_salary"], None))

    def test_overtime_comes_from_wecom_record_not_from_hours_over_eight(self):
        daily = AttendanceRecord.objects.get(run=self.run, kind="daily", user_id="zhangsan")
        employee = build_matrix(self.period.month)["employees"][0]
        self.assertEqual((employee["total_hours"], employee["overtime_hours"]), (8.5, 0))
        daily.payload["ot_info"] = {"ot_status": 1, "ot_duration": 5400}
        daily.save(update_fields=["payload"])
        employee = build_matrix(self.period.month)["employees"][0]
        self.assertEqual(employee["overtime_hours"], 1.5)
        self.assertEqual(employee["cells"]["2026-11-02"]["overtime_hours"], 1.5)
        self.assertEqual(self._export_rows(self.client)[3][35], 1.5)

    @patch("apps.attendance.workbench_services.WeComDirectoryClient")
    def test_auto_employee_sync_creates_employee_without_account(self, mock_dir_cls):
        mock_dir_cls.return_value.read_directory.return_value = {
            "corp_id": "ww-test-corp",
            "departments": [{"id": 1, "parentid": 0, "name": "海趣"}, {"id": 2, "parentid": 1, "name": "生产部"}],
            "members": [
                {"userid": "lisi", "name": "李四", "department": [2], "main_department": 2, "status": 1, "status_label": "已激活"},
            ],
        }
        res = sync_wecom_employees_auto(self.config, actor_employee=self.employee)
        self.assertEqual(res["created_employees"], 1)
        binding = WeComBinding.objects.get(corp_id="ww-test-corp", user_id="lisi")
        self.assertEqual(binding.source, "AUTO")
        self.assertFalse(binding.created_account)
        self.assertIsNone(binding.employee.user)
        self.assertEqual(binding.employee.display_name, "李四")

    @patch("apps.attendance.workbench_services.WeComDirectoryClient")
    def test_auto_sync_assigns_assembly_workshop_and_preserves_manual_changes(self, mock_dir_cls):
        production = OrganizationUnit.objects.create(
            unit_code="DEPT_PRODUCTION", unit_name="生产部", parent=OrganizationUnit.objects.get(unit_code="HAIQU"),
        )
        assembly = Workshop.objects.get(name="装配车间", status="ACTIVE")
        WeComDepartmentMapping.objects.create(
            corp_id=self.config.corp_id, wecom_department_id=2,
            wecom_department_name="装配车间", organization_unit=production,
        )
        mock_dir_cls.return_value.read_directory.return_value = {
            "corp_id": self.config.corp_id,
            "departments": [{"id": 1, "parentid": 0, "name": "嗨趣"}, {"id": 2, "parentid": 1, "name": "装配车间"}],
            "members": [{
                "userid": "assembly.worker", "name": "装配新员工", "department": [2],
                "main_department": 2, "status": 1, "status_label": "已激活",
            }],
        }
        first = sync_wecom_employees_auto(self.config, actor_employee=self.employee)
        self.assertEqual(first["created_employees"], 1)
        employee = WeComBinding.objects.get(corp_id=self.config.corp_id, user_id="assembly.worker").employee
        assignment = employee.organization_assignments.get()
        self.assertEqual(assignment.organization_unit_id, production.pk)
        self.assertTrue(assignment.is_primary)
        self.assertEqual((employee.workshop_id, employee.workshop_position), (assembly.pk, "装配"))
        self.assertIsNone(employee.user_id)
        self.assertFalse(employee.role_assignments.exists())

        metal = Workshop.objects.get(name="金工车间", status="ACTIVE")
        employee.workshop = metal
        employee.workshop_position = "折弯"
        employee.save(update_fields=["workshop", "workshop_position", "updated_at"])
        second = sync_wecom_employees_auto(self.config, actor_employee=self.employee)
        self.assertEqual(second["created_employees"], 0)
        employee.refresh_from_db()
        self.assertEqual((employee.workshop_id, employee.workshop_position), (metal.pk, "折弯"))
        self.assertEqual(employee.organization_assignments.get().pk, assignment.pk)
        self.assertIsNone(employee.user_id)
        self.assertFalse(employee.role_assignments.exists())

    def test_nightly_report_and_xlsx_helper(self):
        matrix = build_matrix("2026-11")
        xlsx_bytes = export_matrix_xlsx(matrix)
        self.assertTrue(xlsx_bytes.startswith(b"PK"))
        text = build_nightly_report_text(month="2026-11", target_date=date(2026, 11, 2))
        self.assertIn("11月2日", text)
        self.assertIn("今日出勤：1/1 人", text)
        self.assertNotIn("工资", text)
        self.assertNotIn("¥", text)
