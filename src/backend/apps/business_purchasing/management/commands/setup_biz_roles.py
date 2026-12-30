"""给业务部几个岗位配好采购模块的权限，收回给错的。默认只看，加 --execute 才写；已经给过别的范围的不改，列出来让人定。"""
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.access_control.catalog import projected_permission_ids, scopes_for, validate_grants
from apps.access_control.models import RoleActionGrant
from apps.access_control.selectors import role_snapshot
from apps.access_control.services import assert_managed_projection, audit, require_manager
from apps.business_purchasing.permissions import APP, BUSINESS_PURCHASING_PERMISSIONS, CHANGE_ORDER, CHANGE_SUPPLIER, FOLLOW_ORDER, PAY, SUPPLIER_ACCOUNT, VIEW_ORDER, VIEW_SUPPLIER
from apps.organizations.models import Employee, RoleProfile

NAMES = {"OWN": "本人", "TEAM": "所管团队", "ALL": "全部", "MODULE": "全部"}
ROLES = {
    "SALESPERSON": {VIEW_ORDER: "OWN", CHANGE_ORDER: "OWN"},
    "ACCOUNT_MANAGER": {VIEW_ORDER: "TEAM", CHANGE_ORDER: "TEAM", VIEW_SUPPLIER: "MODULE"},
    **{code: {VIEW_ORDER: "OWN", CHANGE_ORDER: "OWN", FOLLOW_ORDER: "OWN", VIEW_SUPPLIER: "MODULE", CHANGE_SUPPLIER: "MODULE"} for code in ("BIZ_PURCHASER", "BIZ_OPERATOR")},
    "BIZ_FOLLOWER": {VIEW_ORDER: "OWN", FOLLOW_ORDER: "OWN", VIEW_SUPPLIER: "MODULE"},
    "BIZ_INSPECTOR": {VIEW_ORDER: "OWN", VIEW_SUPPLIER: "MODULE"},
    "BIZ_FINANCE": {VIEW_ORDER: "ALL", PAY: "MODULE", VIEW_SUPPLIER: "MODULE", SUPPLIER_ACCOUNT: "MODULE"},
}
# 工厂的财务不管业务部的付款；业务部谁付款在采购设置里选
TAKE_BACK = {"FINANCE": {PAY}}


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--actor", help="操作人的员工编号，写的时候要")

    @transaction.atomic
    def handle(self, *args, execute, actor, **options):
        request = None
        if execute:
            employee = Employee.objects.select_related("user").filter(employee_code=actor or "").first()
            if employee is None or employee.user is None:
                raise CommandError("要写明操作人的员工编号：--actor")
            request = SimpleNamespace(user=employee.user, employee=employee, META={}, headers={})
            require_manager(request)
        for code in (*ROLES, *TAKE_BACK):
            role = RoleProfile.objects.filter(role_code=code, archived_at__isnull=True).first()
            if role is None:
                self.stdout.write(f"没有这个角色：{code}")
                continue
            if code in ROLES:
                self._one(role, ROLES[code], request)
            else:
                self._take_back(role, TAKE_BACK[code], request)
        self.stdout.write("已写入。" if execute else "只是预览，没有写入。确认后加 --execute。")

    def _one(self, role, wanted, request):
        current = {}
        for grant in RoleActionGrant.objects.filter(role=role, permission__content_type__app_label=APP).select_related("permission"):
            current.setdefault(grant.permission.codename, set()).add(grant.scope)
        adding = []
        for codename, scope in wanted.items():
            full = f"{APP}.{codename}"
            label = f"{role.display_name}：{BUSINESS_PURCHASING_PERMISSIONS[full][3]}（{BUSINESS_PURCHASING_PERMISSIONS[full][1]}，{NAMES[scope]}）"
            have = current.get(codename)
            assert scope in scopes_for(full)
            self.stdout.write(label + ("  已经有了" if have == {scope} else f"  现在是 {'、'.join(sorted(have))}，没动" if have else "  加上"))
            if not have:
                adding.append({"permission": full, "scope": scope})
        if request is None or not adding:
            return
        role = RoleProfile.objects.select_for_update().get(pk=role.pk)
        before, grants = role_snapshot(role), validate_grants(adding)
        RoleActionGrant.objects.bulk_create([RoleActionGrant(role=role, permission=permission, scope=scope) for permission, scope in grants])
        role.auth_group.permissions.add(*projected_permission_ids(grants))
        role.save(update_fields=["updated_at"])
        audit(request, role, "ROLE_GRANT_ADD", before, role_snapshot(role))
        assert_managed_projection(role)

    def _take_back(self, role, codenames, request):
        given = RoleActionGrant.objects.filter(role=role, permission__content_type__app_label=APP, permission__codename__in=codenames).select_related("permission")
        for grant in given:
            label = BUSINESS_PURCHASING_PERMISSIONS[f"{APP}.{grant.permission.codename}"]
            self.stdout.write(f"{role.display_name}：{label[3]}（{label[1]}，{NAMES[grant.scope]}）  收回")
        if request is None or not given:
            return
        role = RoleProfile.objects.select_for_update().get(pk=role.pk)
        assert_managed_projection(role)
        before = role_snapshot(role)
        given.delete()
        left = RoleActionGrant.objects.filter(role=role).select_related("permission")
        role.auth_group.permissions.set(projected_permission_ids([(grant.permission, grant.scope) for grant in left]))
        role.save(update_fields=["updated_at"])
        audit(request, role, "ROLE_GRANTS_REPLACE", before, role_snapshot(role))
        assert_managed_projection(role)
