"""工价两级审批：厂长批准以后，再由指定的一位总经理批准才生效。超级管理员两级都能批。"""
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from .models import WAITING_SCHEME_STATUSES, WageFinalApprover, WageSchemeStatus, approval_storage_available

APPROVE = "workshop_reporting.approve_wagescheme"


def final_approver():
    """没有指定时返回 None，厂长批准就生效。"""
    if not approval_storage_available():
        return None
    row = WageFinalApprover.objects.select_related("employee").first()
    return row.employee if row else None


def _approver_for(request):
    if not hasattr(request, "_wage_final_approver"):
        request._wage_final_approver = final_approver()
    return request._wage_final_approver


def _is_superuser(employee):
    user = getattr(employee, "user", None)
    return bool(user and user.is_active and user.is_superuser)


def deciding_statuses(request):
    """这个人现在能批、能退回的是哪些状态。"""
    from apps.access_control.module_policy import has_permission
    if _is_superuser(request.employee):
        return set(WAITING_SCHEME_STATUSES)
    approver = _approver_for(request)
    if approver is not None and approver.pk == request.employee.pk:
        return {WageSchemeStatus.PENDING_FINAL}
    if not has_permission(request, APPROVE):
        return set()
    # 取消指定以后，停在第二级的方案由原来的审批人办完。
    return {WageSchemeStatus.PENDING_APPROVAL} | (set() if approver else {WageSchemeStatus.PENDING_FINAL})


def can_decide(request, scheme):
    from .selectors import allowed_workshop_ids
    if scheme.status not in deciding_statuses(request):
        return False
    workshops = allowed_workshop_ids(request, permission=APPROVE)
    return workshops is None or scheme.workshop_id in workshops


def waiting_for(request):
    """“等我审批”：指定的总经理只列厂长批过的，还没轮到的不提醒。"""
    approver = _approver_for(request)
    if approver is not None and approver.pk == request.employee.pk:
        return Q(status=WageSchemeStatus.PENDING_FINAL)
    return Q(status__in=deciding_statuses(request))


def require_turn(scheme, actor, approver):
    """第二级由指定的那一位批，他不抢在厂长前面；超级管理员不受限制，但也是一级一级批。"""
    if approver is None or _is_superuser(actor):
        return
    if scheme.status == WageSchemeStatus.PENDING_FINAL and actor.pk != approver.pk:
        raise PermissionDenied(f"厂长已经批准，这一步只能由{approver.display_name}办理。")
    if scheme.status == WageSchemeStatus.PENDING_APPROVAL and actor.pk == approver.pk:
        raise PermissionDenied("请等厂长先批准，再由你批准。")
