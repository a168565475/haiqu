"""测试与正式日报连接独立。每次只锁定目标用途的绑定和对应授权记录。"""
import base64
import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.access_control.selectors import current_assignments
from apps.core.api.concurrency import etag_for_instance
from apps.core.audit import write_audit_log
from apps.core.auth import active_employee_for
from apps.wecom.services import require_etag

from .journal_delivery import authorized_role
from .models import MuseJournalBinding, MuseJournalGrant
from .oauth_serializers import ISSUER, JOURNAL_PATH, MUSE_CALLBACK, SCOPE


LINK_TTL = timedelta(hours=24)
PREAUTH_PREFIX = "mgr1:"


def bindings(*, lock=False):
    rows = MuseJournalBinding.objects.select_related("test_employee__user", "manager_employee__user", "grant")
    return rows.select_for_update(of=("self",)) if lock else rows


def binding_role(binding):
    employee = binding.employee
    if not employee or not binding.user_id or employee.user_id != binding.user_id:
        return None
    if not binding.testing:
        if is_preauthorized(binding) and not _can_manage(binding, binding.test_employee):
            return None
        return authorized_role(employee)
    # 仅限预先登记的本人管理员账号。不得根据 OAuth 参数、姓名或当前浏览器身份放开测试。
    if not (active_employee_for(employee.user) and employee.user.is_staff and employee.user.is_superuser):
        return None
    assignment = current_assignments(employee).select_related("role_profile").order_by("pk").first()
    return assignment.role_profile if assignment else None


def is_preauthorized(binding):
    return not binding.testing and (binding.invite_digest or "").startswith(PREAUTH_PREFIX)


@sensitive_variables()
def _preauthorized_digest(binding, digest):
    # 只在管理员明确预批时使用此格式。绑定人与审批人变化后，原邀请不能转给新账号。
    subject = (binding.pk, binding.manager_employee_id, binding.manager_user_id,
               binding.test_employee_id, binding.test_user_id, digest)
    value = hashlib.sha256(":".join(map(str, subject)).encode("ascii")).digest()
    return PREAUTH_PREFIX + base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _can_manage(binding, actor):
    return (actor and actor.pk == binding.test_employee_id and actor.user_id == binding.test_user_id
            and actor.user_id and active_employee_for(actor.user) and actor.user.is_staff and actor.user.is_superuser)


@sensitive_variables()
def open_invitation(digest, *, lock=False):
    if not digest or len(digest) != 64:
        return None
    candidates = bindings(lock=lock).filter(
        revoked_at=None,
        grant__consumed_at=None, grant__token_digest=None, grant__revoked_at=None,
    )
    binding = candidates.filter(invite_digest=digest).first()
    if not binding:
        binding = candidates.filter(testing=False, invite_digest__startswith=PREAUTH_PREFIX).first()
        if not binding or not secrets.compare_digest(binding.invite_digest, _preauthorized_digest(binding, digest)):
            return None
    # 等待行锁也计入有效期。
    if binding and binding.expires_at > timezone.now():
        return binding
    return None


def binding_audit(binding, action, actor):
    write_audit_log(
        actor_employee=actor, object_type="MUSE_JOURNAL_BINDING", object_id=binding.pk, action=action,
        after_data={"employee_id": binding.employee.pk if binding.employee else None, "testing": binding.testing},
    )


def grant_audit(grant, action, *, actor=None):
    write_audit_log(actor_employee=actor or grant.employee, object_type="MUSE_JOURNAL_OAUTH",
                    object_id=grant.pk, action=action, context_type="EMPLOYEE", context_id=grant.employee_id)


def _revoke_grant(grant, actor):
    grant.revoked_at = timezone.now()
    grant.token_digest = grant.code_digest = None
    grant.save(update_fields=["revoked_at", "token_digest", "code_digest"])
    grant_audit(grant, "REVOKED", actor=actor)


def replace_pending_code(binding, grant):
    # 调用方已锁定绑定。重试只替换上一枚未换证的授权码，保留原链接及其到期时间。
    if binding.grant_id:
        previous = MuseJournalGrant.objects.select_for_update().get(
            pk=binding.grant_id, consumed_at=None, token_digest=None, revoked_at=None,
        )
        _revoke_grant(previous, binding.test_employee if is_preauthorized(binding) else binding.employee)
    binding.grant = grant
    binding.save(update_fields=["grant", "updated_at"])


