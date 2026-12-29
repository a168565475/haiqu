from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.models import RoleActionGrant
from apps.audit.models import AuditLog
from apps.core.api.concurrency import etag_for_instance
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.models import WeComBinding
from apps.wecom.services import _existing_binding


PASSWORD = "IsolatedAccessTest974!"


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, DEV_AUTO_LOGIN_ENABLED=False)
class AccountUsernameTests(APITestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("admin", password=PASSWORD)
        self.admin_employee = Employee.objects.create(user=self.admin, employee_code="LOGIN_ADMIN", display_name="管理员")
        self.user = get_user_model().objects.create_user("wecom_0a1b2c3d4e5f")
        self.employee = Employee.objects.create(user=self.user, employee_code="LOGIN_WORKER", display_name="测试员工")
        self.client.force_login(self.admin)

    def rename(self, username="13800138000", employee=None, **headers):
        employee = employee or self.employee
        employee.refresh_from_db()
        return self.client.post(f"/api/v1/access/employees/{employee.pk}/set-username/", {"username": username},
                                format="json", **({"HTTP_IF_MATCH": etag_for_instance(employee)} | headers))

    def logs(self):
        return AuditLog.objects.filter(object_id=self.employee.pk, action="ACCOUNT_USERNAME")

    def test_rename_and_audit(self):
        before = etag_for_instance(self.employee)
        response = self.rename("  13800138000  ")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["username"], "13800138000")
        self.assertNotEqual(response["ETag"], before)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "13800138000")
        log = self.logs().get()
        self.assertEqual(log.before_data["username"], "wecom_0a1b2c3d4e5f")
        self.assertEqual(log.after_data["username"], "13800138000")

    def test_same_username_changes_nothing(self):
        self.assertEqual(self.rename().status_code, 200)
        etag = self.rename()["ETag"]
        self.assertEqual(self.rename()["ETag"], etag)
        self.assertEqual(self.logs().count(), 1)

    def test_full_width_digits_are_stored_as_plain_digits(self):
        # 中文输入法容易打出全角数字，存进去以后人就登不上了
        self.assertEqual(self.rename("１３８００１３８０００").data["username"], "13800138000")

    def test_invalid_username_is_400(self):
        for username in ("", "   ", "138 0013", "138#", "1" * 151):
            with self.subTest(username=username):
                response = self.rename(username)
                self.assertEqual(response.status_code, 400)
                self.assertIn("username", response.data["error"]["field_errors"])
        self.assertFalse(self.logs().exists())

    def test_duplicate_is_409(self):
        get_user_model().objects.create_user("13800138000")
        response = self.rename()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"]["message"], "登录账号已存在，请换一个账号。")
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "wecom_0a1b2c3d4e5f")

    def test_admin_account_is_protected(self):
        self.assertEqual(self.rename(employee=self.admin_employee).status_code, 409)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.username, "admin")

    def test_employee_without_account_is_409(self):
        employee = Employee.objects.create(employee_code="LOGIN_NONE", display_name="没有账号")
        self.assertEqual(self.rename(employee=employee).status_code, 409)

    def test_needs_manage_accounts(self):
        operator = get_user_model().objects.create_user("login_operator")
        Employee.objects.create(user=operator, employee_code="LOGIN_OPERATOR", display_name="没有权限的人")
        self.client.force_login(operator)
        self.assertEqual(self.rename().status_code, 403)
        role = RoleProfile.objects.create(role_code="LOGIN_OPERATOR_ROLE", display_name="账号管理",
                                          auth_group=Group.objects.create(name="账号管理"))
        RoleActionGrant.objects.create(role=role, scope="MODULE", permission=Permission.objects.get(
            content_type__app_label="access_control", codename="manage_accounts"))
        EmployeeRoleAssignment.objects.create(employee=operator.employee_profile, role_profile=role,
                                              effective_from=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.rename().status_code, 200)

    def test_stale_if_match_is_412(self):
        stale = etag_for_instance(self.employee)
        self.assertEqual(self.rename().status_code, 200)
        self.assertEqual(self.rename("13900139000", HTTP_IF_MATCH=stale).status_code, 412)

    def test_wecom_account_still_resolves_after_rename(self):
        self.user.set_unusable_password()
        self.user.save()
        WeComBinding.objects.create(employee=self.employee, corp_id="login-test", user_id="source-id",
                                    member_name="测试员工", source="AUTO", created_account=True)
        self.assertEqual(self.rename().status_code, 200)
        # 企业微信登录按绑定找人，不看登录名
        self.assertEqual(_existing_binding("login-test", "source-id").employee.user_id, self.user.pk)
        self.employee.refresh_from_db()
        reset = self.client.post(f"/api/v1/access/employees/{self.employee.pk}/reset-password/", {"password": PASSWORD},
                                 format="json", HTTP_IF_MATCH=etag_for_instance(self.employee))
        self.assertEqual(reset.status_code, 200, reset.data)
        phone = APIClient()
        login = phone.post("/api/auth/login/", {"username": "13800138000", "password": PASSWORD}, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        self.assertEqual(login.data["user"]["id"], self.user.pk)
