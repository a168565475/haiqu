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
    AttendanceSalaryAdjustment,
    AttendanceSyncRun,
    AttendanceWorkbenchConfig,
)
from apps.attendance.source import BEIJING
from apps.attendance.workbench_selectors import build_matrix
from apps.attendance.workbench_services import (
    build_nightly_report_text,
    export_matrix_xlsx,
    sync_wecom_employees_auto,
)
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import WeComBinding, WeComConfig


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
        self.assertEqual(matrix["employees"][0]["department_name"], "采购部;仓库")
        binding.department_snapshot = {"names": ["旧部门"]}
        binding.save(update_fields=["department_snapshot"])
        self.assertEqual(build_matrix("2026-11", department="旧部门")["employees"][0]["department_name"], "旧部门")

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

    def _employee_client(self, *permissions):
        code = "WB_" + uuid.uuid4().hex[:10].upper()
        user = get_user_model().objects.create_user(code.lower())
        employee = Employee.objects.create(user=user, employee_code=code, display_name="考勤员")
        group = Group.objects.create(name=code)
        role = RoleProfile.objects.create(auth_group=group, role_code=code, display_name=code)
        for key in ("attendance.view_attendance", *permissions):
            app, codename = key.split(".")
            permission = Permission.objects.get(content_type__app_label=app, codename=codename)
            RoleActionGrant.objects.create(role=role, permission=permission, scope="MODULE")
            group.permissions.add(permission)
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def _export_rows(self, client):
        response = client.get("/api/v1/attendance/matrix/export/", {"month": self.period.month})
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        self.assertGreater(len(response.content), 1000)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            return list(workbook.active.values)
        finally:
            workbook.close()

    @override_settings(MODULE_ACCESS_ENABLED=True)
    def test_attendance_operator_can_read_and_export_attendance_but_not_payroll_or_config(self):
        client = self._employee_client("attendance.sync_attendance")
        response = client.get("/api/v1/attendance/matrix/", {"month": self.period.month})
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertIs(data["can_sync_employees"], False)
        self.assertNotIn("config", data)
        self.assertNotIn("total_salary", data["summary"])
        self.assertNotIn("salary", data["employees"][0])
        self.assertEqual(data["employees"][0]["total_hours"], 8.5)
        headers, employee = self._export_rows(client)
        self.assertEqual(headers[32:], ("出勤天数", "总工时(h)"))
        self.assertEqual(employee[32:], (1, 8.5))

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
        headers, employee = self._export_rows(self.client)
        self.assertEqual(headers[32:], ("出勤天数", "总工时(h)", "扣款天数", "估算工资(元)"))
        salary = build_matrix(self.period.month)["employees"][0]["salary"]
        self.assertEqual(employee[34:], (salary["deduct_days"], salary["final_salary"]))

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

    def test_nightly_report_and_xlsx_helper(self):
        matrix = build_matrix("2026-11")
        xlsx_bytes = export_matrix_xlsx(matrix)
        self.assertTrue(xlsx_bytes.startswith(b"PK"))
        text = build_nightly_report_text(month="2026-11", target_date=date(2026, 11, 2))
        self.assertIn("11月2日", text)
        self.assertIn("今日出勤：1/1 人", text)
        self.assertNotIn("工资", text)
        self.assertNotIn("¥", text)
