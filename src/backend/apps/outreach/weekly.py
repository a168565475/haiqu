"""每周简报：上周（周一到周日）发了多少开发信、谁回了、哪些市场 / 公司类型 / 品类 / 来源有反应，AI 写总结和下周去哪搜。

- 全团队一份。每周一 8 点后后台自动生成上周的；主管可以手动「重新生成」。
- 只用数据库里的数字，AI 只负责读数字写结论；样本小的时候让它别下大结论。
"""
import logging
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db import IntegrityError
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.ai_gateway.llm.base import LLMError, LLMRequest
from apps.ai_gateway.models import LLMCallLog
from apps.ai_gateway.registry import get_llm_client
from apps.mailer.models import InboundCategory, OutboundStatus

from .models import (Draft, InboundLink, LeadCompany, LeadGrade, ReplyLabel, SearchRun, SearchRunStatus, Sequence,
                     SequenceStatus, WeeklyReport)

logger = logging.getLogger(__name__)

TASK = "outreach.weekly_report"
VERSION = "weekly-1"
AUTO_HOUR = 8
TREND_WEEKS = 4
HOT = (ReplyLabel.INTERESTED, ReplyLabel.QUESTION)
DIMENSIONS = [("country", "国家"), ("company_type", "公司类型"), ("product", "品类"), ("source", "来源")]

SYSTEM = """You write the weekly outreach report for the sales manager of a Chinese outdoor-furniture manufacturer (B2B cold email to
overseas importers, brands, retailers). Write in simple Chinese. Use only the numbers given. Numbers are small: never claim a trend
from fewer than about 20 first emails or 3 replies in a group — say the sample is too small instead.
summary_zh: 2-3 sentences on how last week went.
findings: up to 5 short concrete observations (which markets / company types / product categories / sources reply or not, bounce or
unsubscribe problems, review backlog), each one sentence with the numbers.
next_searches: up to 5 suggestions where to search for new customers next week (market = ISO country code, product in English as a
short product phrase, buyer_type in English such as "outdoor furniture importer"), each with reason_zh based on the numbers or on
what interested customers said. Prefer doubling down on what got replies; suggest one new market only if there is a reason."""

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["summary_zh", "findings", "next_searches"],
    "properties": {
        "summary_zh": {"type": "string"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "next_searches": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["market", "product", "buyer_type", "reason_zh"],
            "properties": {"market": {"type": "string"}, "product": {"type": "string"}, "buyer_type": {"type": "string"},
                           "reason_zh": {"type": "string"}}}},
    },
}


def last_week_start(now=None) -> date:
    today = timezone.localtime(now or timezone.now()).date()
    return today - timedelta(days=today.weekday() + 7)


def _bounds(week_start: date, weeks: int = 1):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(week_start, time.min), tz)
    return start, start + timedelta(days=7 * weeks)


def _source(company: LeadCompany) -> str:
    if company.source_channel_id:
        return company.source_channel.name
    if company.import_batch_id:
        return "名单导入"
    if company.source_system:
        return "老系统"
    return "手动添加"


def _keys(company: LeadCompany | None, dimension: str) -> list[str]:
    if company is None:
        return ["（没对上公司）"]
    if dimension == "country":
        return [company.country_code or "未知"]
    if dimension == "company_type":
        return [company.get_company_type_display()]
    if dimension == "product":
        return [str(p).strip().lower() for p in (company.product_categories or [])[:3] if str(p).strip()] or ["未知"]
    return [_source(company)]


def _letters(start, end):
    return (Draft.objects.filter(outbound_message__status=OutboundStatus.SENT, outbound_message__sent_at__gte=start,
                                 outbound_message__sent_at__lt=end)
            .select_related("outbound_message", "sequence__contact__company__source_channel"))


def _replies(start, end):
    return (InboundLink.objects.filter(inbound__received_at__gte=start, inbound__received_at__lt=end)
            .select_related("inbound", "company__source_channel"))


