"""业务采购的权限码、总开关和数据范围。"""
from django.conf import settings
from django.db.models import Q
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission

APP = "business_purchasing"
VIEW_ORDER, CHANGE_ORDER, FOLLOW_ORDER = "view_bizorder", "change_bizorder", "follow_bizorder"
VIEW_SUPPLIER, CHANGE_SUPPLIER, SUPPLIER_ACCOUNT = "view_bizsupplier", "change_bizsupplier", "view_bizsupplieraccount"
MANAGE_SETTINGS = "manage_bizsettings"
PAY = "pay_bizpayment"

# 权限码 → (资源, 资源名称, 动作, 动作名称)
BUSINESS_PURCHASING_PERMISSIONS = {
    f"{APP}.{VIEW_ORDER}": (f"{APP}.bizorder", "业务采购订单和样品单", "view", "查看"),
    f"{APP}.{CHANGE_ORDER}": (f"{APP}.bizorder", "业务采购订单和样品单", "change", "新建、修改、申请付款"),
    f"{APP}.{FOLLOW_ORDER}": (f"{APP}.bizorder", "业务采购订单和样品单", "special", "选供应商、上传盖章合同，登记出货、发票、扣款，完成订单"),
    f"{APP}.{PAY}": (f"{APP}.bizpayment", "业务采购付款", "special", "登记付款和供应商退款"),
    f"{APP}.{VIEW_SUPPLIER}": (f"{APP}.bizsupplier", "业务采购供应商", "view", "查看"),
    f"{APP}.{CHANGE_SUPPLIER}": (f"{APP}.bizsupplier", "业务采购供应商", "change", "新建和修改"),
    f"{APP}.{SUPPLIER_ACCOUNT}": (f"{APP}.bizsupplier", "业务采购供应商", "special", "查看和修改收款账户"),
    f"{APP}.{MANAGE_SETTINGS}": (f"{APP}.bizsettings", "业务采购设置", "special", "维护购货单位和合同条款"),
}
# 能分“本人、所管团队、全部”的
OWN_SCOPED = {f"{APP}.{code}" for code in (VIEW_ORDER, CHANGE_ORDER, FOLLOW_ORDER)}
ORDER_ROLES = ("salesperson", "purchaser", "order_follower", "inspector")


def enabled():
    return bool(getattr(settings, "BUSINESS_PURCHASING_ENABLED", False))


class BusinessPurchasingEnabled(BasePermission):
    def has_permission(self, request, view):
        if not enabled():
            raise NotFound()
        return True


PAYER_STEP = 0  # 审批名单里的第 0 级是付款的人


def can(request, code):
    from apps.access_control.module_policy import has_permission
    # 设置里选了谁付款，谁就能登记付款，不用再去权限页开一遍
    return has_permission(request, f"{APP}.{code}") or (code == PAY and bool(PAYER_STEP in listed_steps(request)))


def listed_steps(request):
    """这个人在付款审批名单里管哪几级。"""
    from .models import BizApprover
    employee = getattr(request, "employee", None)
    if employee is None:
        return set()
    if not hasattr(request, "_biz_steps"):
        request._biz_steps = set(BizApprover.objects.filter(employee=employee).values_list("step", flat=True))
    return request._biz_steps


def require(request, code):
    if not can(request, code):
        raise PermissionDenied("当前账号没有执行此操作的权限。")


def _as_request(employee):
    """后台程序里没有请求，按这个人现在的授权重新判断；离职的、停用的返回 None。"""
    from types import SimpleNamespace
    user = employee.user
    if user is None or not user.is_active or employee.status != "ACTIVE" or employee.archived_at:
        return None
    return SimpleNamespace(user=user, employee=employee, method="GET", query_params={})


def employee_can(employee, code):
    request = _as_request(employee)
    return request is not None and can(request, code)


def employee_told(employee):
    """采购的消息能不能发给他、他点不点得开：能看订单的，或者在付款审批名单里的。"""
    request = _as_request(employee)
    return request is not None and (can(request, VIEW_ORDER) or bool(listed_steps(request)))


def employee_sees_supplier(employee):
    request = _as_request(employee)
    return request is not None and sees_supplier(request)


def sees_all(request, code):
    from apps.access_control import module_policy, sales_policy
    if not module_policy.enabled():
        return request.user.is_superuser
    access = sales_policy.access_for(request)
    if not access["active"]:
        return False
    # 只有明确给了“全部”才看全部；直接挂在账号上、没写范围的权限按“本人”算
    return access["is_superuser"] or "ALL" in access["actions"].get(f"{APP}.{code}", {}).get("scopes", [])


