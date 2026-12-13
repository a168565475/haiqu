"""日报凭据只向员工本人交付一次。数据库留摘要，短期待领密文由 Redis 到期自动清理。"""
from datetime import timedelta
from types import SimpleNamespace

from django.core.cache import caches
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.access_control.selectors import current_assignments
from apps.core.audit import write_audit_log
from apps.core.auth import active_employee_for
from apps.organizations.models import Employee
from apps.wecom.credentials import decrypt_secret, encrypt_secret
from apps.wecom.services import require_etag

from .models import AssistantToken


DELIVERY_TTL = timedelta(hours=72)


def delivery_key(token):
    return salted_hmac("muse.journal.delivery", f"{token.pk}:{token.digest}", algorithm="sha256").hexdigest()


def authorized_role(employee):
    if not employee or not employee.user_id or not active_employee_for(employee.user):
        return None
    assignment = current_assignments(employee).select_related("role_profile").filter(
        role_profile__role_code="GENERAL_MANAGER").first()
    if assignment and has_permission(SimpleNamespace(user=employee.user, employee=employee),
                                     "wecom.view_workjournal"):
        return assignment.role_profile
    return None


def delivery_audit(action, employee, *, claimed=False):
    write_audit_log(actor_employee=employee if claimed else None, object_type="MUSE_JOURNAL_TOKEN",
                    object_id=employee.pk, action=action)


@sensitive_variables()
@transaction.atomic
def manage_journal_token(employee_code, action):
    employee = Employee.objects.select_for_update().filter(employee_code=employee_code).first()
    if not employee:
        raise CommandError("没有找到指定员工。")
    tokens = AssistantToken.objects.select_for_update().filter(employee=employee, purpose=AssistantToken.JOURNAL)
    existing = tokens.filter(revoked_at=None).first()
    cache = caches["configuration"]
    if action == "revoke":
        if not existing:
            return "没有有效的工作日报凭据。"
        existing.revoked_at = timezone.now()
        existing.save(update_fields=["revoked_at"])
        delivery_audit("REVOKED", employee)
        key = delivery_key(existing)
        transaction.on_commit(lambda: cache.delete(key), robust=True)
        return "已吊销工作日报凭据。"
    if action != "issue" or existing:
        raise CommandError("已有有效的工作日报凭据，禁止覆盖。")
    role = authorized_role(employee)
    if not role:
        raise CommandError("需要在职、账号有效且拥有查看工作日志权限的总经理。")
    secret = AssistantToken.issue(employee, role, purpose=AssistantToken.JOURNAL)
    token = tokens.get()
    if not cache.add(delivery_key(token), encrypt_secret(secret), timeout=int(DELIVERY_TTL.total_seconds())):
        raise CommandError("待领取凭据保存失败。")
    delivery_audit("ISSUED", employee)
    return "已签发，仅限员工本人在 72 小时内登录 ERP 领取一次。"


@sensitive_variables()
@transaction.atomic
def receive_journal_token(request):
    employee = active_employee_for(request.user)
    ctx = getattr(request, "_identity_context", None)
    if request.session.get("_account_switch") or (ctx and (ctx.control or {}).get("active")):
        raise PermissionDenied("请用本人账号直接登录 ERP，切换身份时无法领取。")
    role = authorized_role(employee)
    if not role:
        raise PermissionDenied("请用已获授权的总经理本人账号登录 ERP。")
    token = AssistantToken.objects.select_for_update().filter(
        employee=employee, role=role, purpose=AssistantToken.JOURNAL, revoked_at=None).first()
    unavailable = NotFound("没有待领取的凭据，可能已领取、已到期或已吊销。")
    if token is None or timezone.now() >= token.issued_at + DELIVERY_TTL:
        raise unavailable
    key = delivery_key(token)
    version = f'"{key}"'
    cache = caches["configuration"]
    if request.method == "GET":
        if not cache.has_key(key):
            raise unavailable
        return version, token.issued_at + DELIVERY_TTL
    require_etag(request.headers.get("If-Match"), version)
    encrypted = cache.get(key)
    if not encrypted:
        raise unavailable
    secret = decrypt_secret(encrypted)
    if not constant_time_compare(token.digest, AssistantToken.hash_secret(secret, token.purpose)):
        raise unavailable
    delivery_audit("CLAIMED", employee, claimed=True)
    if not cache.delete(key):
        raise unavailable
    return secret
