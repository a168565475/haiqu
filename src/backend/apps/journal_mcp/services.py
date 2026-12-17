"""只为当前已获批的本人测试账号提供日报读取。设备没有独立于原授权的权限。"""
import hashlib
import secrets
import uuid
from datetime import timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.core import signing
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework import serializers
from rest_framework.exceptions import APIException, AuthenticationFailed, PermissionDenied, Throttled

from apps.access_control.selectors import current_assignments
from apps.assistant_api.manager_serializers import ManagerJournalQuery
from apps.assistant_api.manager_services import manager_journals, require_manager_access
from apps.assistant_api.models import MuseJournalGrant
from apps.assistant_api.oauth_services import trusted_callbacks
from apps.assistant_api.views import EmployeeThrottle
from apps.core.audit import write_audit_log
from apps.wecom.directory_serializers import StrictSerializer

from .models import JournalDevice

SALT = "hitree.work-journals.device.v1"
CHALLENGE_SECONDS = 300


class Challenge(StrictSerializer):
    public_key = serializers.RegexField(r"\A[a-f0-9]{64}\Z", trim_whitespace=False)
    action = serializers.ChoiceField(choices=["pair", "read"])
    date = serializers.CharField(required=False, trim_whitespace=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if ("date" in attrs) != (attrs["action"] == "read"):
            raise serializers.ValidationError("读取必须指定日期，配对不能指定日期。")
        return attrs


class Proof(StrictSerializer):
    public_key = serializers.RegexField(r"\A[a-f0-9]{64}\Z", trim_whitespace=False)
    challenge = serializers.CharField(max_length=768, trim_whitespace=False)
    signature = serializers.RegexField(r"\A[a-f0-9]{128}\Z", trim_whitespace=False)


class Pair(Proof):
    code = serializers.RegexField(r"\A[A-Za-z0-9_-]{43}\Z", trim_whitespace=False, write_only=True)


class Read(Proof):
    date = serializers.CharField(trim_whitespace=False)


def eligible_grant(*, lock=False, **filters):
    rows = MuseJournalGrant.objects.select_related("binding", "employee__user", "role")
    if lock:
        rows = rows.select_for_update(of=("self",))
    grant = rows.filter(
        binding__testing=True, binding__test_employee_id=F("employee_id"),
        binding__test_user_id=F("user_id"), binding__revoked_at=None,
        token_digest__isnull=False, consumed_at__isnull=False, revoked_at=None,
        employee__status="ACTIVE", employee__archived_at=None, employee__user_id=F("user_id"),
        user__is_active=True, user__is_staff=True, user__is_superuser=True,
        client__revoked_at=None, redirect_uri__in=trusted_callbacks(), **filters,
    ).first()
    if not grant or not current_assignments(grant.employee).filter(role_profile_id=grant.role_id).exists():
        raise PermissionDenied()
    return grant


def device_audit(employee, action):
    write_audit_log(object_type="MUSE_JOURNAL_DEVICE", object_id=employee.pk,
                    actor_employee=employee, action=action)


@sensitive_variables()
def digest(code):
    return hashlib.sha256(("journal-pair:" + code).encode("ascii")).hexdigest()


@sensitive_variables()
@transaction.atomic
def issue_invite(employee):
    grant = eligible_grant(lock=True, employee_id=employee.pk)
    device = JournalDevice.objects.select_for_update().filter(grant=grant).first()
    if device and device.public_key:
        raise PermissionDenied("该设备仍可使用。如需换设备，请先单独吊销。")
    code = secrets.token_urlsafe(32)
    until = timezone.now() + timedelta(hours=24)
    JournalDevice.objects.update_or_create(grant=grant, defaults={
        "invite_digest": digest(code), "expires_at": until, "revoked_at": None,
        "public_key": None, "paired_at": None, "revision": uuid.uuid4(),
    })
    device_audit(grant.employee, "INVITED")
    return code, until


@transaction.atomic
def revoke_device(employee):
    count = JournalDevice.objects.filter(grant__employee=employee, revoked_at=None).update(
        invite_digest=None, expires_at=None, revoked_at=timezone.now(), public_key=None, revision=uuid.uuid4())
    if count:
        device_audit(employee, "REVOKED")
    return count


def challenge(public_key, action, date=None):
    # 不由客户端指定账号。配对挑战也绑定当次邀请，重发后不可套用旧签名。
    rows = JournalDevice.objects.filter(revoked_at=None, grant__binding__testing=True)
    if action == "pair":
        rows = rows.filter(invite_digest__isnull=False, expires_at__gt=timezone.now())
    else:
        rows = rows.filter(public_key=public_key, paired_at__isnull=False)
    revision = rows.values_list("revision", flat=True).first()
    if revision is None:
        raise AuthenticationFailed()
    signed = signing.dumps({"op": action, "key": public_key, "date": str(date) if date else None,
                            "revision": revision.hex, "nonce": secrets.token_hex(16)}, salt=SALT)
    return {"challenge": signed, "expires_in": CHALLENGE_SECONDS}


@sensitive_variables()
def verify(values, action):
    raw = values["challenge"]
    try:
        proof = signing.loads(raw, salt=SALT, max_age=CHALLENGE_SECONDS)
        expected_date = str(values["date"]) if "date" in values else None
        if proof["key"] != values["public_key"] or proof["op"] != action or proof["date"] != expected_date:
            raise AuthenticationFailed()
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(values["public_key"]))
        key.verify(bytes.fromhex(values["signature"]), raw.encode("utf-8"))
        return uuid.UUID(hex=proof["revision"])
    except (signing.BadSignature, InvalidSignature, ValueError, UnicodeError):
        raise AuthenticationFailed() from None


