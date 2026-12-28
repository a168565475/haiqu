"""标「不合适」（M8-T4）：这家不再写开发信，可以恢复；指令搜索下次把这些例子告诉 AI，避开同类。普通搜索不带。

记忆是全公司共用的（谁标的都算），但只交给 AI，页面上业务员仍然只看得到自己的客户。
"""
from collections import Counter

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (
    OPEN_SEQUENCE_STATUSES, CandidateResult, ContactLookupStatus, LeadCompany, LeadStatus, SearchCandidate, SearchRun, Sequence,
    SequenceStatus, UnfitReason, VerifyStatus,
)

NOTE_MAX = 100
EXAMPLES = 10
# 给 AI 的说法；「已在合作」不在里面：只排除这一家，不影响同类
REASONS_EN = {
    UnfitReason.PEER: "a factory that makes the same products as us",
    UnfitReason.TOO_SMALL: "too small",
    UnfitReason.UNRELATED: "does not sell related products",
    UnfitReason.OTHER: "other",
}


def _fail(message: str):
    raise ValidationError({"detail": [message]})


def check(company: LeadCompany, reason: str, note: str = "") -> None:
    """现在能不能标；只看不改。"""
    if reason == UnfitReason.OTHER and not note:
        raise ValidationError({"note": ["选「其他」要写一句原因。"]})
    if company.contacts.filter(generate_status__in=[VerifyStatus.PENDING, VerifyStatus.RUNNING]).exists():
        _fail("这家正在写开发信，等写完再标。")
    letters = set(Sequence.objects.filter(contact__company=company, status__in=OPEN_SEQUENCE_STATUSES).values_list("status", flat=True))
    if letters & {SequenceStatus.ACTIVE, SequenceStatus.PAUSED}:
        _fail("这家的开发信还没发完，先停止那组再标。")
    if letters:
        _fail("这家有待审核的开发信，先放弃那组再标。")


@transaction.atomic
def mark(*, company: LeadCompany, reason: str, note: str = "", employee=None) -> LeadCompany:
    company = LeadCompany.objects.select_for_update().get(pk=company.pk)
    note = " ".join((note or "").split())[:NOTE_MAX]
    check(company, reason, note)
    company.contact_lookups.filter(auto=True, status=ContactLookupStatus.QUEUED).update(
        status=ContactLookupStatus.FAILED, finished_at=timezone.now(), error="标了不合适，不查了")
    company.status, company.unfit_reason, company.unfit_note = LeadStatus.DISQUALIFIED, reason, note
    company.unfit_by_employee, company.unfit_at = employee, timezone.now()
    company.save(update_fields=["status", "unfit_reason", "unfit_note", "unfit_by_employee", "unfit_at", "updated_at"])
    return company


@transaction.atomic
def restore(*, company: LeadCompany) -> LeadCompany:
    company = LeadCompany.objects.select_for_update().get(pk=company.pk)
    if company.status == LeadStatus.DISQUALIFIED:
        company.status = LeadStatus.NEW
    company.unfit_reason, company.unfit_note, company.unfit_by_employee, company.unfit_at = "", "", None, None
    company.save(update_fields=["status", "unfit_reason", "unfit_note", "unfit_by_employee", "unfit_at", "updated_at"])
    return company


# ── 交给指令搜索 ──

def _words(text: str) -> set[str]:
    return {word.strip().lower() for word in text.split(",") if word.strip()}


def _same_kind(run: SearchRun) -> list[LeadCompany]:
    """同一个国家，或者当初是搜同一个品类搜来的；最近标的在前。"""
    companies = list(LeadCompany.objects.filter(unfit_reason__in=list(REASONS_EN), archived_at__isnull=True).order_by("-unfit_at"))
    wanted, searched = _words(run.product), {}
    for company_id, product in SearchCandidate.objects.filter(company__in=companies, result=CandidateResult.CREATED) \
            .values_list("company_id", "run__product"):
        searched.setdefault(company_id, set()).update(_words(product))
    return [company for company in companies if company.country_code == run.market or wanted & searched.get(company.pk, set())]


def prompt_lines(run: SearchRun) -> list[str]:
    companies = _same_kind(run)
    if not companies:
        return []
    counts = Counter(company.unfit_reason for company in companies)
    lines = ["COMPANIES OUR SALES TEAM REJECTED: learn from them what kind of company to avoid, and skip others of the same kind. "
             "Never return these companies and never mention them in your answer.",
             "- Reasons so far: " + "; ".join(f"{REASONS_EN[reason]}: {number}" for reason, number in counts.most_common())]
    for company in companies[:EXAMPLES]:
        place = ", ".join(part for part in (company.country_code, company.website_domain) if part)
        note = f" (Chinese note: {company.unfit_note})" if company.unfit_note else ""
        lines.append(f"- {company.name} ({place}): {REASONS_EN[company.unfit_reason]}{note}")
    return lines
