"""日报连接器授权和换证。任何外部请求都无权登记或放宽回调信任范围。"""
import base64
import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from .journal_binding import (
    binding_role, bindings, grant_audit, is_preauthorized, open_invitation, replace_pending_code,
)
from .models import MuseJournalCallback, MuseJournalClient, MuseJournalGrant
from .oauth_serializers import MUSE_CALLBACK


CODE_TTL = timedelta(minutes=5)


def trusted_callbacks():
    return MuseJournalCallback.objects.filter(enabled=True, uri=MUSE_CALLBACK).values_list("uri", flat=True)


def bound_client(params):
    uri = params["redirect_uri"]
    if uri != MUSE_CALLBACK or not trusted_callbacks().exists():
        return None
    client = MuseJournalClient.objects.filter(pk=params["client_id"], revoked_at=None).first()
    return client if client and uri in client.redirect_uris else None


def register_client(uris):
    if not trusted_callbacks().exists():
        return None
    return MuseJournalClient.objects.create(redirect_uris=uris)


@sensitive_variables()
@transaction.atomic
def issue_code(flow):
    binding = open_invitation(flow["invite_digest"], lock=True)
    # 两个确认页同时打开时，仅允许基于当前状态的确认。旧页面不能挤掉新授权码。
    if not binding or flow.get("previous_grant") != str(binding.grant_id or ""):
        return None
    role = binding_role(binding)
    client = bound_client(flow["params"])
    if not role or not client:
        return None
    employee = binding.employee
    code = secrets.token_urlsafe(32)
    now = timezone.now()
    if now >= binding.expires_at:
        return None
    grant = MuseJournalGrant.objects.create(
        id=flow["id"], client=client, employee=employee, user=employee.user, role=role,
        redirect_uri=flow["params"]["redirect_uri"], challenge=flow["params"]["code_challenge"],
        code_digest=hashlib.sha256(code.encode("ascii")).hexdigest(),
        authorized_at=now, expires_at=min(now + CODE_TTL, binding.expires_at),
    )
    replace_pending_code(binding, grant)
    if is_preauthorized(binding):
        grant_audit(grant, "PREAUTHORIZED_CODE", actor=binding.test_employee)
    else:
        grant_audit(grant, "AUTHORIZED")
    return code


@sensitive_variables()
@transaction.atomic
def exchange_code(params):
    digest = hashlib.sha256(params["code"].encode("ascii")).hexdigest()
    binding = bindings(lock=True).filter(grant__code_digest=digest, revoked_at=None).first()
    if not binding:
        return None
    grant = (MuseJournalGrant.objects.select_for_update(of=("self",)).select_related("employee__user", "role")
             .filter(pk=binding.grant_id, code_digest=digest, consumed_at=None, revoked_at=None).first())
    if (not grant
            or str(grant.client_id) != params["client_id"] or grant.redirect_uri != params["redirect_uri"]
            or not bound_client(params)):
        return None
    verifier_hash = hashlib.sha256(params["code_verifier"].encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(verifier_hash).rstrip(b"=").decode("ascii")
    if (not secrets.compare_digest(grant.challenge, challenge) or grant.employee.user_id != grant.user_id
            or binding.employee != grant.employee or binding_role(binding) != grant.role):
        return None
    # 在同一事务中核对原链接时限、发放凭据、关闭链接。失败不消耗重试机会。
    now = timezone.now()
    if not binding.invite_digest or now >= binding.expires_at or now >= grant.expires_at:
        return None
    secret = secrets.token_urlsafe(48)
    grant.token_digest = MuseJournalGrant.hash_secret(secret)
    grant.code_digest = None
    grant.consumed_at = now
    grant.save(update_fields=["token_digest", "code_digest", "consumed_at"])
    binding.invite_digest = None
    binding.save(update_fields=["invite_digest", "updated_at"])
    grant_audit(grant, "CONNECTED")
    return secret
