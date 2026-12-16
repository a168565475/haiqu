from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.organizations.models import Employee, EmployeeRoleAssignment, EmployeeStatus, RoleProfile
from apps.outreach.api.views import outreach_owner_options

PERM = "outreach.view_leadcompany"


def permission(code):
    app_label, codename = code.split(".")
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


class OwnerOptionsTests(TestCase):
    """负责人名单一条查询算完，结果要和逐个 user.has_perm 一样。"""

    def setUp(self):
        self.now = timezone.now()
        self.seq = 0
        self.leads = permission(PERM)
        self.sales = self.role("SALES", self.leads)
        self.other = self.role("OTHER", permission("outreach.view_searchsettings"))

    def role(self, code, *perms, archived=False):
        group = Group.objects.create(name=f"role-{code}")
        group.permissions.add(*perms)
        return RoleProfile.objects.create(auth_group=group, role_code=code, display_name=code,
                                          archived_at=self.now if archived else None)

    def person(self, name, *, superuser=False, active=True, status=EmployeeStatus.ACTIVE, archived=False, login=True):
        self.seq += 1
        user = get_user_model().objects.create_user(username=f"owner{self.seq}", is_superuser=superuser,
                                                    is_active=active) if login else None
        return Employee.objects.create(user=user, employee_code=f"OWN{self.seq:03d}", display_name=name, status=status,
                                       archived_at=self.now if archived else None)

    def assign(self, employee, role, start=-1, end=None):
        EmployeeRoleAssignment.objects.create(
            employee=employee, role_profile=role, effective_from=self.now + timedelta(days=start),
            effective_to=self.now + timedelta(days=end) if end is not None else None)

    def test_same_people_as_has_perm(self):
        self.person("超级管理员", superuser=True)
        self.person("超级管理员已归档", superuser=True, archived=True)
        self.person("直接授权").user.user_permissions.add(self.leads)
        self.person("直接授权已归档", archived=True).user.user_permissions.add(self.leads)
        group = Group.objects.create(name="plain-group")
        group.permissions.add(self.leads)
        self.person("用户组").user.groups.add(group)
        self.assign(self.person("岗位在任"), self.sales)
        self.assign(self.person("岗位到期日在后面"), self.sales, end=30)
        self.assign(self.person("岗位已到期"), self.sales, start=-30, end=-1)
        self.assign(self.person("岗位还没生效"), self.sales, start=5)
        self.assign(self.person("岗位已归档"), self.role("OLD", self.leads, archived=True))
        self.assign(self.person("岗位没这个权限"), self.other)
        mixed = self.person("一段已到期一段没生效")
        self.assign(mixed, self.sales, start=-30, end=-1)
        self.assign(mixed, self.sales, start=5)
        split = self.person("旧岗位有权限已到期、新岗位没权限")
        self.assign(split, self.sales, start=-30, end=-1)
        self.assign(split, self.other)
        self.person("账号停用", active=False).user.user_permissions.add(self.leads)
        self.person("员工停用", status=EmployeeStatus.INACTIVE).user.user_permissions.add(self.leads)
        self.person("员工离职", status=EmployeeStatus.LEFT).user.user_permissions.add(self.leads)
        self.person("没有账号", login=False)
        self.person("什么权限都没有")

        with self.assertNumQueries(1):
            names = [item["label"] for item in outreach_owner_options()]
        expected = sorted(e.display_name for e in Employee.objects.filter(status=EmployeeStatus.ACTIVE, user__is_active=True)
                          if get_user_model().objects.get(pk=e.user_id).has_perm(PERM))
        self.assertEqual(names, expected)
        self.assertEqual(sorted(names), sorted(["超级管理员", "超级管理员已归档", "直接授权", "用户组", "岗位在任", "岗位到期日在后面"]))


class SearchPageQueriesTests(TestCase):
    """全球猎手打开一次的查询次数不随员工人数增加。"""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="page_admin")
        Employee.objects.create(user=self.user, employee_code="PAGE_ADMIN", display_name="管理员")
        self.user.user_permissions.add(permission("outreach.view_searchsettings"), permission("outreach.change_searchsettings"))
        group = Group.objects.create(name="role-PAGE")
        group.permissions.add(permission(PERM))
        self.role = RoleProfile.objects.create(auth_group=group, role_code="PAGE", display_name="业务")
        self.client = APIClient()
        self.client.force_login(self.user)
        self.seq = 0

    def add_sales(self, count):
        for _ in range(count):
            self.seq += 1
            employee = Employee.objects.create(user=get_user_model().objects.create_user(username=f"sales{self.seq}"),
                                               employee_code=f"SALES{self.seq:03d}", display_name=f"业务员{self.seq:03d}")
            EmployeeRoleAssignment.objects.create(employee=employee, role_profile=self.role,
                                                  effective_from=timezone.now() - timedelta(days=1))

    def page_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get("/api/v1/outreach/search/")
        self.assertEqual(response.status_code, 200)
        return len(queries.captured_queries), response.data["data"]

    def test_query_count_does_not_grow_with_staff(self):
        self.add_sales(3)
        self.page_queries()
        few, _ = self.page_queries()
        self.add_sales(20)
        many, data = self.page_queries()
        self.assertEqual(many, few)
        self.assertEqual(len(data["options"]["owners"]), 23)
        xfindly_row = next(c for c in data["channels"] if c["oauth"])
        self.assertEqual([row["name"] for row in xfindly_row["auto_limits"]],
                         [item["label"] for item in data["options"]["owners"]])
