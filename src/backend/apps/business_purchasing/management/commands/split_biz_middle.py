"""把业务部的“中台”拆成几个部门：建部门和岗位、配权限、把人搬过去。

名单是一个 JSON 文件：{"业务采购": ["姓名", …], …}，放在 document/ 里，不进 Git。
默认照做一遍再全部撤回，只看结果；加 --execute 才留下。重复跑不会重复建、重复搬。
"""
import json
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.access_control.models import RoleActionGrant
from apps.access_control.organization_services import create_department, replace_employee_departments, set_role_department
from apps.access_control.services import create_role, replace_employee_roles, replace_grants, require_manager
from apps.business_purchasing.permissions import APP
from apps.business_purchasing.staff import BRANCHES, DEPARTMENT, MIDDLE_ROLE, _current
from apps.core.api.concurrency import etag_for_instance
from apps.organizations.models import Employee, OrganizationUnit, RoleProfile


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--people", required=True, help="名单文件")
        parser.add_argument("--actor", required=True, help="操作人的员工编号")
        parser.add_argument("--execute", action="store_true")

    @transaction.atomic
    def handle(self, *args, people, actor, execute, **options):
        employee = Employee.objects.select_related("user").filter(employee_code=actor).first()
        if employee is None or employee.user is None:
            raise CommandError("没有这个操作人。")
        self.request = SimpleNamespace(user=employee.user, employee=employee, META={}, headers={})
        require_manager(self.request)
        self.business = OrganizationUnit.objects.get(unit_code=DEPARTMENT)
        self.middle = RoleProfile.objects.filter(role_code=MIDDLE_ROLE).first()
        chosen = self._read(people)
        places = {}
        for order, (unit_code, (name, role_code)) in enumerate(BRANCHES.items(), 1):
            places[name] = self._place(unit_code, name, role_code, order * 10)
        granted = StringIO()
        call_command("setup_biz_roles", execute=True, actor=actor, stdout=granted)
        for line in granted.getvalue().splitlines():
            if line.endswith(("加上", "收回", "没动")):
                self.stdout.write(line)
        for name, employees in chosen.items():
            for person in employees:
                self._move(person, name, *places[name])
        if self.middle:
            left = _current(self.middle.employee_assignments.filter(employee__status="ACTIVE")).values_list("employee__display_name", flat=True)
            self.stdout.write(f"还在“{self.middle.display_name}”里的：{'、'.join(sorted(left)) or '没有了'}")
        if not execute:
            transaction.set_rollback(True)
        self.stdout.write("已写入。" if execute else "只是预览，上面的都撤回了。确认后加 --execute。")

    def _read(self, path):
        names = {name for name, _role in BRANCHES.values()}
        chosen, seen = {}, set()
        for name, people in json.loads(Path(path).read_text(encoding="utf-8")).items():
            if name not in names:
                raise CommandError(f"没有“{name}”这个部门。")
            chosen[name] = []
            for person in people:
                found = list(_current(self.business.employee_assignments.filter(
                    employee__display_name=person, employee__status="ACTIVE", employee__archived_at__isnull=True)).select_related("employee"))
                if len(found) != 1:
                    raise CommandError(f"业务部里叫“{person}”的有 {len(found)} 个，认不准。")
                if person in seen:
                    raise CommandError(f"“{person}”写了两次。")
                seen.add(person)
                chosen[name].append(found[0].employee)
        return chosen

    def _place(self, unit_code, name, role_code, order):
        unit = OrganizationUnit.objects.filter(unit_code=unit_code).first()
        if unit is None:
            unit = create_department(self.request, {"unit_code": unit_code, "unit_name": name, "parent_id": self.business.pk, "sort_order": self.business.sort_order + order})
            self.stdout.write(f"新建部门：{name}")
        role = RoleProfile.objects.filter(role_code=role_code).first()
        if role is None:
            role = create_role(self.request, {"role_code": role_code, "display_name": name})
            # 中台原来有的别的模块的权限照样带过去；采购的由 setup_biz_roles 按部门给
            kept = RoleActionGrant.objects.filter(role=self.middle).exclude(permission__content_type__app_label=APP).select_related("permission__content_type")
            rows = [{"permission": f"{grant.permission.content_type.app_label}.{grant.permission.codename}", "scope": grant.scope} for grant in kept]
            if rows:
                role = replace_grants(self._holding(role), role.pk, rows)
            role = set_role_department(self._holding(role), role.pk, unit.pk)
        return unit, role

    def _holding(self, instance):
        """这几个服务要带上刚读到的版本号，和页面上保存一样。"""
        return SimpleNamespace(**{**vars(self.request), "headers": {"If-Match": etag_for_instance(instance)}})

    def _move(self, person, name, unit, role):
        """主部门还是业务部，考勤、工资、客户那边不用改；多一个下级部门。中台换成新岗位，别的岗位不动。"""
        now = {row.organization_unit_id: row for row in _current(person.organization_assignments.all())}
        branches = set(OrganizationUnit.objects.filter(unit_code__in=BRANCHES).values_list("pk", flat=True))
        rows = [{"department_id": pk, "is_primary": row.is_primary, "position_title": row.position_title}
                for pk, row in now.items() if pk == unit.pk or pk not in branches]
        if unit.pk not in now:
            rows.append({"department_id": unit.pk, "is_primary": False, "position_title": ""})
        roles = set(_current(person.role_assignments.all()).values_list("role_profile_id", flat=True))
        others = set(RoleProfile.objects.filter(role_code__in=[MIDDLE_ROLE, *(code for _name, code in BRANCHES.values())]).values_list("pk", flat=True))
        wanted = roles - others | {role.pk}
        if {row["department_id"] for row in rows} == set(now) and wanted == roles:
            self.stdout.write(f"{person.display_name}：已经在{name}")
            return
        replace_employee_departments(self.request, person.pk, rows, expected_etag=etag_for_instance(person))
        person.refresh_from_db()
        replace_employee_roles(self.request, person.pk, sorted(wanted), expected_etag=etag_for_instance(person))
        self.stdout.write(f"{person.display_name} → {name}")
