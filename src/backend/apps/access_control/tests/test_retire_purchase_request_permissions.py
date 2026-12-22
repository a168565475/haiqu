"""独立采购申请退役迁移：只删对应授权与权限，其他授权保持不变。"""
from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from apps.access_control.models import RoleActionGrant, RoleGrantResource
from apps.organizations.models import RoleProfile
from apps.workshop_config.models import Workshop

migration = import_module("apps.access_control.migrations.0013_retire_purchase_request_permissions")


class RetirePurchaseRequestPermissionsTests(TestCase):
    def test_removes_only_retired_grants_permissions_and_content_types(self):
        request_type = ContentType.objects.create(app_label="procurement", model="purchaserequest")
        grant_type = ContentType.objects.get_for_model(RoleActionGrant)
        view_request = Permission.objects.create(content_type=request_type, codename="view_purchaserequest", name="查看采购申请")
        submit_request = Permission.objects.create(content_type=grant_type, codename="submit_purchaserequest", name="提交采购申请")
        kept = Permission.objects.get(content_type__app_label="procurement", codename="view_purchaseorder")

        group = Group.objects.create(name="RETIRE_PR_ROLE")
        group.permissions.add(view_request, submit_request, kept)
        role = RoleProfile.objects.create(auth_group=group, role_code="RETIRE_PR_ROLE", display_name="采购")
        retired_grant = RoleActionGrant.objects.create(role=role, permission=view_request, scope="WORKSHOP")
        RoleGrantResource.objects.create(grant=retired_grant, workshop=Workshop.objects.first())
        RoleActionGrant.objects.create(role=role, permission=submit_request, scope="MODULE")
        kept_grant = RoleActionGrant.objects.create(role=role, permission=kept, scope="MODULE")
        user = get_user_model().objects.create_user("retire_pr_user")
        user.user_permissions.add(view_request, kept)

        migration.remove_retired_purchase_request_permissions(apps, None)

        self.assertEqual(list(RoleActionGrant.objects.filter(role=role)), [kept_grant])
        self.assertFalse(RoleGrantResource.objects.filter(grant_id=retired_grant.pk).exists())
        self.assertEqual(list(group.permissions.all()), [kept])
        self.assertEqual(list(user.user_permissions.all()), [kept])
        self.assertFalse(Permission.objects.filter(pk__in=[view_request.pk, submit_request.pk]).exists())
        self.assertFalse(ContentType.objects.filter(pk=request_type.pk).exists())
        self.assertTrue(ContentType.objects.filter(pk=grant_type.pk).exists())
