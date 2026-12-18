"""导入名单只收窄原 ERP 权限。设置变更、令牌签发和导入写入使用同一把行锁。"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.assistant_api.models import AssistantToken
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.core.auth import active_employee_for
from apps.organizations.models import Employee, EmployeeStatus

from .models import BomImportPolicy, BomPairingInvitation


def current_policy(*, lock=False):
    # 首次打开后台或查看旧单不能产生配置写入。UUID 在实例化时即有默认值。
    policies = BomImportPolicy.objects.select_for_update() if lock else BomImportPolicy.objects
    return policies.first() or BomImportPolicy(id=None)


def require_import_access(employee, *, lock=False):
    policy = current_policy(lock=lock)
    if not policy.pk or not policy.allowed_employees.filter(pk=employee.pk).exists():
        raise PermissionDenied("BOM 导入仅对试点员工开放。你不在当前名单中，请联系 ERP 管理员。")
    return policy


def import_confirmation_paused():
    return current_policy().draft_only


def is_import_draft(bom):
    return (bom.source_metadata or {}).get("import_plan_draft") is True


def require_manual_confirmation(bom, request, *, lock=False):
    if getattr(getattr(request, "auth", None), "purpose", None) == AssistantToken.BOM_IMPORT:
        raise PermissionDenied("导入令牌只能保存草稿，不能确认 BOM。")
    if is_import_draft(bom) and current_policy(lock=lock).draft_only:
        raise PermissionDenied("已暂停确认导入单。仍可保存草稿，请联系 ERP 管理员。")


def _snapshot(policy, employee_ids):
    return {
        "allowed_employee_ids": sorted(str(pk) for pk in employee_ids),
        "draft_only": policy.draft_only,
        "ai_create_enabled": policy.ai_create_enabled,
    }


@transaction.atomic
def save_policy(request, *, employee_ids, draft_only, ai_create_enabled, revision):
    # 首次同时保存时由单例唯一约束串行，后到的旧页面同样要刷新。
    policy, created = BomImportPolicy.objects.select_for_update().get_or_create(singleton=True)
    if revision != ("new" if created else policy.revision):
        raise Conflict("BOM 导入设置已被其他人修改，请刷新后重新核对。")
    valid_ids = set(Employee.objects.filter(
        pk__in=employee_ids, status=EmployeeStatus.ACTIVE, archived_at=None, user__is_active=True,
    ).values_list("pk", flat=True))
    if valid_ids != employee_ids:
        raise ValidationError("名单中有员工已经停用，请刷新后重新核对。")
    previous = set(policy.allowed_employees.values_list("pk", flat=True))
    before = _snapshot(policy, previous)
    policy.draft_only = draft_only
    policy.ai_create_enabled = ai_create_enabled
    after = _snapshot(policy, valid_ids)
    if not created and before == after:
        return policy
    policy.save(update_fields=["draft_only", "ai_create_enabled", "updated_at"])
    policy.allowed_employees.set(valid_ids)
    # 移出后重新加入也必须重新领证。首次设名单时收回试点开关上线前遗留的同用途令牌。
    tokens = AssistantToken.objects.filter(purpose=AssistantToken.BOM_IMPORT, revoked_at=None)
    invitations = BomPairingInvitation.objects.filter(used_at=None, revoked_at=None)
    if not created:
        tokens = tokens.filter(employee_id__in=previous - valid_ids)
        invitations = invitations.filter(employee_id__in=previous - valid_ids)
    revoked = tokens.update(revoked_at=timezone.now())
    cancelled = invitations.update(revoked_at=timezone.now())
    write_audit_log(
        object_type="BOM_IMPORT_POLICY", object_id=policy.pk, action="CREATE" if created else "UPDATE",
        actor_employee=active_employee_for(request.user), request=request, before_data=before,
        after_data={**after, "operator_user_id": str(request.user.pk), "revoked_token_count": revoked,
                    "revoked_invitation_count": cancelled},
    )
    return policy
