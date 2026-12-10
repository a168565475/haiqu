"""试运行统计（M6-T4）：按天、按发件地址统计发出、硬退信、退订、回信、有兴趣、投诉。"""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.mailer.models import InboundCategory, InboundMessage, OutboundMessage, OutboundStatus, Suppression, SuppressionReason

from .models import InboundLink, ReplyLabel

FIELDS = ("sent", "rejected", "bounced", "unsubscribed", "replied", "interested", "complaints")
INTERESTED = (ReplyLabel.INTERESTED, ReplyLabel.QUESTION)


def daily_stats(days: int = 14, now=None) -> list[dict]:
    now = now or timezone.now()
    tz = timezone.get_current_timezone()
    start = timezone.localtime(now).date() - timedelta(days=days - 1)
    since = now - timedelta(days=days + 1)
    rows: dict[tuple, dict] = defaultdict(lambda: dict.fromkeys(FIELDS, 0))

    def add(queryset, date_field, mailbox_field, key):
        for item in (queryset.annotate(day=TruncDate(date_field, tzinfo=tz)).values("day", mailbox_field)
                     .annotate(n=Count("id"))):
            if item["day"] and item["day"] >= start and item[mailbox_field]:
                rows[(item["day"], item[mailbox_field])][key] += item["n"]

    add(OutboundMessage.objects.filter(status=OutboundStatus.SENT, sent_at__gte=since), "sent_at", "mailbox_id", "sent")
    add(OutboundMessage.objects.filter(status=OutboundStatus.FAILED, error_code="RECIPIENT_REJECTED", updated_at__gte=since),
        "updated_at", "mailbox_id", "rejected")  # 发信时当场拒收：算发过，也算硬退信
    inbound = InboundMessage.objects.filter(received_at__gte=since, outbound_message__isnull=False)
    mb = "outbound_message__mailbox_id"
    add(inbound.filter(category=InboundCategory.BOUNCE, bounce_permanent=True), "received_at", mb, "bounced")
    add(inbound.filter(category=InboundCategory.REPLY), "received_at", mb, "replied")
    add(inbound.filter(category=InboundCategory.COMPLAINT), "received_at", mb, "complaints")
    add(inbound.filter(category=InboundCategory.UNSUBSCRIBE), "received_at", mb, "unsubscribed")
    add(InboundLink.objects.filter(inbound__received_at__gte=since, ai_label__in=INTERESTED,
                                   inbound__outbound_message__isnull=False),
        "inbound__received_at", "inbound__outbound_message__mailbox_id", "interested")
    # 点退订链接的：令牌对回发出的那封信
    clicks = Suppression.objects.filter(reason=SuppressionReason.UNSUBSCRIBE, source_system="unsubscribe_link",
                                        created_at__gte=since).values_list("external_id", "created_at")
    tokens = dict(clicks)
    if tokens:
        for token, mailbox_id in OutboundMessage.objects.filter(unsubscribe_token__in=list(tokens)).values_list(
                "unsubscribe_token", "mailbox_id"):
            day = timezone.localtime(tokens[str(token)], tz).date()
            if day >= start and mailbox_id:
                rows[(day, mailbox_id)]["unsubscribed"] += 1
    for counts in rows.values():
        counts["bounced"] += counts["rejected"]
    result = []
    for (day, mailbox_id), counts in sorted(rows.items(), key=lambda item: (item[0][0], str(item[0][1])), reverse=True):
        sent = counts["sent"] + counts["rejected"]
        result.append({"date": day.isoformat(), "mailbox_id": str(mailbox_id), **counts,
                       "bounce_rate": round(counts["bounced"] / sent, 4) if sent else None,
                       "reply_rate": round(counts["replied"] / sent, 4) if sent else None})
    return result
