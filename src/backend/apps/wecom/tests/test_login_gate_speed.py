"""登录授权检查每个请求都会执行：有正常授权的人只做简单查询，判断结果与完整规则一致。"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.access_control.catalog import PERMISSION_CODES
from apps.access_control.models import AccessScope, RoleActionGrant
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.login_selectors import grant_allows_login, role_action_filter
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import waiting_for_role


class LoginGateSpeedTests(TestCase):
    def employee(self, code, *, bound=True, **account):
        user = get_user_model().objects.create_user(code.lower(), **account)
        employee = Employee.objects.create(user=user, employee_code=code, display_name=code)
        if bound:
            WeComBinding.objects.create(corp_id="corp", user_id=code, member_name=code, employee=employee, source="MANUAL")
        return employee

    def role(self, employee, *grants):
        role = RoleProfile.objects.create(auth_group=Group.objects.create(name=employee.employee_code),
                                          role_code=employee.employee_code, display_name="测试角色")
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role,
                                              effective_from=timezone.now() - timedelta(hours=1))
        for code, scope in grants:
            app_label, codename = code.split(".", 1)
            RoleActionGrant.objects.create(role=role, scope=scope, permission=Permission.objects.get(
                content_type__app_label=app_label, codename=codename))
        return role

    def assert_light(self, employee):
        user = get_user_model().objects.get(pk=employee.user_id)
        with CaptureQueriesContext(connection) as queries:
            self.assertFalse(waiting_for_role(user))
        self.assertLessEqual(len(queries), 3)
        self.assertLess(max(len(query["sql"]) for query in queries), 2000)

    def test_people_with_normal_access_only_run_light_queries(self):
        authorized = self.employee("GATE_ROLE")
        self.role(authorized, ("reference_data.view_country", "OWN"), ("reference_data.view_country", "MODULE"))
        self.assert_light(authorized)
        self.assert_light(self.employee("GATE_SUPER", is_superuser=True))
        self.assert_light(self.employee("GATE_UNBOUND", bound=False))

    def test_every_permission_and_scope_is_judged_the_same_as_the_full_rule(self):
        for configured in (True, False):
            with self.subTest(资源范围开关=configured), override_settings(ACCESS_RESOURCE_SCOPES_ENABLED=configured):
                employee = self.employee(f"GATE_ALL_{int(configured)}")
                role = self.role(employee)
                RoleActionGrant.objects.bulk_create(
                    RoleActionGrant(role=role, permission=permission, scope=scope)
                    for permission in Permission.objects.all() for scope in AccessScope.values)
                rows = set(RoleActionGrant.objects.filter(role=role).values_list(
                    "permission__content_type__app_label", "permission__codename", "scope"))
                full_rule = set(EmployeeRoleAssignment.objects.filter(employee=employee).filter(role_action_filter()).values_list(
                    "role_profile__action_grants__permission__content_type__app_label",
                    "role_profile__action_grants__permission__codename", "role_profile__action_grants__scope"))
                self.assertGreater(len(full_rule), len(PERMISSION_CODES) // 2)
                self.assertLess(len(full_rule), len(rows))
                self.assertEqual({row for row in rows if grant_allows_login(f"{row[0]}.{row[1]}", row[2])}, full_rule)
