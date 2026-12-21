"""员工车间范围、生产批次退役迁移：只删退役模型的默认权限、授权与模型类型。"""
from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from apps.access_control.models import RoleActionGrant, RoleGrantResource
from apps.organizations.models import RoleProfile
from apps.workshop_config.models import Workshop

MIGRATIONS = (
    ("apps.workshop_reporting.migrations.0024_retire_reporting_scope", "workshop_reporting", "workshopreportingscope"),
    ("apps.production_tasks.migrations.0027_retire_run_batch_permissions", "production_tasks", "productionrunbatch"),
)


class RetireModelDefaultPermissionsTests(TestCase):
    def test_removes_only_retired_model_permissions(self):
        kept = Permission.objects.get(content_type__app_label="workshop_reporting", codename="view_workreport")
        for index, (path, app_label, model) in enumerate(MIGRATIONS):
            with self.subTest(model=model):
                retired_type = ContentType.objects.create(app_label=app_label, model=model)
                retired = Permission.objects.create(content_type=retired_type, codename=f"view_{model}", name="查看")
                group = Group.objects.create(name=f"RETIRE_DEFAULT_{index}")
                group.permissions.add(retired, kept)
                role = RoleProfile.objects.create(auth_group=group, role_code=f"RETIRE_DEFAULT_{index}", display_name="退役")
                retired_grant = RoleActionGrant.objects.create(role=role, permission=retired, scope="WORKSHOP")
                RoleGrantResource.objects.create(grant=retired_grant, workshop=Workshop.objects.first())
                kept_grant = RoleActionGrant.objects.create(role=role, permission=kept, scope="MODULE")
                user = get_user_model().objects.create_user(f"retire_default_{index}")
                user.user_permissions.add(retired, kept)

                import_module(path).remove_retired_permissions(apps, None)

                self.assertEqual(list(RoleActionGrant.objects.filter(role=role)), [kept_grant])
                self.assertFalse(RoleGrantResource.objects.filter(grant_id=retired_grant.pk).exists())
                self.assertEqual(list(group.permissions.all()), [kept])
                self.assertEqual(list(user.user_permissions.all()), [kept])
                self.assertFalse(Permission.objects.filter(pk=retired.pk).exists())
                self.assertFalse(ContentType.objects.filter(pk=retired_type.pk).exists())
                self.assertTrue(Permission.objects.filter(pk=kept.pk).exists())
