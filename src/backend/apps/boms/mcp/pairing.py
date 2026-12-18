"""WorkBuddy 专属包首次配对。只登记本机生成的 BOM 凭据摘要，不向客户端返回密钥。"""
from datetime import timedelta
from hashlib import sha256
import logging
import re
import secrets
from types import SimpleNamespace

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.views import APIView

from apps.access_control.selectors import current_assignments
from apps.assistant_api.models import AssistantToken
from apps.assistant_api.views import AssistantThrottle
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee
from apps.wecom.middleware import WeComExceptionReporterFilter

from ..import_policy import require_import_access
from ..models import BomPairingInvitation
from .identity import PURPOSE, require_access

LIFETIME = timedelta(hours=24)
logger = logging.getLogger(__name__)
DENIED = "专属包已失效、已用过或当前无权接入，请联系 ERP 管理员。"


def _digest(code):
    return sha256(("workbuddy:pair:" + code).encode("ascii")).hexdigest()


def _pending(employee):
    return BomPairingInvitation.objects.filter(employee=employee, used_at=None, revoked_at=None)


def _lock_employee(employee, role_id):
    # 与移出名单、员工手动领证保持相同锁顺序。
    require_import_access(employee, lock=True)
    current = Employee.objects.select_for_update(of=("self",)).select_related("user").filter(
        pk=employee.pk, user__is_active=True, status="ACTIVE", archived_at=None,
    ).first()
    if not current or not current_assignments(current).filter(role_profile_id=role_id).exists():
        raise PermissionDenied(DENIED)
    require_access(SimpleNamespace(employee=current, user=current.user))
    if AssistantToken.objects.filter(employee=current, purpose=PURPOSE, revoked_at=None).exists():
        raise PermissionDenied("已有有效 BOM 连接，不能用专属包覆盖。")
    return current


def _audit(invite, action):
    # 运维签发不能记为员工本人操作。配对端不接收自报员工信息。
    write_audit_log(
        object_type="BOM_IMPORT_PAIRING", object_id=invite.pk, action=action,
        after_data={"employee_id": str(invite.employee_id), "role_id": str(invite.role_id),
                    "expires_at": invite.expires_at},
    )


@transaction.atomic
def revoke_invitation(employee):
    employee = Employee.objects.select_for_update().get(pk=employee.pk)
    invitation = _pending(employee).select_for_update().first()
    if not invitation:
        return False
    invitation.revoked_at = timezone.now()
    invitation.save(update_fields=["revoked_at", "updated_at"])
    _audit(invitation, "REVOKE")
    return True


@sensitive_variables()
@transaction.atomic
def issue_invitation(employee, role, *, replace=True):
    current = _lock_employee(employee, role.pk)
    if not replace and _pending(current).filter(expires_at__gt=timezone.now()).exists():
        raise Conflict("已有待配对邀请，核对后用 --replace 明确换发。")
    revoke_invitation(current)
    code = secrets.token_urlsafe(48)
    invitation = BomPairingInvitation.objects.create(
        employee=current, user=current.user, role=role, digest=_digest(code),
        expires_at=timezone.now() + LIFETIME,
    )
    _audit(invitation, "ISSUE")
    return code


@sensitive_variables()
@transaction.atomic
def redeem(invitation, device_digest):
    # 先按摘要筛除无效请求，不让错误邀请占用全站名单锁。锁后重新验证。
    match = BomPairingInvitation.objects.select_related("employee").filter(
        digest=_digest(invitation), used_at=None, revoked_at=None, expires_at__gt=timezone.now(),
    ).first()
    if not match:
        raise PermissionDenied(DENIED)
    employee = _lock_employee(match.employee, match.role_id)
    current = _pending(employee).select_for_update().filter(
        pk=match.pk, user_id=employee.user_id, expires_at__gt=timezone.now(),
    ).first()
    if not current or AssistantToken.objects.filter(digest=device_digest).exists():
        raise PermissionDenied(DENIED)
    now = timezone.now()
    AssistantToken.objects.update_or_create(
        employee=employee, purpose=PURPOSE,
        defaults={"role_id": current.role_id, "can_act": True, "digest": device_digest,
                  "issued_at": now, "revoked_at": None},
    )
    current.used_at = now
    current.save(update_fields=["used_at", "updated_at"])
    _audit(current, "PAIR")


class PairSerializer(serializers.Serializer):
    invitation = serializers.CharField(trim_whitespace=False, max_length=64)
    device_digest = serializers.CharField(trim_whitespace=False, max_length=64)

    def validate(self, attrs):
        if (set(self.initial_data) != set(self.fields)
                or not all(isinstance(v, str) for v in self.initial_data.values())
                or not re.fullmatch(r"[A-Za-z0-9_-]{64}", attrs["invitation"])
                or not re.fullmatch(r"[a-f0-9]{64}", attrs["device_digest"])):
            raise serializers.ValidationError("请使用专属安装包配对。")
        return attrs


class PairThrottle(AssistantThrottle):
    def get_cache_key(self, request, view):
        return f"bom_pair:ip:{request.META.get('REMOTE_ADDR', 'unknown')}"


@extend_schema(exclude=True)
class BomPairingView(APIView):
    authentication_classes = ()
    permission_classes = ()
    parser_classes = (JSONParser,)
    renderer_classes = (JSONRenderer,)
    throttle_classes = (PairThrottle,)
    http_method_names = ("post",)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response

    def handle_exception(self, exc):
        # 不回传 JSON 解析异常、凭据、员工状态或数据库错误。
        status = exc.status_code if isinstance(exc, APIException) else 500
        if isinstance(exc, IntegrityError):
            status = 409
        if status >= 500:
            logger.error("WorkBuddy pairing failed, error=%s request_id=%s",
                         type(exc).__name__, getattr(self.request, "request_id", None))
        return JsonResponse({"detail": DENIED}, status=status)

    @sensitive_variables()
    def post(self, request):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        request._request.sensitive_post_parameters = "__ALL__"
        if (request.query_params or "Origin" in request.headers or "Authorization" in request.headers
                or not 0 < int(request.META.get("CONTENT_LENGTH") or 0) <= 1024):
            return JsonResponse({"detail": DENIED}, status=400)
        data = PairSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        redeem(**data.validated_data)
        return JsonResponse({"paired": True})