def _close(binding, actor):
    if binding.grant_id:
        grant = MuseJournalGrant.objects.select_for_update().get(pk=binding.grant_id)
        if grant.revoked_at is None:
            _revoke_grant(grant, actor)
    binding.revoked_at = timezone.now()
    binding.invite_digest = None
    binding.grant = None
    binding_audit(binding, "REVOKED", actor)


@transaction.atomic
def revoke_grant(grant_id):
    # 原运维命令仍能单独吊销。已连接时同时关闭后台显示的入口。
    binding = bindings(lock=True).filter(grant_id=grant_id).first()
    if binding:
        _close(binding, None)
        binding.save()
        return True
    grant = MuseJournalGrant.objects.select_for_update().filter(pk=grant_id, revoked_at=None).first()
    if not grant:
        return False
    _revoke_grant(grant, None)
    return True


@sensitive_variables()
def invite_digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


@sensitive_variables()
def connector_setup(url, *, preauthorized=False):
    approval = "管理员已预授权，请直接发起连接，ERP 会自动返回 Muse，无需再点允许。" if preauthorized else ""
    first_read = ("连接后立即按北京时间读取今天和昨天的日报，只向我本人报告两天已交人数及数据时间，旧数据标明。"
                  if preauthorized else "先只报告连接是否成功，不启动推送。")
    return (
        "请配置「HiTree 工作日报」Muse 自定义连接器，使用 OAuth 2.0 授权码、公开客户端、PKCE S256、"
        f"客户端认证 none，范围仅 {SCOPE}。{approval}\n"
        f"授权地址 {url}\n"
        "授权地址必须原样保留 t 参数，用 & 追加标准 OAuth 参数。不要用自动发现结果覆盖此地址。\n"
        f"动态注册 {ISSUER}/oauth/register\n换证 {ISSUER}/oauth/token\n固定回调 {MUSE_CALLBACK}\n"
        f"仅可调用 GET {ISSUER}{JOURNAL_PATH}?date=YYYY-MM-DD。"
        "请发起授权，将访问凭据自动存入 Muse 安全设置。禁止回显或转发链接、授权码、凭据和日报内容。"
        f"{first_read}"
    )


@transaction.atomic
def change_binding(*, actor, version, action, testing, digest=None):
    generating = action in {"generate", "preauthorize"}
    if (type(testing) is not bool or (not generating and action != "revoke")
            or (action == "preauthorize" and testing) or (generating and not digest)):
        raise ValueError("缺少有效的生成或吊销指令。")
    binding = bindings(lock=True).filter(testing=testing).first()
    if not binding:
        raise NotFound("尚未配置工作日报授权人选。")
    if not _can_manage(binding, actor):
        raise PermissionDenied("仅限已指定的管理员本人操作。")
    require_etag(version, etag_for_instance(binding))
    if generating and not binding_role(binding):
        raise PermissionDenied("绑定账号、在职状态、岗位或工作日志权限已变化，请先核对。")
    if action == "revoke" and (binding.revoked_at or not binding.generated_at):
        raise NotFound("当前没有可吊销的授权。")
    if binding.generated_at and not binding.revoked_at:
        _close(binding, actor)
    if generating:
        preauthorized = action == "preauthorize"
        binding.generated_at = timezone.now()
        binding.expires_at = binding.generated_at + LINK_TTL
        binding.invite_digest = _preauthorized_digest(binding, digest) if preauthorized else digest
        binding.revoked_at = None
        binding_audit(binding, "PREAUTHORIZED" if preauthorized else "GENERATED", actor)
    binding.save()
    return binding


@sensitive_variables()
def manage_binding(actor, version, params):
    testing = params["target"] == "test"
    if params["action"] == "revoke":
        change_binding(actor=actor, version=version, action="revoke", testing=testing)
        return {}
    value = secrets.token_urlsafe(32)
    binding = change_binding(actor=actor, version=version, action=params["action"],
                             testing=testing, digest=invite_digest(value))
    url = f"{ISSUER}/oauth/authorize?t={value}"
    return {"url": url, "setup": connector_setup(url, preauthorized=is_preauthorized(binding)),
            "expires_at": binding.expires_at,
            "employee": binding.employee.display_name, "testing": binding.testing}
