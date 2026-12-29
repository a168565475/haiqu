"""订单上的人从业务部里选：业务是业务员和客户经理，采购、跟单、验货都是中台。"""
from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import Employee, EmployeeOrganizationAssignment, EmployeeRoleAssignment

DEPARTMENT = "DEPT_BUSINESS"
SALES_ROLES = ("SALESPERSON", "ACCOUNT_MANAGER")
# “中台”是在 ERP 里建的角色，代码是系统给的，改名字不影响
MIDDLE_ROLES = ("ROLE_5EE76DEC357247968ECC1B252B68DD1C",)


def _current(rows):
    now = timezone.now()
    return rows.filter(effective_from__lte=now).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now))


def business_staff():
    """返回 [(员工, 是不是业务, 是不是中台)]；业务部里没有这几个岗位的不列。"""
    members = _current(EmployeeOrganizationAssignment.objects.filter(organization_unit__unit_code=DEPARTMENT)).values("employee_id")
    roles = {}
    for employee_id, code in _current(EmployeeRoleAssignment.objects.filter(
            employee_id__in=members, role_profile__role_code__in=(*SALES_ROLES, *MIDDLE_ROLES))).values_list("employee_id", "role_profile__role_code"):
        roles.setdefault(employee_id, set()).add(code)
    people = Employee.objects.filter(pk__in=roles, archived_at__isnull=True, status="ACTIVE").order_by("display_name")
    return [(person, bool(roles[person.pk] & set(SALES_ROLES)), bool(roles[person.pk] & set(MIDDLE_ROLES))) for person in people]