def _breakdown(firsts, replies, firsts_trend, replies_trend) -> dict:
    result = {}
    for dimension, _ in DIMENSIONS:
        rows = defaultdict(lambda: {"contacted": 0, "replies": 0, "hot": 0, "contacted_4w": 0, "replies_4w": 0})
        for draft in firsts:
            for key in _keys(draft.sequence.contact.company, dimension):
                rows[key]["contacted"] += 1
        for draft in firsts_trend:
            for key in _keys(draft.sequence.contact.company, dimension):
                rows[key]["contacted_4w"] += 1
        for link in replies:
            for key in _keys(link.company, dimension):
                rows[key]["replies"] += 1
                rows[key]["hot"] += link.ai_label in HOT
        for link in replies_trend:
            for key in _keys(link.company, dimension):
                rows[key]["replies_4w"] += 1
        ordered = sorted(rows.items(), key=lambda kv: (-kv[1]["replies"], -kv[1]["contacted"], -kv[1]["contacted_4w"], kv[0]))
        result[dimension] = [{"key": key, **values} for key, values in ordered[:15]]
    return result


def compute(week_start: date) -> dict:
    start, end = _bounds(week_start)
    trend_start = start - timedelta(days=7 * (TREND_WEEKS - 1))
    letters = list(_letters(start, end))
    firsts = [d for d in letters if d.step_number == 1]
    firsts_trend = [d for d in _letters(trend_start, end) if d.step_number == 1]
    links = list(_replies(start, end))
    customer = [link for link in links if link.inbound.category == InboundCategory.REPLY]
    customer_trend = [link for link in _replies(trend_start, end) if link.inbound.category == InboundCategory.REPLY]
    labels = defaultdict(int)
    for link in customer:
        labels[link.ai_label or "UNREAD"] += 1
    new_companies = LeadCompany.objects.filter(created_at__gte=start, created_at__lt=end)
    runs = SearchRun.objects.filter(created_at__gte=start, created_at__lt=end, status=SearchRunStatus.DONE)
    cost = LLMCallLog.objects.filter(created_at__gte=start, created_at__lt=end).aggregate(n=Sum("cost_usd"))["n"]
    return {
        "week_start": week_start.isoformat(), "week_end": (week_start + timedelta(days=6)).isoformat(),
        "totals": {
            "sent": len(letters), "first": len(firsts), "followups": len(letters) - len(firsts),
            "opened": sum(1 for d in letters if d.outbound_message.opened_at),
            "open_tracked": sum(1 for d in letters if d.outbound_message.open_tracked),
            "replies": len(customer), "hot": sum(labels[label] for label in HOT),
            "interested": labels[ReplyLabel.INTERESTED], "question": labels[ReplyLabel.QUESTION],
            "not_interested": labels[ReplyLabel.NOT_INTERESTED],
            "auto_replies": sum(1 for link in links if link.inbound.category == InboundCategory.AUTO_REPLY),
            "bounces": sum(1 for link in links if link.inbound.category == InboundCategory.BOUNCE),
            "unsubscribes": sum(1 for link in links if link.inbound.category in (InboundCategory.UNSUBSCRIBE, InboundCategory.COMPLAINT)),
            "replied_by_us": sum(1 for link in customer if link.reply_message_id),
            "new_companies": new_companies.count(),
            "new_ab": new_companies.filter(grade__in=[LeadGrade.A, LeadGrade.B]).count(),
            "searches": runs.count(),
            "pending_review": Sequence.objects.filter(status=SequenceStatus.PENDING_REVIEW).count(),
            "unhandled_hot": InboundLink.objects.filter(handled_at__isnull=True, ai_label__in=HOT).count(),
            "ai_cost_usd": float(cost) if cost is not None else 0.0,
            "first_4w": len(firsts_trend), "replies_4w": len(customer_trend),
        },
        "breakdown": _breakdown(firsts, customer, firsts_trend, customer_trend),
        "hot_replies": [{
            "company": link.company.name if link.company_id else link.inbound.from_address,
            "country": link.company.country_code if link.company_id else "",
            "label": link.get_ai_label_display(), "summary_zh": link.ai_summary_zh[:200],
        } for link in customer if link.ai_label in HOT][:15],
        "searched": sorted({f"{run.market} · {run.product or '找同类'}" for run in runs})[:20],
    }


