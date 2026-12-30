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
OWN_SCOPED = {f"{APP}.{code}" for code in (VIEW_ORDER, CHANGE_ORDER, FOLLOW_ORDER)}
ORDER_ROLES = ("salesperson", "purchaser", "order_follower", "inspector")


def enabled():
    return bool(getattr(settings, "BUSINESS_PURCHASING_ENABLED", False))


class BusinessPurchasingEnabled(BasePermission):
    def has_permission(self, request, view):
        if not enabled():
            raise NotFound()
        return True


def can(request, code):
    from apps.access_control.module_policy import has_permission
    return has_permission(request, f"{APP}.{code}")


def require(request, code):
    if not can(request, code):
        raise PermissionDenied("当前账号没有执行此操作的权限。")


def employee_can(employee, code):
    """后台程序里没有请求，按这个人现在的授权重新判断。"""
    from types import SimpleNamespace
    user = employee.user
    if user is None or not user.is_active or employee.status != "ACTIVE" or employee.archived_at:
        return False
    return can(SimpleNamespace(user=user, employee=employee, method="GET", query_params={}), code)


def sees_all(request, code):
    from apps.access_control import module_policy, sales_policy
    if not module_policy.enabled():
        return request.user.is_superuser
    access = sales_policy.access_for(request)
    if not access["active"]:
        return False
    # 只有明确给了“全部”才看全部；直接挂在账号上、没写范围的权限按“本人”算
    return access["is_superuser"] or "ALL" in access["actions"].get(f"{APP}.{code}", {}).get("scopes", [])


def visible_orders(request, code=VIEW_ORDER):
    from .models import BizOrder
    if not can(request, code):
        return BizOrder.objects.none()
    if code == PAY:  # 财务登记的是全公司的付款，没有“自己的”
        return BizOrder.objects.all()
    if sees_all(request, code) or (code == VIEW_ORDER and is_reviewer(request)):  # 审合同的人每张都要看得到
        return BizOrder.objects.all()
    own = Q(created_by=request.employee)
    for role in ORDER_ROLES:
        own |= Q(**{role: request.employee})
    return BizOrder.objects.filter(own)


def visible_samples(request, code=VIEW_ORDER):
    from .models import BizSample
    if not can(request, code):
        return BizSample.objects.none()
    if sees_all(request, code):
        return BizSample.objects.all()
    me = request.employee
    return BizSample.objects.filter(Q(created_by=me) | Q(salesperson=me) | Q(purchaser=me))


def is_reviewer(request):
    """谁审盖章合同，也是设置里的名单。"""
    from .models import BizReviewer
    if not hasattr(request, "_biz_reviewer"):
        request._biz_reviewer = request.user.is_superuser or BizReviewer.objects.filter(employee=request.employee).exists()
    return request._biz_reviewer


def is_approver(request):
    """审批不是权限，是设置里的名单；超级管理员也能批。"""
    from .models import BizApprover
    if not hasattr(request, "_biz_approver"):
        request._biz_approver = request.user.is_superuser or BizApprover.objects.filter(employee=request.employee).exists()
    return request._biz_approver
