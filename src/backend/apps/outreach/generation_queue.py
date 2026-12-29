"""批量生成开发信（M5-T6）：选中的公司每家挑一个最合适的联系人排队，worker 每轮生成一组，每分钟不超过
OUTREACH_GENERATE_PER_MINUTE 组。生成的开发信照常进「开发信审核」等人审，不会自动发。
同一家的其他联系人要发，在客户详情里给那个人单独点「生成开发信」。"""
import logging
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.mailer import queue as send_queue

from . import finders, online_research, sequences, super_letters
from .models import SITE_CHECK, EmailStatus, GenerateStep, LeadContact, LeadGrade, LeadStatus, LetterStage, Sequence, VerifyStatus

logger = logging.getLogger(__name__)
STUCK_AFTER = timedelta(minutes=20)  # 背调最多 10 分钟，进入写信那一步时会重新计时
# 已经生成过或正在生成开发信的公司，批量再选也不再生成。
DONE_STAGES = (LetterStage.QUEUED, LetterStage.RESEARCHING, LetterStage.GENERATING, LetterStage.GENERATED, LetterStage.SENT,
               LetterStage.REPLIED)
# 挑人时邮箱状态的先后：验证过能收信的最先，对方全收的其次，没验证的最后。
EMAIL_STATUS_ORDER = {EmailStatus.VALID: 0, EmailStatus.RISKY: 1}


def best_contact_per_company(contacts) -> list:
    """每家公司只挑一个人：邮箱逐个验过的先于只查过域名的，再是决策人优先、能收信的优先，info@ 这类通用邮箱排后，先加进来的优先。
    AI 给的、官网上没核到的邮箱排最后。"""
    def rank(contact):
        return (contact.email_verified_by == SITE_CHECK, contact.email_status not in EMAIL_STATUS_ORDER, not contact.is_decision_maker,
                EMAIL_STATUS_ORDER.get(contact.email_status, 2), contact.is_generic_email, contact.created_at)

    best = {}
    for contact in sorted(contacts, key=rank):
        best.setdefault(contact.company_id, contact)
    return list(best.values())


def skipped_reasons(company_ids, contacts) -> tuple[int, int]:
    """没排上队的公司：（没有能用的邮箱的家数，有邮箱但这次不能发的家数——无效、退订、已有进行中的开发信、排除级、不合适）。"""
    queued = {contact.company_id for contact in contacts}
    rest = [pk for pk in company_ids if pk not in queued]
    with_email = set(LeadContact.objects.filter(company_id__in=rest, archived_at__isnull=True).exclude(email_normalized="")
                     .exclude(email_status=EmailStatus.INVALID).values_list("company_id", flat=True))
    return len(rest) - len(with_email), len(with_email)


def eligible_contacts(company_ids):
    """有邮箱、邮箱没判无效、不在禁止发送名单、没有进行中或待审核开发信、上次没有发不成的联系人。"""
    open_emails = Sequence.objects.filter(status__in=sequences.OPEN_SEQUENCE_STATUSES).values("to_email")
    contacts = (LeadContact.objects.filter(company_id__in=company_ids, archived_at__isnull=True, company__archived_at__isnull=True)
                .exclude(email_normalized="").exclude(email_status=EmailStatus.INVALID)
                .exclude(company__grade=LeadGrade.EXCLUDE).exclude(company__status=LeadStatus.DISQUALIFIED)
                .exclude(email_normalized__in=open_emails)
                .exclude(pk__in=sequences.undelivered_letters().values("sequence__contact_id"))
                .exclude(generate_status__in=[VerifyStatus.PENDING, VerifyStatus.RUNNING]))
    return [contact for contact in contacts.select_related("company") if not send_queue.is_suppressed(contact.email_normalized)]


def resend_contact(company) -> LeadContact | None:
    """没发成的公司换谁重发：没写过信的别人里挑最合适的。对方拒收我们、判垃圾时不换人（换了多半也不行）。"""
    if company.letter_stage != LetterStage.UNDELIVERED or company.undelivered_code in sequences.REFUSED_US:
        return None
    written = set(Sequence.objects.filter(contact__company=company).values_list("contact_id", flat=True))
    picked = best_contact_per_company([c for c in eligible_contacts([company.pk]) if c.pk not in written])
    return picked[0] if picked else None


def request_resend(*, company, employee) -> LeadContact:
    contact = resend_contact(company)
    if contact is None:
        raise ValidationError({"detail": ["这家没有别的能用的联系人，换不了。"]})
    sequences.check_can_generate(contact, employee)
    request_generation(contacts=[contact], employee=employee, first=True)
    return contact


def request_generation(*, contacts, employee, now=None, first=False, options=None) -> int:
    """排队生成。first=True（单个点的）排在批量前面，业务员不用等别人的一大批做完。options：超级开发信的指令，空 = 标准五封。"""
    now = now or timezone.now()
    return LeadContact.objects.filter(pk__in=[contact.pk for contact in contacts]).update(
        generate_status=VerifyStatus.PENDING, generate_requested_at=now, generate_requested_by=employee, generate_error="",
        generate_first=first, generate_step="", generate_options=options or {})