def _scopes(request, code):
    from apps.access_control import sales_policy
    return sales_policy.access_for(request)["actions"].get(f"{APP}.{code}", {}).get("scopes", [])


def view_scope(request):
    """看得到哪些订单：全部、本团队、自己的。"""
    if sees_all(request, VIEW_ORDER):
        return "ALL"
    return "TEAM" if "TEAM" in _scopes(request, VIEW_ORDER) or leads_team(request) else "OWN"


def _owned_by(people):
    """单子算谁的：看业务是谁；业务没填的看谁建的。"""
    return Q(salesperson__in=people) | Q(salesperson__isnull=True, created_by__in=people)


def _team_members(employee):
    """团队在“权限 → 销售团队”里分，这里只是照着用。"""
    from apps.access_control.models import SalesTeamMembership
    return SalesTeamMembership.objects.filter(team__manager=employee, team__is_active=True).values("employee_id")


def leads_team(request):
    if not hasattr(request, "_biz_leads_team"):
        from apps.access_control.models import SalesTeam
        request._biz_leads_team = SalesTeam.objects.filter(manager=request.employee, is_active=True).exists()
    return request._biz_leads_team


def reviewers_for(order):
    """盖章合同谁来审：业务员那个团队的客户经理；没分团队的，用设置里选的人。"""
    from apps.access_control.models import SalesTeam
    from .models import BizReviewer
    owner = order.salesperson_id or order.created_by_id
    teams = SalesTeam.objects.filter(is_active=True).select_related("manager")
    team = owner and (teams.filter(manager=owner).first() or teams.filter(memberships__employee=owner).first())
    if team:
        return [team.manager]
    return [row.employee for row in BizReviewer.objects.select_related("employee").order_by("created_at")]


def _without_team():
    from apps.access_control.models import SalesTeam, SalesTeamMembership
    members = SalesTeamMembership.objects.filter(team__is_active=True).values("employee_id")
    managers = SalesTeam.objects.filter(is_active=True).values("manager_id")
    return ~(_owned_by(members) | _owned_by(managers))


def _visible(request, code, roles):
    """自己经手的；给了“所管团队”的加上团队的；审合同的人，要审的那些也得看得到。"""
    found = Q(created_by=request.employee)
    for role in roles:
        found |= Q(**{role: request.employee})
    if "TEAM" in _scopes(request, code) or (code == VIEW_ORDER and leads_team(request)):
        found |= _owned_by(_team_members(request.employee))
    return found


def visible_orders(request, code=VIEW_ORDER):
    from .models import BizOrder, BizPayment, BizReviewer
    if not can(request, code):
        return BizOrder.objects.none()
    if code == PAY or sees_all(request, code):  # 财务登记的是全公司的付款，没有“自己的”
        return BizOrder.objects.all()
    found = _visible(request, code, ORDER_ROLES)
    if code == VIEW_ORDER and BizReviewer.objects.filter(employee=request.employee).exists():
        found |= _without_team()
    if code == VIEW_ORDER and listed_steps(request):  # 批款、付款的人要对着合同看
        found |= Q(pk__in=BizPayment.objects.filter(order__isnull=False).values("order_id"))
    return BizOrder.objects.filter(found)


def visible_samples(request, code=VIEW_ORDER):
    from .models import BizSample
    if not can(request, code):
        return BizSample.objects.none()
    if sees_all(request, code):
        return BizSample.objects.all()
    return BizSample.objects.filter(_visible(request, code, ("salesperson", "purchaser")))


def sees_supplier(request):
    """供应商是哪家，业务员不能看（用户定的）。看得到的：客户经理、采购、财务，和名单里审合同、批付款的人。"""
    from .models import BizReviewer
    if not hasattr(request, "_biz_sees_supplier"):
        request._biz_sees_supplier = (can(request, VIEW_SUPPLIER) or can(request, PAY) or leads_team(request) or is_approver(request)
                                      or BizReviewer.objects.filter(employee=request.employee).exists())
    return request._biz_sees_supplier


def is_approver(request):
    """审批不是权限，是设置里的名单；超级管理员也能批。"""
    return request.user.is_superuser or bool(listed_steps(request) - {PAYER_STEP})
