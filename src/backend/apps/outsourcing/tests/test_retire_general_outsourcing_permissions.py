"""通用委外退役迁移：保留码连同授权改挂管材外发单，退役码及授权删除，其他授权不变。"""
from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from apps.access_control.models import RoleActionGrant, RoleGrantResource
from apps.material_issues.models import MetalProcessingSource
from apps.organizations.models import Employee, RoleProfile
from apps.outsourcing.models import OutsourcingFactory, TubeOutsourcingOrder
from apps.workshop_config.models import Workshop

migration = import_module("apps.outsourcing.migrations.0032_retire_general_outsourcing")


def role(code, *permissions):
    group = Group.objects.create(name=code)
    group.permissions.add(*permissions)
    return RoleProfile.objects.create(auth_group=group, role_code=code, display_name=code)


class RetireGeneralOutsourcingPermissionsTests(TestCase):
    def setUp(self):
        self.workshop = Workshop.objects.get_or_create(name="金工车间")[0]
        self.tube_type = ContentType.objects.get_for_model(TubeOutsourcingOrder)
        self.old_type = ContentType.objects.get_or_create(app_label="outsourcing", model="outsourcingorder")[0]

    def old_permission(self, codename, content_type=None):
        return Permission.objects.create(content_type=content_type or self.old_type, codename=codename, name=codename)

    def test_kept_codes_move_with_grants_and_retired_codes_are_removed(self):
        # 迁移时新位置尚无此权限：旧行原样改挂，授权、资源范围、组和账号权限不动。
        stale = Permission.objects.filter(content_type=self.tube_type, codename="confirm_return_outsourcingorder")
        stale_grants = RoleActionGrant.objects.filter(permission__in=stale)
        migration._delete_grants(apps, stale_grants)
        stale.delete()
        moved = self.old_permission("confirm_return_outsourcingorder")
        # 新位置已有同码权限（post_migrate 建立）：授权并入已有权限。
        merged_old = self.old_permission("view_outsourcingorder")
        tube_view = Permission.objects.get(content_type=self.tube_type, codename="view_outsourcingorder")
        reconcile = self.old_permission("reconcile_outsourcingorder")
        dispatch_type = ContentType.objects.get_or_create(app_label="outsourcing", model="outsourcingdispatch")[0]
        dispatch_view = self.old_permission("view_outsourcingdispatch", dispatch_type)
        external_type = ContentType.objects.get_or_create(app_label="material_issues", model="metalprocessingexternalorder")[0]
        external_create = self.old_permission("create_metalprocessingexternalorder", external_type)
        source_type = ContentType.objects.get_for_model(MetalProcessingSource)
        rework = Permission.objects.get_or_create(content_type=source_type, codename="register_metalprocessingrework",
                                                  defaults={"name": "可登记金工返工"})[0]
        completion = Permission.objects.get(content_type=source_type, codename="register_metalprocessingcompletion")
        factory_view = Permission.objects.get(content_type=ContentType.objects.get_for_model(OutsourcingFactory),
                                              codename="view_outsourcingfactory")

        warehouse = role("RETIRE_OUTS_STOCK", moved, merged_old, reconcile, dispatch_view, external_create, rework,
                         completion, factory_view)
        moved_grant = RoleActionGrant.objects.create(role=warehouse, permission=moved, scope="WORKSHOP")
        moved_resource = RoleGrantResource.objects.create(grant=moved_grant, workshop=self.workshop)
        merged_grant = RoleActionGrant.objects.create(role=warehouse, permission=merged_old, scope="MODULE")
        retired_grant = RoleActionGrant.objects.create(role=warehouse, permission=reconcile, scope="WORKSHOP")
        RoleGrantResource.objects.create(grant=retired_grant, workshop=self.workshop)
        for permission in (dispatch_view, external_create, rework):
            RoleActionGrant.objects.create(role=warehouse, permission=permission, scope="MODULE")
        kept_grants = [RoleActionGrant.objects.create(role=warehouse, permission=permission, scope="MODULE")
                       for permission in (completion, factory_view)]
        # 同角色同范围两处都有授权：只留新位置原有的一条。
        both = role("RETIRE_OUTS_BOTH", merged_old, tube_view)
        RoleActionGrant.objects.create(role=both, permission=merged_old, scope="MODULE")
        existing_grant = RoleActionGrant.objects.create(role=both, permission=tube_view, scope="MODULE")
        user = get_user_model().objects.create_user("retire_outs_user")
        # 权限后端只认在职员工账号。
        Employee.objects.create(user=user, employee_code="RETIRE_OUTS_USER", display_name="退役迁移测试员")
        user.user_permissions.add(moved, merged_old, reconcile, factory_view)

        migration.retire_legacy_outsourcing_permissions(apps, None)

        moved.refresh_from_db()
        self.assertEqual((moved.content_type_id, moved.name), (self.tube_type.pk, "可确认委外回厂"))
        self.assertFalse(Permission.objects.filter(pk__in=[merged_old.pk, reconcile.pk, dispatch_view.pk,
                                                           external_create.pk, rework.pk]).exists())
        self.assertEqual(set(RoleActionGrant.objects.filter(role=warehouse).values_list("pk", "permission_id")),
                         {(moved_grant.pk, moved.pk), (merged_grant.pk, tube_view.pk),
                          *((grant.pk, grant.permission_id) for grant in kept_grants)})
        self.assertEqual(list(RoleGrantResource.objects.filter(grant__role=warehouse)), [moved_resource])
        self.assertEqual(list(RoleActionGrant.objects.filter(role=both)), [existing_grant])
        self.assertEqual(set(warehouse.auth_group.permissions.all()), {moved, tube_view, completion, factory_view})
        self.assertEqual(list(both.auth_group.permissions.all()), [tube_view])
        self.assertEqual(set(user.user_permissions.all()), {moved, tube_view, factory_view})
        fresh = get_user_model().objects.get(pk=user.pk)
        self.assertTrue(fresh.has_perm("outsourcing.confirm_return_outsourcingorder"))
        self.assertTrue(fresh.has_perm("outsourcing.view_outsourcingorder"))
        self.assertFalse(fresh.has_perm("outsourcing.reconcile_outsourcingorder"))
        self.assertFalse(ContentType.objects.filter(pk__in=[self.old_type.pk, dispatch_type.pk, external_type.pk]).exists())
        self.assertTrue(ContentType.objects.filter(pk__in=[self.tube_type.pk, source_type.pk]).count() == 2)
