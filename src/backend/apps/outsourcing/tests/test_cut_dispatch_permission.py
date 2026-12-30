"""裁床发料权限：外协把裁床的裁片直接发给车缝厂，只管这一样。"""
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, override_settings

from apps.access_control.catalog import PERMISSION_CODES, catalog, scopes_for
from apps.access_control.models import RoleActionGrant
from apps.access_control.production_role_templates import templates
from apps.access_control.superuser_services import SUPERUSER_ROLE_CODES
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, RoleProfile
from apps.workshop_config.models import Workshop

CUT_DISPATCH = "outsourcing.dispatch_cut_pieces"


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class CutDispatchPermissionTests(TestCase):
    def test_it_exists_and_covers_the_whole_module_only(self):
        self.assertTrue(Permission.objects.filter(content_type__app_label="outsourcing", codename="dispatch_cut_pieces").exists())
        self.assertIn(CUT_DISPATCH, PERMISSION_CODES)
        self.assertEqual(scopes_for(CUT_DISPATCH), ("MODULE",))

    def test_only_the_outsourcing_job_gets_it_by_default(self):
        roles = templates(dict(Workshop.objects.values_list("name", "pk")))
        holders = {code for code, rows in roles.items() if any(row["permission"] == CUT_DISPATCH for row in rows)}
        self.assertEqual(holders, {"OUTSOURCING", *SUPERUSER_ROLE_CODES})
        self.assertEqual([row["scope"] for row in roles["OUTSOURCING"] if row["permission"] == CUT_DISPATCH], ["MODULE"])

    def test_the_rights_page_calls_it_by_name(self):
        row = next((row for row in catalog() if row["code"] == CUT_DISPATCH), None)
        self.assertIsNotNone(row)
        self.assertEqual((row["label"], row["resource_name"], row["available"]), ("车缝外发 · 裁床发料", "车缝外发", True))

    def jobs(self):
        for code, name in (("OUTSOURCING", "外协"), ("WAREHOUSE_KEEPER", "仓管"), ("MERCHANDISER", "跟单")):
            if not RoleProfile.objects.filter(role_code=code).exists():
                RoleProfile.objects.create(auth_group=Group.objects.create(name=f"cut-{code}"), role_code=code, display_name=name)
        self.boss = Employee.objects.create(user=get_user_model().objects.create_superuser("cut-boss"),
                                            employee_code="CUT-BOSS", display_name="管理员")

    def run_command(self, *more, database=None):
        out = StringIO()
        call_command("grant_cut_dispatch_role", "--database-name", database or connection.settings_dict["NAME"], *more, stdout=out)
        return out.getvalue()

    def held(self):
        return set(RoleActionGrant.objects.filter(permission__content_type__app_label="outsourcing",
            permission__codename__in=("dispatch_cut_pieces", "pickup_printed_pieces")).values_list(
                "role__role_code", "permission__codename", "scope"))

    def test_the_command_only_looks_unless_told_to_apply(self):
        self.jobs()
        audits = AuditLog.objects.count()
        said = self.run_command()
        self.assertIn("要加，范围是整个模块", said)
        self.assertIn("只看没改", said)
        for args, database in ((("--apply", "--actor", self.boss.employee_code), "other"), (("--apply", "--actor", "NOBODY"), None)):
            with self.assertRaises(CommandError):
                self.run_command(*args, database=database)
        self.assertEqual((self.held(), AuditLog.objects.count()), (set(), audits))

    def test_the_command_gives_it_to_the_outsourcing_job_and_leaves_a_trace(self):
        self.jobs()
        audits = AuditLog.objects.count()
        for _ in range(2):  # 再跑一次不重复加，也不多留一条
            self.run_command("--apply", "--actor", self.boss.employee_code)
            self.assertEqual(self.held(), {("OUTSOURCING", "dispatch_cut_pieces", "MODULE")})
            self.assertEqual(AuditLog.objects.count(), audits + 1)
        self.assertEqual(AuditLog.objects.order_by("-occurred_at").first().actor_employee, self.boss)
        self.assertIn("已经有了", self.run_command())
