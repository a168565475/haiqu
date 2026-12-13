"""批量生成开发信（M5-T6）：选中的公司里，能生成的联系人排队，worker 每轮生成一组，每分钟不超过
OUTREACH_GENERATE_PER_MINUTE 组。生成的开发信照常进「开发信审核」等人审，不会自动发。"""
import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.mailer import queue as send_queue

from . import sequences
from .models import EmailStatus, LeadContact, LeadGrade, LetterStage, Sequence, VerifyStatus

logger = logging.getLogger(__name__)
STUCK_AFTER = timedelta(minutes=10)
# 已经生成过开发信的公司，批量再选也不再生成。
DONE_STAGES = (LetterStage.GENERATED, LetterStage.SENT, LetterStage.REPLIED)


def skipped_reasons(company_ids, contacts) -> tuple[int, int]:
    """没排上队的公司：（没有能用的邮箱的家数，有邮箱但这次不能发的家数——无效、退订、已有进行中的开发信、排除级）。"""
    queued = {contact.company_id for contact in contacts}
    rest = [pk for pk in company_ids if pk not in queued]
    with_email = set(LeadContact.objects.filter(company_id__in=rest, archived_at__isnull=True).exclude(email_normalized="")
                     .exclude(email_status=EmailStatus.INVALID).values_list("company_id", flat=True))
    return len(rest) - len(with_email), len(with_email)


def eligible_contacts(company_ids):
    """有邮箱、邮箱没判无效、不在禁止发送名单、没有进行中或待审核开发信的联系人。"""
    open_emails = Sequence.objects.filter(status__in=sequences.OPEN_SEQUENCE_STATUSES).values("to_email")
    contacts = (LeadContact.objects.filter(company_id__in=company_ids, archived_at__isnull=True, company__archived_at__isnull=True)
                .exclude(email_normalized="").exclude(email_status=EmailStatus.INVALID)
                .exclude(company__grade=LeadGrade.EXCLUDE)
                .exclude(email_normalized__in=open_emails)
                .exclude(generate_status__in=[VerifyStatus.PENDING, VerifyStatus.RUNNING]))
    return [contact for contact in contacts.select_related("company") if not send_queue.is_suppressed(contact.email_normalized)]


def request_generation(*, contacts, employee, now=None) -> int:
    now = now or timezone.now()
    return LeadContact.objects.filter(pk__in=[contact.pk for contact in contacts]).update(
        generate_status=VerifyStatus.PENDING, generate_requested_at=now, generate_requested_by=employee, generate_error="")


def claim_next(now) -> LeadContact | None:
    LeadContact.objects.filter(generate_status=VerifyStatus.RUNNING, generate_requested_at__lt=now - STUCK_AFTER) \
        .update(generate_status=VerifyStatus.PENDING)
    recent = Sequence.objects.filter(created_at__gte=now - timedelta(minutes=1)).count() \
        + LeadContact.objects.filter(generate_status=VerifyStatus.RUNNING).count()
    if recent >= settings.OUTREACH_GENERATE_PER_MINUTE:
        return None
    for contact in LeadContact.objects.filter(generate_status=VerifyStatus.PENDING).order_by("generate_requested_at")[:5]:
        if LeadContact.objects.filter(pk=contact.pk, generate_status=VerifyStatus.PENDING).update(
                generate_status=VerifyStatus.RUNNING, generate_requested_at=now):
            return LeadContact.objects.select_related("company", "generate_requested_by").get(pk=contact.pk)
    return None


def process_next(owner_id, now=None, llm=None) -> bool:
    now = now or timezone.now()
    contact = claim_next(now)
    if contact is None:
        return False
    try:
        sequence = sequences.generate_sequence(contact=contact, actor_employee=contact.generate_requested_by, llm=llm)
    except ValidationError as exc:
        detail = exc.detail
        message = detail[0] if isinstance(detail, list) else (next(iter(detail.values()))[0] if isinstance(detail, dict) else detail)
        LeadContact.objects.filter(pk=contact.pk).update(generate_status=VerifyStatus.FAILED, generate_error=str(message)[:300])
        return True
    except Exception as exc:  # noqa: BLE001 - 一个失败不影响其他
        logger.exception("批量生成开发信失败：%s", contact.pk)
        LeadContact.objects.filter(pk=contact.pk).update(generate_status=VerifyStatus.FAILED, generate_error=str(exc)[:300])
        return True
    LeadContact.objects.filter(pk=contact.pk).update(generate_status=VerifyStatus.DONE, generate_error="")
    from .letter_check import auto_check

    auto_check(sequence, llm=llm)
    return True

