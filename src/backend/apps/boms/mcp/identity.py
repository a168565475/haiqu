"""手动领取和 WorkBuddy 配对均使用同一套员工、任职和 BOM 权限校验。"""
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from apps.access_control import module_policy
from apps.access_control.models import RoleSuperuserState
from apps.access_control.selectors import current_assignments
from apps.access_control.superuser_services import configured, eligible_for_superuser_role
from apps.assistant_api.models import AssistantToken
from apps.audit.models import AuditLog
from apps.core.api.exceptions import Conflict
from apps.wecom.selectors import waiting_for_role

from ..import_policy import require_import_access
from ..models import BomPairingInvitation

PURPOSE = AssistantToken.BOM_IMPORT
INVALID = "BOM 导入令牌或员工任职已失效，请本人登录 ERP 核对。"


def require_access(request, *extra):
    require_import_access(request.employee)
    if waiting_for_role(request.user):
        raise PermissionDenied("当前员工正在等待分配角色。")
    user = request.user
    if (user.is_superuser and user.username != "admin"
            and RoleSuperuserState.objects.filter(user=user, original_is_superuser=False).exists()
            and not (configured() and eligible_for_superuser_role(user))):
        raise PermissionDenied("当前管理员任职已失效，请在 ERP 核对本人权限。")
    permissions = ("boms.add_bom", "production_tasks.view_productiontask", *extra)
    if not all(module_policy.has_permission(request, p) for p in permissions):
        raise PermissionDenied("当前员工没有本次 BOM 导入所需的 ERP 权限。")


class BomBearerAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return "Bearer"

    @sensitive_variables()
    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != b"bearer" or len(parts[1]) != 64 or not parts[1].isascii():
            raise AuthenticationFailed(INVALID)
        token = AssistantToken.objects.select_related("employee__user").filter(
            purpose=PURPOSE, can_act=True, revoked_at=None,
            digest=AssistantToken.hash_secret(parts[1].decode("ascii"), PURPOSE),
            employee__status="ACTIVE", employee__archived_at=None, employee__user__is_active=True,
        ).first()
        if token is None or not current_assignments(token.employee).filter(role_profile_id=token.role_id).exists():
            raise AuthenticationFailed(INVALID)
        request.employee = token.employee
        return token.employee.user, token


def lock_valid_token(request):
    policy = require_import_access(request.employee, lock=True)
    token = request.auth
    if not AssistantToken.objects.select_for_update().filter(
        pk=token.pk, digest=token.digest, purpose=PURPOSE, employee=request.employee, revoked_at=None, can_act=True,
    ).exists() or not current_assignments(request.employee).filter(role_profile_id=token.role_id).exists():
        raise AuthenticationFailed(INVALID)
    return policy


def token_state(employee):
    token = AssistantToken.objects.filter(employee=employee, purpose=PURPOSE).only("issued_at", "revoked_at").first()
    if not token:
        return {"active": False, "revision": "new"}
    return {"active": not token.revoked_at, "revision": (token.revoked_at or token.issued_at).isoformat()}


@sensitive_variables()
@transaction.atomic
def manage_token(request, *, revoke=False, role_id=None):
    employee = request.employee
    if not revoke:
        require_import_access(employee, lock=True)
    employee.__class__.objects.select_for_update().get(pk=employee.pk)
    if request.POST.get("revision") != token_state(employee)["revision"]:
        raise Conflict("令牌状态已更新，本次未作修改。请核对当前状态后再操作。")
    if revoke:
        AssistantToken.objects.filter(employee=employee, purpose=PURPOSE, revoked_at=None).update(revoked_at=timezone.now())
        secret = None
    else:
        require_access(request)
        assignment = next((a for a in current_assignments(employee).select_related("role_profile")
                           if str(a.role_profile_id) == role_id), None)
        if not assignment:
            raise PermissionDenied("请选择本人的有效任职。")
        secret = AssistantToken.issue(employee, assignment.role_profile, purpose=PURPOSE, can_act=True)
    # 员工主动领取或撤销后，不允许旧安装包恢复连接。
    BomPairingInvitation.objects.filter(employee=employee, used_at=None, revoked_at=None).update(revoked_at=timezone.now())
    AuditLog.objects.create(
        actor_employee=employee, actor_employee_code_snapshot=employee.employee_code,
        actor_name_snapshot=employee.display_name, object_type="BOM_IMPORT_TOKEN", object_id=employee.pk,
        action="REVOKE" if revoke else "ISSUE", occurred_at=timezone.now(), request_id=getattr(request, "request_id", None),
    )
    return secret
