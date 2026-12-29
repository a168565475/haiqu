"""拉货权限：外协在丝印厂登记拉走送车缝，只管这一样。"""
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, override_settings

from apps.access_control.catalog import PERMISSION_CODES, catalog, scopes_for
from apps.access_control.models import RoleActionGrant
from apps.access_control.production_role_templates import templates
from apps.access_control.superuser_services import SUPERUSER_ROLE_CODES
from apps.organizations.models import Employee, RoleProfile
from apps.workshop_config.models import Workshop

PICKUP = "outsourcing.pickup_printed_pieces"


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class PickupPermissionTests(TestCase):
    def test_it_is_in_the_catalogue_with_module_scope_only(self):
        self.assertIn(PICKUP, PERMISSION_CODES)
        self.assertEqual(scopes_for(PICKUP), ("MODULE",))

    def test_only_the_outsourcing_job_gets_it_by_default(self):
        roles = templates(dict(Workshop.objects.values_list("name", "pk")))
        holders = {code for code, rows in roles.items() if any(row["permission"] == PICKUP for row in rows)}
        self.assertEqual(holders, {"OUTSOURCING", *SUPERUSER_ROLE_CODES})
        self.assertEqual([row["scope"] for row in roles["OUTSOURCING"] if row["permission"] == PICKUP], ["MODULE"])

    def test_the_rights_page_calls_it_by_name(self):
        row = next((row for row in catalog() if row["code"] == PICKUP), None)
        self.assertIsNotNone(row)
        self.assertEqual((row["label"], row["resource_name"], row["available"]), ("裁片丝印 · 登记拉货", "裁片丝印", True))

    def jobs(self):
        roles = {}
        for code, name in (("OUTSOURCING", "外协"), ("FACTORY_MANAGER", "厂长"), ("MERCHANDISER", "跟单")):
            roles[code] = RoleProfile.objects.filter(role_code=code).first() or RoleProfile.objects.create(
                auth_group=Group.objects.create(name=f"pickup-{code}"), role_code=code, display_name=name)
        self.boss = Employee.objects.create(user=get_user_model().objects.create_superuser("pickup-boss"),
                                            employee_code="PICKUP-BOSS", display_name="管理员")
        return roles

    def run_command(self, *more, database=None):
        out = StringIO()
        call_command("grant_pickup_role", "--database-name", database or connection.settings_dict["NAME"], *more, stdout=out)
        return out.getvalue()

    def held(self):
        return {(row.role.role_code, row.scope) for row in RoleActionGrant.objects.filter(
            permission__codename="pickup_printed_pieces").select_related("role")}

    def test_the_command_only_looks_unless_told_to_apply(self):
        roles = self.jobs()
        said = self.run_command()
        self.assertIn(f"{roles['OUTSOURCING'].display_name}：要加，范围是整个模块", said)
        self.assertIn("只看没改", said)
        self.assertEqual(self.held(), set())
        for args, database in ((("--apply", "--actor", self.boss.employee_code), "other"), (("--apply", "--actor", "NOBODY"), None)):
            with self.assertRaises(CommandError):
                self.run_command(*args, database=database)
        self.assertEqual(self.held(), set())

    def test_the_command_gives_it_to_the_outsourcing_job_only(self):
        roles = self.jobs()
        for _ in range(2):  # 再跑一次不重复加
            self.run_command("--apply", "--actor", self.boss.employee_code)
            self.assertEqual(self.held(), {("OUTSOURCING", "MODULE")})
        self.assertIn(f"{roles['OUTSOURCING'].display_name}：已经有了", self.run_command())
