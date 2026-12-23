from django.db.models import Q
from django.db.models.functions import Now

from .models import Employee, EmployeeOrganizationAssignment, EmployeeRoleAssignment


def primary_department_code(employee):
    now = Now()
    return employee.organization_assignments.filter(
        is_primary=True, effective_from__lte=now, organization_unit__status="ACTIVE",
        organization_unit__archived_at__isnull=True,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now)).values_list(
        "organization_unit__unit_code", flat=True,
    ).first()


def active_department_employees(department_code):
    """按当前有效归属查询部门员工，兼岗员工也包含在内。"""
    now = Now()
    assignments = EmployeeOrganizationAssignment.objects.filter(
        organization_unit__unit_code=department_code,
        organization_unit__status="ACTIVE",
        organization_unit__archived_at__isnull=True,
        effective_from__lte=now,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now))
    return Employee.objects.filter(
        status="ACTIVE", archived_at__isnull=True,
        pk__in=assignments.values("employee_id"),
    )


def without_workshop_local(queryset):
    """去掉车间主任手工添加的人；他们只在所在车间出现，不进公司级员工名单。"""
    return queryset.exclude(workshop_roster_entries__is_local=True)


def active_role_employees(role_code, *other_role_codes):
    """返回当前持有任一指定有效角色的在职员工。"""
    assignments = EmployeeRoleAssignment.objects.filter(
        role_profile__role_code__in=(role_code, *other_role_codes), role_profile__archived_at__isnull=True,
        effective_from__lte=Now(),
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=Now()))
    return Employee.objects.filter(status="ACTIVE", archived_at__isnull=True,
                                   pk__in=assignments.values("employee_id"))


def employee_filter_choices(candidates, historical_ids):
    """列表筛选保留可见单据的历史人员，不扩大新增/转交时的候选范围。"""
    return Employee.objects.filter(Q(pk__in=candidates.values("pk")) | Q(pk__in=historical_ids)).order_by("employee_code", "pk")