def _prompt(stats: dict) -> str:
    t = stats["totals"]
    lines = [f"Week {stats['week_start']} to {stats['week_end']}",
             f"Emails sent {t['sent']} (first emails {t['first']}, follow-ups {t['followups']}); opened {t['opened']} of "
             f"{t['open_tracked']} tracked; customer replies {t['replies']} (interested {t['interested']}, questions "
             f"{t['question']}, not interested {t['not_interested']}); auto-replies {t['auto_replies']}; bounces {t['bounces']}; "
             f"unsubscribes/complaints {t['unsubscribes']}; we answered {t['replied_by_us']} replies from the ERP.",
             f"Last {TREND_WEEKS} weeks: first emails {t['first_4w']}, customer replies {t['replies_4w']}.",
             f"New companies {t['new_companies']} (A/B {t['new_ab']}); searches run {t['searches']}; waiting for review now "
             f"{t['pending_review']}; hot replies not handled now {t['unhandled_hot']}."]
    for dimension, label in DIMENSIONS:
        rows = stats["breakdown"][dimension]
        if rows:
            lines.append(f"\nBY {dimension.upper()} ({label}) — key: first emails this week / replies / hot replies / "
                         f"first emails {TREND_WEEKS}w / replies {TREND_WEEKS}w")
            lines += [f"- {r['key']}: {r['contacted']} / {r['replies']} / {r['hot']} / {r['contacted_4w']} / {r['replies_4w']}"
                      for r in rows]
    if stats["hot_replies"]:
        lines.append("\nINTERESTED OR ASKING CUSTOMERS")
        lines += [f"- {r['company']} ({r['country'] or '-'}), {r['label']}: {r['summary_zh']}" for r in stats["hot_replies"]]
    if stats["searched"]:
        lines.append("\nSEARCHED LAST WEEK: " + "; ".join(stats["searched"]))
    return "\n".join(lines)


def generate(week_start: date, *, employee=None, llm=None) -> WeeklyReport:
    if week_start.weekday() != 0:
        raise ValidationError({"week_start": ["要从周一开始。"]})
    if week_start > last_week_start() + timedelta(days=7):
        raise ValidationError({"week_start": ["这周还没开始。"]})
    stats = compute(week_start)
    report, _ = WeeklyReport.objects.get_or_create(week_start=week_start)
    report.stats, report.generated_by_employee = stats, employee
    started = timezone.now()
    try:
        response = (llm or get_llm_client()).complete_json(LLMRequest(
            task=TASK, system=SYSTEM, user=_prompt(stats), schema=SCHEMA, prompt_version=VERSION, max_tokens=2500))
    except LLMError as exc:
        report.error = f"AI 总结没写成：{exc}"[:300]
        report.save()
        return report
    data = response.data
    report.summary_zh = str(data.get("summary_zh") or "")[:1000]
    report.findings = [str(item)[:300] for item in (data.get("findings") or []) if str(item).strip()][:5]
    report.next_searches = [{
        "market": str(item.get("market") or "").upper()[:2], "product": str(item.get("product") or "")[:100],
        "buyer_type": str(item.get("buyer_type") or "")[:100], "reason_zh": str(item.get("reason_zh") or "")[:300],
    } for item in (data.get("next_searches") or []) if isinstance(item, dict) and item.get("product")][:5]
    report.error = ""
    report.cost_usd = LLMCallLog.objects.filter(task=TASK, created_at__gte=started).aggregate(n=Sum("cost_usd"))["n"]
    report.save()
    return report


def process_next(owner_id, now=None, llm=None) -> bool:
    """每周一 8 点后自动生成上周的（只生成一次）。"""
    now = now or timezone.now()
    local = timezone.localtime(now)
    if local.weekday() != 0 or local.hour < AUTO_HOUR:
        return False
    week = last_week_start(now)
    if WeeklyReport.objects.filter(week_start=week).exists():
        return False
    try:
        WeeklyReport.objects.create(week_start=week)  # 先占位，几个 worker 同时跑也只生成一次
    except IntegrityError:
        return False
    try:
        generate(week, llm=llm)
    except Exception as exc:  # noqa: BLE001
        logger.exception("每周简报生成失败")
        WeeklyReport.objects.filter(week_start=week).update(error=f"生成失败：{exc}"[:300])
    return True
