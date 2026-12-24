"""今日工作台（M7-T2）：业务员一打开就知道今天先做什么。主管（能审核所有人开发信）看全部，业务员看自己的。"""
from datetime import datetime, time, timedelta

from django.db.models import Count, Exists, F, OuterRef, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.mailer.models import InboundCategory, InboundMessage, Mailbox, OutboundMessage, OutboundStatus, SendSettings

from .models import (AssistantMessage, AssistantStatus, AssistantThread, Draft, InboundLink, LeadCompany, LeadGrade, LeadStatus,
                     ReplyLabel, ReviewStatus, SearchRun, SearchRunStatus, Sequence, SequenceStatus, VerifyStatus)

LIST_SIZE = 5
HOT_LABELS = (ReplyLabel.INTERESTED, ReplyLabel.QUESTION)


def _day_bounds(now):
    local = timezone.localtime(now)
    start = timezone.make_aware(datetime.combine(local.date(), time.min), local.tzinfo)
    return start, start + timedelta(days=1)


def _replies(links):
    pending = links.filter(handled_at__isnull=True)
    counts = pending.aggregate(
        total=Count("id"),
        hot=Count("id", filter=Q(ai_label__in=HOT_LABELS)),
        interested=Count("id", filter=Q(ai_label=ReplyLabel.INTERESTED)),
        question=Count("id", filter=Q(ai_label=ReplyLabel.QUESTION)),
    )
    hot_first = sorted(
        pending.select_related("inbound", "company", "contact").order_by("-inbound__received_at")[:30],
        key=lambda link: (link.ai_label not in HOT_LABELS, -link.inbound.received_at.timestamp()),
    )[:LIST_SIZE]
    counts["items"] = [{
        "id": str(link.pk), "company_id": str(link.company_id) if link.company_id else None,
        "company_name": link.company.name if link.company_id else "", "from_name": link.inbound.from_name,
        "from_address": link.inbound.from_address, "subject": link.inbound.subject, "ai_label": link.ai_label,
        "ai_label_text": link.get_ai_label_display() if link.ai_label else "", "summary": link.ai_summary_zh[:160],
        "received_at": link.inbound.received_at,
    } for link in hot_first]
    return counts


def _review(sequences):
    pending = sequences.filter(status=SequenceStatus.PENDING_REVIEW)
    items = pending.select_related("contact__company").order_by("created_at")[:LIST_SIZE]
    return {
        "total": pending.count(),
        "drafting": sequences.filter(status=SequenceStatus.DRAFTING).count(),
        "items": [{
            "id": str(item.pk), "company_name": item.contact.company.name, "contact_name": item.contact.full_name,
            "to_email": item.to_email, "language": item.language_code, "created_at": item.created_at,
        } for item in items],
    }


def _leads(companies, now):
    has_sequence = Sequence.objects.filter(contact__company=OuterRef("pk"))
    fresh = companies.filter(grade__in=[LeadGrade.A, LeadGrade.B]).exclude(Exists(has_sequence)).exclude(status=LeadStatus.DISQUALIFIED)
    items = fresh.order_by("grade", F("score").desc(nulls_last=True), "-verified_at", "-created_at")[:LIST_SIZE]
    week = now - timedelta(days=7)
    return {
        "total": fresh.count(),
        "a": fresh.filter(grade=LeadGrade.A).count(),
        "b": fresh.filter(grade=LeadGrade.B).count(),
        "new_this_week": companies.filter(created_at__gte=week).count(),
        "ungraded": companies.filter(grade="").count(),
        "items": [{
            "id": str(item.pk), "name": item.name, "country_code": item.country_code, "grade": item.grade,
            "grade_reason": item.grade_reason[:140], "website_domain": item.website_domain,
            "score": item.score, "score_max": item.score_max,
        } for item in items],
    }


