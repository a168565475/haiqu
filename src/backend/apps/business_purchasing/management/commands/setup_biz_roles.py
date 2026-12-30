"""给业务部几个岗位配好采购模块的权限。默认只看，加 --execute 才写；已经给过别的范围的不改，列出来让人定。"""
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.access_control.catalog import projected_permission_ids, scopes_for, validate_grants
from apps.access_control.models import RoleActionGrant
from apps.access_control.selectors import role_snapshot
from apps.access_control.services import assert_managed_projection, audit, require_manager
from apps.business_purchasing.permissions import APP, BUSINESS_PURCHASING_PERMISSIONS, CHANGE_ORDER, CHANGE_SUPPLIER, FOLLOW_ORDER, PAY, VIEW_ORDER, VIEW_SUPPLIER
from apps.business_purchasing.staff import MIDDLE_ROLES
from apps.organizations.models import Employee, RoleProfile

NAMES = {"OWN": "本人", "TEAM": "所管团队", "MODULE": "全部"}
ROLES = {
    "SALESPERSON": {VIEW_ORDER: "OWN", CHANGE_ORDER: "OWN"},
    "ACCOUNT_MANAGER": {VIEW_ORDER: "TEAM", CHANGE_ORDER: "TEAM"},
    **{code: {VIEW_ORDER: "OWN", CHANGE_ORDER: "OWN", FOLLOW_ORDER: "OWN", VIEW_SUPPLIER: "MODULE", CHANGE_SUPPLIER: "MODULE"} for code in MIDDLE_ROLES},
    "FINANCE": {PAY: "MODULE"},
}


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
        for code, wanted in ROLES.items():
            role = RoleProfile.objects.filter(role_code=code, archived_at__isnull=True).first()
            if role is None:
                self.stdout.write(f"没有这个角色：{code}")
                continue
            self._one(role, wanted, request)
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