@dataclass(frozen=True)
class Batch:
    """一批公司里，这次给谁写、哪些不写。只算不排队；排队用 ``request_batch``。"""

    contacts: list  # 每家挑出来的那个人
    done: int  # 已经生成过或正在生成
    no_email: int
    blocked: int

    @property
    def text(self) -> str:
        count = len(self.contacts)
        return (f"已排队生成 {count} 组开发信" + ("，生成后在「开发信审核」里审核。" if count else "。")
                + (f"{self.done} 家已经生成过或正在生成，没有再生成。" if self.done else "")
                + (f"{self.no_email} 家没有邮箱，先补联系人邮箱。" if self.no_email else "")
                + (f"{self.blocked} 家的邮箱这次不能发（退订、已有进行中的开发信、排除级或不合适）。" if self.blocked else ""))


def plan_batch(companies) -> Batch:
    """页面上勾选一批、智能体里说一句，都用这一份规则。没有启用的模板当场报错，不排队。"""
    sequences.active_template()
    fresh = [c.pk for c in companies if c.letter_stage not in DONE_STAGES
             and not (c.letter_stage == LetterStage.UNDELIVERED and c.undelivered_code in sequences.REFUSED_US)]
    contacts = best_contact_per_company(eligible_contacts(fresh))
    return Batch(contacts, len(companies) - len(fresh), *skipped_reasons(fresh, contacts))


def request_batch(*, companies, employee) -> Batch:
    """排队写标准五封。超级开发信只能一家一家点，这里没有它的选项。"""
    batch = plan_batch(companies)
    request_generation(contacts=batch.contacts, employee=employee)
    return batch


def claim_next(now) -> LeadContact | None:
    LeadContact.objects.filter(generate_status=VerifyStatus.RUNNING, generate_requested_at__lt=now - STUCK_AFTER) \
        .update(generate_status=VerifyStatus.PENDING, generate_step="")
    recent = Sequence.objects.filter(created_at__gte=now - timedelta(minutes=1)).count() \
        + LeadContact.objects.filter(generate_status=VerifyStatus.RUNNING).count()
    if recent >= settings.OUTREACH_GENERATE_PER_MINUTE:
        return None
    for contact in LeadContact.objects.filter(generate_status=VerifyStatus.PENDING).order_by("-generate_first", "generate_requested_at")[:5]:
        if LeadContact.objects.filter(pk=contact.pk, generate_status=VerifyStatus.PENDING).update(
                generate_status=VerifyStatus.RUNNING, generate_requested_at=now):
            return LeadContact.objects.select_related("company", "generate_requested_by").get(pk=contact.pk)
    return None


def _step(contact: LeadContact, step: str) -> None:
    """记下做到哪一步（页面显示「背调中」「生成中」），顺便重新计时，免得背调慢被当成卡住。"""
    LeadContact.objects.filter(pk=contact.pk, generate_status=VerifyStatus.RUNNING).update(
        generate_step=step, generate_requested_at=timezone.now())


def _confirm_address(contact: LeadContact) -> LeadContact:
    """花钱写信之前先用 XFindly 查这家。批量排的按查到的结果重新挑人；业务员点名的人不换。"""
    finders.check_before_writing(contact.company, contact.generate_requested_by)
    contact.refresh_from_db()
    if contact.generate_first:
        return contact
    usable = eligible_contacts([contact.company_id])
    if contact.email_status != EmailStatus.INVALID:
        usable.append(contact)
    best = next(iter(best_contact_per_company(usable)), contact)
    if best.pk == contact.pk:
        return contact
    LeadContact.objects.filter(pk=best.pk).update(
        generate_status=VerifyStatus.RUNNING, generate_requested_at=timezone.now(), generate_first=False, generate_error="",
        generate_step="", generate_requested_by=contact.generate_requested_by, generate_options={})
    LeadContact.objects.filter(pk=contact.pk).update(generate_status="", generate_step="", generate_error="")
    return LeadContact.objects.select_related("company", "generate_requested_by").get(pk=best.pk)


def process_next(owner_id, now=None, llm=None) -> bool:
    now = now or timezone.now()
    contact = claim_next(now)
    if contact is None:
        return False
    try:
        contact = _confirm_address(contact)
        if online_research.should_run(contact.company, now):  # 先网上背调（亚马逊、差评、领英），出错不挡写信
            _step(contact, GenerateStep.RESEARCH)
            online_research.ensure(contact.company, llm=llm)
        _step(contact, GenerateStep.WRITE)
        if contact.generate_options:
            super_letters.generate(contact=contact, options=contact.generate_options, actor_employee=contact.generate_requested_by, llm=llm)
            sequence = None
        else:
            sequence = sequences.generate_sequence(contact=contact, actor_employee=contact.generate_requested_by, llm=llm)
    except ValidationError as exc:
        detail = exc.detail
        message = detail[0] if isinstance(detail, list) else (next(iter(detail.values()))[0] if isinstance(detail, dict) else detail)
        LeadContact.objects.filter(pk=contact.pk).update(generate_status=VerifyStatus.FAILED, generate_step="",
                                                         generate_error=str(message)[:300])
        return True
    except Exception as exc:  # noqa: BLE001 - 一个失败不影响其他
        logger.exception("批量生成开发信失败：%s", contact.pk)
        LeadContact.objects.filter(pk=contact.pk).update(generate_status=VerifyStatus.FAILED, generate_step="",
                                                         generate_error=str(exc)[:300])
        return True
    LeadContact.objects.filter(pk=contact.pk).update(generate_status=VerifyStatus.DONE, generate_step="", generate_error="")
    if sequence is not None:  # 超级开发信写的时候已经查过
        from .letter_check import auto_check

        auto_check(sequence, llm=llm)
    return True

