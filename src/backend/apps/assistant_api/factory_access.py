"""厂长 MCP 的一次性配对和连接状态。日报、BOM 及旧厂长密钥都不能用于配对。"""
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.cache import caches
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.debug import sensitive_variables
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from apps.access_control.selectors import current_assignments
from apps.core.audit import write_audit_log
from .models import AssistantToken, FactoryMcpReader

PURPOSE = AssistantToken.FACTORY
INVITATION_LIFETIME = timedelta(hours=24)
INVALID = '厂长 MCP 连接无效或已失效。'
PAIR_ERROR = '这份接入指令已失效、已使用或任职已变化。'


def fingerprint(secret, *, invitation=False):
    # 原厂长摘要是 64 个十六进制字符。分域后旧凭据无法匹配配对码或连接。
    tag = 'invite' if invitation else 'access'
    return ('i' if invitation else 'm') + AssistantToken.hash_secret(secret, 'factory_mcp.' + tag)[:63]


def identity_digest(fingerprint_value, user_id):
    # 查询前缀定位候选行，另一半同时绑定预设账号，换绑账号后旧连接立即失效。
    return fingerprint_value[:33] + AssistantToken.hash_secret(fingerprint_value, str(user_id))[:31]


def active_binding(row):
    employee = row.employee
    return (not row.revoked_at and not employee.archived_at and employee.status == 'ACTIVE'
            and employee.user_id and employee.user.is_active
            and (not isinstance(row, FactoryMcpReader) or row.role.role_code == 'FACTORY_MANAGER')
            and current_assignments(employee).filter(role_profile_id=row.role_id).exists())


def find_binding(digest, *, lock=False):
    for rows in (AssistantToken.objects.filter(purpose=PURPOSE), FactoryMcpReader.objects.all()):
        if lock:
            rows = rows.select_for_update(of=('self',))
        row = (rows.select_related('employee__user', 'role')
               .filter(digest__startswith=digest[:33], revoked_at=None).first())
        if row:
            return row
    return None


def save_binding(employee, role, digest, can_act):
    row, _ = AssistantToken.objects.update_or_create(employee=employee, purpose=PURPOSE, defaults={
        'role': role, 'digest': identity_digest(digest, employee.user_id), 'can_act': can_act, 'revoked_at': None, 'issued_at': timezone.now(),
    })
    return row


@sensitive_variables()
@transaction.atomic
def invite(employee, role, *, can_act, reader=False):
    code = secrets.token_urlsafe(32)
    digest = fingerprint(code, invitation=True)
    if reader:
        if can_act or role.role_code != 'FACTORY_MANAGER':
            raise PermissionDenied(PAIR_ERROR)
        row, _ = FactoryMcpReader.objects.update_or_create(employee=employee, defaults={
            'role': role, 'digest': identity_digest(digest, employee.user_id),
            'revoked_at': None, 'issued_at': timezone.now(),
        })
    else:
        row = save_binding(employee, role, digest, can_act)
    if not active_binding(row):
        raise PermissionDenied(PAIR_ERROR)
    write_audit_log(object_type='FACTORY_MCP', object_id=employee.pk, action='INVITED',
                    after_data={'role': role.role_code, 'can_act': can_act, 'reader': reader})
    return code


@dataclass(frozen=True)
class PendingConnection:
    digest: str

    @property
    def key(self):
        return 'factory-mcp:pair:' + self.digest


@sensitive_variables()
def pending_connection():
    secret = secrets.token_urlsafe(48)
    pending = PendingConnection(fingerprint(secret))
    caches['configuration'].set(pending.key, True, timeout=900)
    return secret


@sensitive_variables()
@transaction.atomic
def pair(request, code):
    pending = request.auth
    invited = fingerprint(code, invitation=True)
    row = find_binding(invited, lock=True)
    if (not row or not active_binding(row) or timezone.now() >= row.issued_at + INVITATION_LIFETIME
            or not constant_time_compare(row.digest, identity_digest(invited, row.employee.user_id))):
        raise PermissionDenied(PAIR_ERROR)
    # 删除操作只会成功一次，拒绝同一个浏览器连接并发兑换两个不同员工。
    if not caches['configuration'].delete(pending.key):
        raise AuthenticationFailed(INVALID)
    row.digest = identity_digest(pending.digest, row.employee.user_id)
    row.issued_at = timezone.now()
    row.save(update_fields=['digest', 'issued_at'])
    request.employee, request.user, request.auth = row.employee, row.employee.user, row
    request.factory_connection = 'reader' if isinstance(row, FactoryMcpReader) else 'primary'
    write_audit_log(object_type='FACTORY_MCP', object_id=row.employee_id, actor_employee=row.employee,
                    action='CONNECTED', request=request,
                    after_data={'role': row.role.role_code, 'reader': isinstance(row, FactoryMcpReader)})
    return row


class FactoryMcpAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return f'Bearer resource_metadata="{settings.FACTORY_MCP_ORIGIN}/.well-known/oauth-protected-resource/mcp/factory"'

    @sensitive_variables()
    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != b'bearer' or len(parts[1]) != 64 or not parts[1].isascii():
            raise AuthenticationFailed(INVALID)
        digest = fingerprint(parts[1].decode('ascii'))
        row = find_binding(digest)
        if row and active_binding(row) and constant_time_compare(row.digest, identity_digest(digest, row.employee.user_id)):
            request.employee = row.employee
            request.factory_connection = 'reader' if isinstance(row, FactoryMcpReader) else 'primary'
            return row.employee.user, row
        pending = PendingConnection(digest)
        if not row and caches['configuration'].get(pending.key):
            return AnonymousUser(), pending
        raise AuthenticationFailed(INVALID)
