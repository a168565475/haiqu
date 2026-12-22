"""每个请求都要计算权限：只读取用得到的权限行，结果必须与完整目录一致。"""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from ..catalog import IMPLIED, PERMISSION_CODES, catalog, permission_map, projected_permission_ids
from ..models import RoleActionGrant
from ..selectors import effective_access


def permission_rows_read(queries):
    """所有读取权限表的语句；返回没有限定权限代码、角色或账号的语句。"""
    return [item["sql"] for item in queries
            if re.search(r'FROM "auth_permission"', item["sql"]) and " WHERE " not in item["sql"]]


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class EffectiveAccessSpeedTests(TestCase):
    def person(self, name, **values):
        user = get_user_model().objects.create_user(username=name, password="test", **values)
        return user, Employee.objects.create(user=user, employee_code=name.upper(), display_name=name)

    def role(self, employee, code, *permissions):
        group = Group.objects.create(name=code)
        role = RoleProfile.objects.create(role_code=code, display_name=code, auth_group=group)
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        for permission_code, scope in permissions:
            app, codename = permission_code.split(".")
            permission = Permission.objects.get(content_type__app_label=app, codename=codename)
            group.permissions.add(permission)
            RoleActionGrant.objects.create(role=role, permission=permission, scope=scope)
        return role

    def test_superuser_actions_match_the_catalog_without_reading_every_permission(self):
        user, _ = self.person("speed_admin", is_superuser=True)
        expected = {item["code"]: {"scopes": ["ALL"] if "ALL" in item["scopes"] else ["MODULE"],
                                   "sources": [{"type": "SUPERUSER"}]} for item in catalog() if item["available"]}
        with CaptureQueriesContext(connection) as queries:
            result = effective_access(user)
        self.assertEqual(result["actions"], expected)
        self.assertEqual(list(result["actions"]), list(expected))
        self.assertEqual(permission_rows_read(queries), [])

    def test_missing_permission_is_not_granted_to_superuser(self):
        user, _ = self.person("speed_missing", is_superuser=True)
        app, codename = PERMISSION_CODES[0].split(".")
        Permission.objects.filter(content_type__app_label=app, codename=codename).delete()
        self.assertNotIn(PERMISSION_CODES[0], effective_access(user)["actions"])

    def test_role_access_never_reads_the_whole_permission_table(self):
        user, employee = self.person("speed_staff")
        parent, children = next(iter(IMPLIED.items()))
        role = self.role(employee, "SPEED_A", (parent, "OWN"))
        self.role(employee, "SPEED_B", ("boms.view_bom", "MODULE"))
        # 关联权限是投影出来的，不能当成历史直接授权；真正多出来的旧权限仍要列出。
        extra = Permission.objects.get(content_type__app_label="boms", codename="delete_bom")
        implied = [Permission.objects.get(content_type__app_label=code.split(".")[0], codename=code.split(".")[1])
                   for code in children]
        role.auth_group.permissions.add(extra, *implied)
        with CaptureQueriesContext(connection) as queries:
            result = effective_access(user)
        self.assertEqual(set(result["actions"]), {parent, "boms.view_bom"})
        self.assertEqual([row["permission"] for row in result["legacy_sources"]], ["boms.delete_bom"])
        self.assertEqual(permission_rows_read(queries), [])

    def test_projection_and_map_return_the_same_permissions_as_before(self):
        parent, children = next(iter(IMPLIED.items()))
        wanted = set(PERMISSION_CODES) | {code for codes in IMPLIED.values() for code in codes}
        everything = {f"{p.content_type.app_label}.{p.codename}": p.pk for p in Permission.objects.select_related("content_type")}
        self.assertEqual({code: p.pk for code, p in permission_map().items()},
                         {code: pk for code, pk in everything.items() if code in wanted})
        grant = Permission.objects.get(pk=everything[parent])
        self.assertEqual(projected_permission_ids([(grant, "OWN")]),
                         {everything[parent], *(everything[code] for code in children)})
