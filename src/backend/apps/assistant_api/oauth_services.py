"""日报连接器授权和换证。任何外部请求都无权登记或放宽回调信任范围。"""
import base64
import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.core.audit import write_audit_log
from apps.core.auth import active_employee_for

from .journal_delivery import authorized_role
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


def consenting_actor(request):
    employee = active_employee_for(request.user)
    ctx = getattr(request, "_identity_context", None)
    if request.session.get("_account_switch") or (ctx and (ctx.control or {}).get("active")):
        return None, None
    return employee, authorized_role(employee)


def grant_audit(grant, action):
    write_audit_log(actor_employee=grant.employee, object_type="MUSE_JOURNAL_OAUTH",
                    object_id=grant.pk, action=action)


@sensitive_variables()
@transaction.atomic
def issue_code(flow, client, employee, role):
    code = secrets.token_urlsafe(32)
    now = timezone.now()
    grant = MuseJournalGrant.objects.create(
        id=flow["id"], client=client, employee=employee, user=employee.user, role=role,
        redirect_uri=flow["params"]["redirect_uri"], challenge=flow["params"]["code_challenge"],
        code_digest=hashlib.sha256(code.encode("ascii")).hexdigest(),
        authorized_at=now, expires_at=now + CODE_TTL,
    )
    grant_audit(grant, "AUTHORIZED")
    return code


@sensitive_variables()
@transaction.atomic
def exchange_code(params):
    digest = hashlib.sha256(params["code"].encode("ascii")).hexdigest()
    grant = (MuseJournalGrant.objects.select_for_update(of=("self",)).select_related("employee__user", "role")
             .filter(code_digest=digest, consumed_at=None, revoked_at=None).first())
    if (not grant or timezone.now() >= grant.expires_at
            or str(grant.client_id) != params["client_id"] or grant.redirect_uri != params["redirect_uri"]
            or not bound_client(params)):
        return None
    verifier_hash = hashlib.sha256(params["code_verifier"].encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(verifier_hash).rstrip(b"=").decode("ascii")
    if (not secrets.compare_digest(grant.challenge, challenge) or grant.employee.user_id != grant.user_id
            or authorized_role(grant.employee) != grant.role):
        return None
    secret = secrets.token_urlsafe(48)
    grant.token_digest = MuseJournalGrant.hash_secret(secret)
    grant.code_digest = None
    grant.consumed_at = timezone.now()
    grant.save(update_fields=["token_digest", "code_digest", "consumed_at"])
    grant_audit(grant, "CONNECTED")
    return secret


@transaction.atomic
def revoke_grant(grant_id):
    grant = MuseJournalGrant.objects.select_for_update().filter(pk=grant_id, revoked_at=None).first()
    if not grant:
        return False
    grant.revoked_at = timezone.now()
    grant.token_digest = grant.code_digest = None
    grant.save(update_fields=["revoked_at", "token_digest", "code_digest"])
    grant_audit(grant, "REVOKED")
    return True
