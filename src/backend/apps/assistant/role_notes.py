"""岗位知识：岗位说明和岗位叫法。挂在 ERP 现有的岗位上，管理员通过才生效；只影响怎么查、怎么答，不带来任何权限。"""
from collections.abc import Sequence

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.selectors import current_assignments
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.organizations.models import RoleProfile

from . import ways
from .memory import check_content, looks_like_state, plain
from .models import Alias, AssistantSettings, Memory, RoleNote, RoleNoteKind, RoleNoteStatus
from .redactor import Redactor
from .services import check_alias, save_company_alias

MAX_PER_ROLE = 30
MAX_WAYS = 10
STATE_HINT = "这句像是现在的数，请确认写的是规则不是现状。"
CUSTOMER = "里面有客户名，不能给别人用：看不到这个客户的人会因此看到名字。"


def current_roles(employee) -> list[RoleProfile]:
    """这个人现在的岗位；到期的、停用的不算。"""
    return list(RoleProfile.objects.filter(pk__in=current_assignments(employee).values("role_profile_id")).order_by("display_name", "role_code"))


def for_employee(employee) -> list[RoleNote]:
    """对他生效的。没有岗位的人什么都没有，标了“全厂”的也不给。"""
    roles = list(current_assignments(employee).values_list("role_profile_id", flat=True))
    if not roles:
        return []
    rows = RoleNote.objects.filter(status=RoleNoteStatus.APPROVED).filter(Q(everyone=True) | Q(roles__in=roles))
    if not ways.is_on():
        rows = rows.exclude(kind=RoleNoteKind.WAY)
    return list(rows.distinct().order_by("reviewed_at", "id"))


def latest_ways(notes: Sequence[RoleNote]) -> list[RoleNote]:
    """几个岗位的做法加在一起也只用 10 条，留最近审核的。``notes`` 是 ``for_employee`` 给的，按审核的先后。"""
    return [note for note in notes if note.kind == RoleNoteKind.WAY][-MAX_WAYS:]


def hint(note: RoleNote) -> str:
    return STATE_HINT if note.kind == RoleNoteKind.NOTE and looks_like_state(note.text) else ""


def _checked(kind: str, phrase: str, text: str) -> tuple[str, str]:
    phrase, text = " ".join(phrase.split()), " ".join(text.split())
    if kind == RoleNoteKind.ALIAS:
        return check_alias(phrase, text)
    if len(plain(text)) < 2:
        raise ValidationError({"text": "请写清楚这条约定。"})
    if kind == RoleNoteKind.WAY and len(text) > ways.LINE:
        raise ValidationError({"text": f"做法只写常见的先后，最多 {ways.LINE} 个字。"})
    mask = Redactor.from_database().mask
    check_content(text, mask, rule=True)
    if "客户#" in mask(text):
        raise ValidationError(CUSTOMER)
    return "", text


def _roles(role_ids: Sequence, everyone: bool) -> list[RoleProfile]:
    if everyone:
        return []
    roles = list(RoleProfile.objects.filter(pk__in=role_ids, archived_at__isnull=True))
    if not roles or len(roles) < len(set(role_ids)):
        raise ValidationError({"role_ids": "请选择岗位；已停用的岗位不能选。"})
    return roles


def _check_room(note: RoleNote, roles: list[RoleProfile]) -> None:
    live = RoleNote.objects.filter(status=RoleNoteStatus.APPROVED, kind=note.kind).exclude(pk=note.pk)
    if note.kind == RoleNoteKind.ALIAS:
        same = live.filter(phrase__iexact=note.phrase).filter(Q(everyone=True) | Q(roles__in=roles)).first()
        if same:
            raise Conflict(f"这个岗位已经有叫法“{same}”，请直接改那一条。")
        return
    most, what = (MAX_WAYS, "做法") if note.kind == RoleNoteKind.WAY else (MAX_PER_ROLE, "说明")
    for role in roles or RoleProfile.objects.filter(archived_at__isnull=True):
        if live.filter(Q(everyone=True) | Q(roles=role)).distinct().count() >= most:
            raise Conflict(f"“{role.display_name}”已经有 {most} 条生效的{what}，请先停用一些。")


def _snapshot(note: RoleNote) -> dict:
    return {"text": str(note), "status": note.status, "everyone": note.everyone,
            "roles": sorted(note.roles.values_list("display_name", flat=True))}


def _audit(note: RoleNote, action: str, before, *, employee, request) -> None:
    write_audit_log(object_type="ASSISTANT_ROLE_NOTE", object_id=note.pk, action=action, actor_employee=employee, request=request,
                    before_data=before, after_data=_snapshot(note))


