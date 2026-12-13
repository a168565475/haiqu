"""发件地址健康检查（M6-T4）：退信率过高或收到投诉时自动暂停这个发件地址。

规则（M6-Q6）：
- 最近 24 小时收到投诉 → 暂停；
- 最近 24 小时至少发了 OUTREACH_PAUSE_MIN_SENT 封，且硬退信率超过 OUTREACH_PAUSE_BOUNCE_RATE → 暂停。
暂停后排队的信原样保留（每小时顺延一次），人工在「发信设置」点「恢复」后继续发。
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import InboundCategory, InboundMessage, Mailbox, OutboundMessage, OutboundStatus


def recent_counts(mailbox: Mailbox, now=None, hours: int = 24) -> dict:
    now = now or timezone.now()
    since = now - timedelta(hours=hours)
    sent = OutboundMessage.objects.filter(mailbox=mailbox, status=OutboundStatus.SENT, sent_at__gte=since).count()
    inbound = InboundMessage.objects.filter(outbound_message__mailbox=mailbox, received_at__gte=since)
    rejected = OutboundMessage.objects.filter(mailbox=mailbox, status=OutboundStatus.FAILED, error_code="RECIPIENT_REJECTED",
                                              updated_at__gte=since).count()
    bounced = inbound.filter(category=InboundCategory.BOUNCE, bounce_permanent=True).count() + rejected
    complaints = inbound.filter(category=InboundCategory.COMPLAINT).count()
    return {"sent": sent + rejected, "bounced": bounced, "complaints": complaints}  # 当场拒收的也算发过


def pause_reason(counts: dict) -> str:
    if counts["complaints"]:
        return f"最近 24 小时收到 {counts['complaints']} 封投诉"
    sent, bounced = counts["sent"], counts["bounced"]
    if sent >= settings.OUTREACH_PAUSE_MIN_SENT and bounced / sent > settings.OUTREACH_PAUSE_BOUNCE_RATE:
        return f"最近 24 小时硬退信率 {bounced / sent:.0%}（{bounced} / {sent}），超过 {settings.OUTREACH_PAUSE_BOUNCE_RATE:.0%}"
    return ""


@transaction.atomic
def check_mailbox_health(mailbox: Mailbox, now=None) -> str:
    """检查并在需要时暂停；返回暂停原因（没暂停返回空）。已暂停的不重复处理。"""
    now = now or timezone.now()
    mailbox = Mailbox.objects.select_for_update().get(pk=mailbox.pk)
    if mailbox.paused_at:
        return mailbox.pause_reason
    reason = pause_reason(recent_counts(mailbox, now))
    if reason:
        mailbox.paused_at, mailbox.pause_reason = now, reason[:300]
        mailbox.save(update_fields=["paused_at", "pause_reason", "updated_at"])
    return reason
