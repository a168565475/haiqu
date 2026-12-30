"""订单上的人从业务部里选：业务是业务员和客户经理，采购、跟单、验货各从自己的部门选。"""
from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import Employee, EmployeeOrganizationAssignment, EmployeeRoleAssignment

DEPARTMENT = "DEPT_BUSINESS"
# 业务部下面的部门，一个部门一个同名岗位；名字前面带“业务”，和工厂的采购部、财务部分开。部门编码 → (名字, 岗位编码)
BRANCHES = {
    "DEPT_BUSINESS_PURCHASE": ("业务采购", "BIZ_PURCHASER"),
    "DEPT_BUSINESS_FOLLOW": ("业务跟单", "BIZ_FOLLOWER"),
    "DEPT_BUSINESS_INSPECT": ("业务验货", "BIZ_INSPECTOR"),
    "DEPT_BUSINESS_OPERATE": ("业务运营", "BIZ_OPERATOR"),
    "DEPT_BUSINESS_FINANCE": ("业务财务", "BIZ_FINANCE"),
    "DEPT_BUSINESS_DESIGN": ("业务设计", "BIZ_DESIGNER"),
    "DEPT_BUSINESS_ADMIN": ("业务行政", "BIZ_ADMIN"),
}
# 原来混在一起的“中台”，拆部门时从这里往外搬；编码是系统给的
MIDDLE_ROLE = "ROLE_5EE76DEC357247968ECC1B252B68DD1C"
# 岗位 → 能填在订单的哪一格
JOBS = {
    "SALESPERSON": "salesperson", "ACCOUNT_MANAGER": "salesperson",
    "BIZ_PURCHASER": "purchaser", "BIZ_OPERATOR": "purchaser",
    "BIZ_FOLLOWER": "order_follower", "BIZ_INSPECTOR": "inspector",
}


def _current(rows):
    now = timezone.now()
    return rows.filter(effective_from__lte=now).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now))


def business_staff():
    """返回 [(员工, {能填在订单的哪几格})]；业务部里没有这几个岗位的不列。"""
    members = _current(EmployeeOrganizationAssignment.objects.filter(organization_unit__unit_code=DEPARTMENT)).values("employee_id")
    jobs = {}
    for employee_id, code in _current(EmployeeRoleAssignment.objects.filter(
            employee_id__in=members, role_profile__role_code__in=JOBS)).values_list("employee_id", "role_profile__role_code"):
        jobs.setdefault(employee_id, set()).add(JOBS[code])
    people = Employee.objects.filter(pk__in=jobs, archived_at__isnull=True, status="ACTIVE").order_by("display_name")
    return [(person, jobs[person.pk]) for person in people]