def _locked(note: RoleNote | None) -> RoleNote | None:
    """改岗位知识的事一件一件来，两个人同时通过也不会超出条数。"""
    AssistantSettings.objects.select_for_update().get(pk=AssistantSettings.load().pk)
    return RoleNote.objects.get(pk=note.pk) if note else None


@transaction.atomic
def save(*, kind: str, text: str, phrase: str = "", role_ids: Sequence = (), everyone: bool = False, employee, note: RoleNote | None = None,
         turn=None, request=None) -> RoleNote | None:
    """管理员新写、改字、通过提议、重新启用，存下来就生效。叫法选“全厂”时变成公司叫法，返回 None。"""
    note = _locked(note)
    before = _snapshot(note) if note else None
    if note is not None:
        kind = note.kind
    if kind == RoleNoteKind.WAY and (note is None or everyone):
        raise ValidationError("做法由程序从办成的事里提，不能在这里新写。" if note is None else {"role_ids": "做法只给用得上的岗位，请选岗位。"})
    phrase, text = _checked(kind, phrase, text)
    if kind == RoleNoteKind.ALIAS and everyone:
        save_company_alias(phrase=phrase, meaning=text, employee=employee, request=request)
        if note is not None:
            _audit(note, "MOVED_TO_COMPANY", before, employee=employee, request=request)
            note.delete()
        return None
    roles = _roles(role_ids, everyone)
    action = "CREATED" if note is None else "UPDATED" if note.status == RoleNoteStatus.APPROVED else "APPROVED"
    note = note or RoleNote(kind=kind, employee=employee, turn=turn)
    note.phrase, note.text, note.everyone, note.status = phrase, text, everyone, RoleNoteStatus.APPROVED
    note.reviewed_by, note.reviewed_at = employee, timezone.now()
    _check_room(note, roles)
    note.save()
    note.roles.set(roles)
    _audit(note, action, before, employee=employee, request=request)
    return note


@transaction.atomic
def turn_down(note: RoleNote, *, employee, request=None) -> RoleNote:
    """待审核的不通过，生效的停用。都不删，以后还能改了再启用。"""
    note = _locked(note)
    if note.status not in {RoleNoteStatus.PROPOSED, RoleNoteStatus.APPROVED}:
        raise Conflict("这条已经处理过了，请刷新。")
    before = _snapshot(note)
    note.status = RoleNoteStatus.REJECTED if note.status == RoleNoteStatus.PROPOSED else RoleNoteStatus.DISABLED
    note.reviewed_by, note.reviewed_at = employee, timezone.now()
    note.save()
    _audit(note, note.status, before, employee=employee, request=request)
    return note


# ── 员工提议 ──


def _source(row: Memory | Alias) -> dict:
    return {"memory": row} if isinstance(row, Memory) else {"alias": row}


@transaction.atomic
def propose(row: Memory | Alias, *, on: bool) -> None:
    """把自己的一条习惯或叫法提议给本岗位；只有这时管理员才看得到。审核前可以撤回。"""
    if not AssistantSettings.load().role_notes_enabled:
        raise PermissionDenied("岗位知识还没有开放。")
    note = RoleNote.objects.select_for_update().filter(**_source(row)).first()
    if note is not None and note.status in {RoleNoteStatus.APPROVED, RoleNoteStatus.DISABLED}:
        raise Conflict("管理员已经处理过这一条了。")
    if not on:
        if note is not None and note.status == RoleNoteStatus.PROPOSED:
            note.delete()
        return
    roles = current_roles(row.employee)
    if not roles:
        raise ValidationError("你还没有分配岗位，不能提议。")
    kind, phrase, text = ((RoleNoteKind.NOTE, "", row.text) if isinstance(row, Memory) else (RoleNoteKind.ALIAS, row.phrase, row.meaning))
    phrase, text = _checked(kind, phrase, text)
    note = note or RoleNote(kind=kind, employee=row.employee, **_source(row))
    note.phrase, note.text, note.status, note.reviewed_by, note.reviewed_at = phrase, text, RoleNoteStatus.PROPOSED, None, None
    note.save()
    note.roles.set(roles)


def forget_source(row: Memory | Alias) -> None:
    """本人删了或改了那一条：还没通过的提议跟着撤掉，已经生效的不受影响。"""
    RoleNote.objects.filter(**_source(row), status__in=[RoleNoteStatus.PROPOSED, RoleNoteStatus.REJECTED]).delete()