@sensitive_variables()
@transaction.atomic
def pair(values, revision):
    device = JournalDevice.objects.filter(invite_digest=digest(values["code"]), revision=revision).first()
    if device is None:
        raise AuthenticationFailed()
    grant = eligible_grant(lock=True, pk=device.grant_id)
    if JournalDevice.objects.filter(public_key=values["public_key"]).exists():
        raise AuthenticationFailed()
    now = timezone.now()
    changed = JournalDevice.objects.filter(
        pk=device.pk, revoked_at=None, revision=revision, expires_at__gt=now, public_key=None,
    ).update(public_key=values["public_key"], paired_at=now, invite_digest=None,
             expires_at=None, revision=uuid.uuid4())
    if not changed:
        raise AuthenticationFailed()
    device_audit(grant.employee, "PAIRED")
    return {"paired": True, "scope": "work_journals.read"}


@sensitive_variables()
def read(request, values, revision):
    device = JournalDevice.objects.filter(public_key=values["public_key"], revision=revision,
                                          paired_at__isnull=False, revoked_at=None).first()
    if not device:
        raise AuthenticationFailed()

    def recheck():
        grant = eligible_grant(pk=device.grant_id)
        if not JournalDevice.objects.filter(pk=device.pk, public_key=device.public_key,
                                            paired_at=device.paired_at, revoked_at=None).exists():
            raise AuthenticationFailed()
        return grant.employee.user, grant

    request.user, grant = recheck()
    request.employee = grant.employee
    require_manager_access(request, grant)
    throttle = EmployeeThrottle()
    if not throttle.allow_request(request, None):
        raise Throttled(wait=throttle.wait())
    # 一次原子更新消耗本次挑战。并发重复提交最多一个请求能进入企微读取。
    if not JournalDevice.objects.filter(pk=device.pk, revision=revision, revoked_at=None).update(revision=uuid.uuid4()):
        raise AuthenticationFailed()
    date = values["date"]
    info = {"channel": "mcp", "date": date.isoformat(), "status": 500, "stale": None}
    try:
        data, warnings = manager_journals(request, date, refresh_auth=recheck)
        recheck()
        info.update(status=200, stale=data["stale"])
        return {"generated_at": timezone.now(), "timezone": timezone.get_current_timezone_name(),
                "data": data, "warnings": warnings, "links": {}}
    except APIException as exc:
        info["status"] = exc.status_code
        raise
    finally:
        write_audit_log(object_type="MUSE_WORK_JOURNALS", object_id=grant.employee_id,
                        actor_employee=grant.employee, action="READ", after_data=info)


@sensitive_variables()
def execute(request, name, arguments):
    forms = {"hitree_challenge": Challenge, "hitree_pair": Pair, "hitree_work_journals": Read}
    if name not in forms or any(not isinstance(v, str) for v in arguments.values()):
        raise serializers.ValidationError("工具参数无效。")
    form = forms[name](data=arguments)
    form.is_valid(raise_exception=True)
    values = form.validated_data
    if "date" in values:
        query = ManagerJournalQuery(data={"date": values["date"]})
        query.is_valid(raise_exception=True)
        values["date"] = query.validated_data["date"]
    if name == "hitree_challenge":
        return challenge(**values)
    if name == "hitree_pair":
        return pair(values, verify(values, "pair"))
    return read(request, values, verify(values, "read"))