def _sending(mailboxes, sequences, now):
    start, end = _day_bounds(now)
    outbound = OutboundMessage.objects.filter(mailbox__in=mailboxes)
    sent_today = outbound.filter(status=OutboundStatus.SENT, sent_at__gte=start, sent_at__lt=end).count()
    queued = outbound.filter(status__in=[OutboundStatus.QUEUED, OutboundStatus.SENDING]).filter(
        Q(scheduled_at__isnull=True) | Q(scheduled_at__lt=end)).count()
    due_drafts = Draft.objects.filter(sequence__in=sequences.filter(status=SequenceStatus.ACTIVE),
                                      review_status=ReviewStatus.APPROVED, outbound_message__isnull=True,
                                      scheduled_at__lt=end).count()
    failed_today = outbound.filter(status=OutboundStatus.FAILED, updated_at__gte=start).count()
    active = mailboxes.filter(is_active=True)
    cap = SendSettings.load().mailbox_daily_cap
    capacity = sum(min(limit, cap) for limit in active.filter(paused_at__isnull=True).values_list("daily_limit", flat=True))
    week_start = start - timedelta(days=6)
    days = []
    tz = timezone.get_current_timezone()
    sent_by_day = {row["day"]: row["n"] for row in outbound.filter(status=OutboundStatus.SENT, sent_at__gte=week_start)
                   .annotate(day=TruncDate("sent_at", tzinfo=tz)).values("day").annotate(n=Count("id"))}
    replies = InboundMessage.objects.filter(category=InboundCategory.REPLY, received_at__gte=week_start,
                                            outbound_message__mailbox__in=mailboxes)
    reply_by_day = {row["day"]: row["n"] for row in replies.annotate(day=TruncDate("received_at", tzinfo=tz))
                    .values("day").annotate(n=Count("id"))}
    for offset in range(7):
        day = timezone.localtime(week_start + timedelta(days=offset)).date()
        days.append({"date": day.isoformat(), "sent": sent_by_day.get(day, 0), "replied": reply_by_day.get(day, 0)})
    return {
        "sent_today": sent_today, "queued_today": queued + due_drafts, "failed_today": failed_today, "capacity": capacity,
        "active_sequences": sequences.filter(status=SequenceStatus.ACTIVE).count(), "week": days,
    }


def _mailboxes(mailboxes, now):
    start, end = _day_bounds(now)
    cap = SendSettings.load().mailbox_daily_cap
    sent = dict(OutboundMessage.objects.filter(mailbox__in=mailboxes, status=OutboundStatus.SENT, sent_at__gte=start,
                                               sent_at__lt=end).values_list("mailbox_id").annotate(n=Count("id")))
    rows = []
    for box in mailboxes.order_by("-is_active", "email_address"):
        if box.paused_at:
            state, note = "PAUSED", box.pause_reason
        elif not box.is_active:
            state, note = "OFF", ""
        elif box.imap_error_code:
            state, note = "RECEIVE_ERROR", box.imap_error_detail or box.imap_error_code
        else:
            state, note = "OK", ""
        rows.append({"id": str(box.pk), "email": box.email_address, "name": box.display_name, "state": state,
                     "note": note[:160], "sent_today": sent.get(box.pk, 0), "daily_limit": min(box.daily_limit, cap),
                     "checked_at": box.imap_checked_at})
    return rows


def _jobs(companies, employee):
    return {
        "verifying": companies.filter(verify_status__in=[VerifyStatus.PENDING, VerifyStatus.RUNNING]).count(),
        "generating": Sequence.objects.filter(status=SequenceStatus.DRAFTING).count()
        + companies.filter(contacts__generate_status__in=[VerifyStatus.PENDING, VerifyStatus.RUNNING]).count(),
        "searching": SearchRun.objects.filter(status__in=[SearchRunStatus.QUEUED, SearchRunStatus.RUNNING]).count(),
        "assistant": AssistantMessage.objects.filter(thread__employee=employee,
                                                     status__in=[AssistantStatus.QUEUED, AssistantStatus.RUNNING]).count(),
    }


def _assistant(employee):
    threads = AssistantThread.objects.filter(employee=employee).select_related("company").order_by("-updated_at")[:4]
    return [{"id": str(item.pk), "title": item.title, "scenario": item.scenario, "updated_at": item.updated_at} for item in threads]


def review_total(*, employee, see_all: bool) -> int:
    """菜单角标：等人审核的开发信，范围和「开发信审核」列表一致。"""
    sequences = Sequence.objects.filter(status=SequenceStatus.PENDING_REVIEW)
    return (sequences if see_all else sequences.filter(owner_employee=employee)).count()


def summary(*, employee, see_all: bool, now=None) -> dict:
    now = now or timezone.now()
    companies = LeadCompany.objects.filter(archived_at__isnull=True)
    sequences = Sequence.objects.all()
    links = InboundLink.objects.all()
    mailboxes = Mailbox.objects.all()
    if not see_all:
        companies = companies.filter(owner_employee=employee)
        sequences = sequences.filter(owner_employee=employee)
        links = links.filter(owner_employee=employee)
        mailboxes = mailboxes.filter(owner_employee=employee)
    return {
        "scope": "all" if see_all else "mine",
        "name": employee.display_name,
        "now": now,
        "replies": _replies(links),
        "review": _review(sequences),
        "leads": _leads(companies, now),
        "sending": _sending(mailboxes, sequences, now),
        "mailboxes": _mailboxes(mailboxes, now),
        "jobs": _jobs(companies, employee),
        "assistant": _assistant(employee),
    }
