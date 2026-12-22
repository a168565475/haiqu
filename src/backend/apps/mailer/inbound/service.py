"""收信（M4）：按邮箱轮流读新邮件 → 解析 → 分类 → 对上我们发的信 → 退信 / 退订 / 投诉进禁止发送名单。

客户回信后停发开发信、通知业务员由获客模块订阅 ``inbound_received`` 完成，发信模块不依赖获客模块。
同一封信（同一邮箱 + Message-ID）只处理一次；读信不改邮箱里的任何东西。
"""
import hashlib
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from ..credentials import CredentialError, decrypt_password
from ..models import ClassifiedBy, InboundCategory, InboundMessage, Mailbox, OutboundMessage, Suppression, SuppressionReason
from ..safety import OutboundBlocked, check_inbound_allowed
from ..signals import inbound_received
from ..transport.base import FetchError, ImapEndpoint, InboundRaw
from ..transport.registry import get_mail_fetcher
from .classify import Classification, classify
from .parse import ParsedEmail, parse_email

TEMPORARY_BOUNCE_LIMIT = 3
TRUNCATED_NOTE = "（邮件太大，后面的附件名没有读取）"
SUPPRESSION_FOR = {
    InboundCategory.UNSUBSCRIBE: (SuppressionReason.UNSUBSCRIBE, "对方回信要求不再发信"),
    InboundCategory.COMPLAINT: (SuppressionReason.COMPLAINT, "对方投诉（标为垃圾邮件）"),
}
NEEDS_MATCH = {InboundCategory.REPLY, InboundCategory.AUTO_REPLY, InboundCategory.UNSUBSCRIBE,
               InboundCategory.BOUNCE, InboundCategory.COMPLAINT}


@dataclass
class CheckResult:
    new_messages: int = 0
    error_code: str = ""
    error_detail: str = ""


def endpoint_for(mailbox: Mailbox) -> ImapEndpoint:
    check_inbound_allowed(mailbox.imap_host, mailbox.imap_security)
    return ImapEndpoint(host=mailbox.imap_host, port=mailbox.imap_port, username=mailbox.username or mailbox.email_address,
                        password=decrypt_password(mailbox.password_ciphertext) if mailbox.password_ciphertext else "",
                        security=mailbox.imap_security)


# ── 读信 ──

def claim_next_mailbox(now) -> Mailbox | None:
    """取一个到点该读的邮箱，并把它的下次读信时间往后推（多个 worker 不会同时读同一个邮箱）。"""
    from ..models import SendSettings

    interval = timedelta(minutes=SendSettings.load().imap_interval_minutes)
    due = (Mailbox.objects.filter(imap_enabled=True).exclude(imap_host="")
           .filter(Q(imap_next_check_at__isnull=True) | Q(imap_next_check_at__lte=now))
           .order_by(F("imap_next_check_at").asc(nulls_first=True)))
    for mailbox in due[:5]:
        claimed = Mailbox.objects.filter(pk=mailbox.pk, imap_next_check_at=mailbox.imap_next_check_at).update(
            imap_next_check_at=now + interval)
        if claimed:
            mailbox.imap_next_check_at = now + interval
            return mailbox
    return None


def check_mailbox(mailbox: Mailbox, fetcher=None, now=None) -> CheckResult:
    now = now or timezone.now()
    fetcher = fetcher or get_mail_fetcher()
    fields = {"imap_checked_at": now}
    result = CheckResult()

    def receive(uidvalidity: str, raw: InboundRaw) -> None:
        if store_message(mailbox, raw) is not None:
            result.new_messages += 1
        # 读完一封记一次进度：中途断开或进程被重启，下次从这封后面接着读，不会从头再来
        Mailbox.objects.filter(pk=mailbox.pk).update(imap_uidvalidity=uidvalidity, imap_last_uid=raw.uid)

    try:
        endpoint = endpoint_for(mailbox)
        fetched = fetcher.fetch(endpoint, uidvalidity=mailbox.imap_uidvalidity, last_uid=mailbox.imap_last_uid,
                                since=(now - timedelta(days=settings.OUTREACH_IMAP_FIRST_DAYS)).date(), on_message=receive)
    except (FetchError, OutboundBlocked) as exc:
        result.error_code, result.error_detail = exc.code, str(exc)[:500]
    except CredentialError as exc:
        result.error_code, result.error_detail = "PASSWORD_DECRYPT_FAILED", f"邮箱密码解不开（密钥换过？）：{exc}"[:500]
    else:
        fields.update(imap_uidvalidity=fetched.uidvalidity, imap_last_uid=fetched.last_uid)
        if fetched.has_more:
            fields["imap_next_check_at"] = now  # 还有没读完的，下一轮接着读
    fields.update(imap_error_code=result.error_code, imap_error_detail=result.error_detail)
    Mailbox.objects.filter(pk=mailbox.pk).update(**fields)
    return result


def process_inbox(owner_id, now=None) -> bool:
    """worker 每轮调用：读一个到点的邮箱。"""
    now = now or timezone.now()
    mailbox = claim_next_mailbox(now)
    if mailbox is None:
        return False
    check_mailbox(mailbox, now=now)
    return True


# ── 单封处理 ──

def _message_id(parsed: ParsedEmail, raw: InboundRaw) -> str:
    if parsed.message_id:
        return parsed.message_id[:300]
    return f"<sha256-{hashlib.sha256(raw.raw_bytes).hexdigest()[:40]}@no-message-id>"


def _match_outbound(parsed: ParsedEmail, counterpart: str) -> OutboundMessage | None:
    ids = [item for item in [parsed.original_message_id, parsed.in_reply_to, *reversed(parsed.references)] if item]
    if ids:
        found = {m.message_id: m for m in OutboundMessage.objects.filter(message_id__in=ids)}
        for item in ids:
            if item in found:
                return found[item]
    if counterpart:
        return (OutboundMessage.objects.filter(to_address=counterpart, sent_at__isnull=False)
                .order_by("-sent_at").first())
    return None


def _suppress(email: str, reason: str, detail: str, inbound: InboundMessage) -> str:
    if not email:
        return "没找到对应的邮箱地址，没有加入禁止发送名单"
    existing = Suppression.objects.filter(email=email).first()
    if existing:
        return f"{email} 已在禁止发送名单里"
    Suppression.objects.create(email=email, reason=reason, detail=detail[:500], source_system="inbound",
                               external_id=str(inbound.pk))
    return f"已把 {email} 加入禁止发送名单（{SuppressionReason(reason).label}）"


def apply_actions(inbound: InboundMessage) -> str:
    """按分类做发信模块这边的处理，返回说明。获客模块随后补充它的处理（停发、通知）。"""
    category = inbound.category
    if category in SUPPRESSION_FOR:
        reason, detail = SUPPRESSION_FOR[category]
        return _suppress(inbound.counterpart_email, reason, f"{detail}：{inbound.subject[:100]}", inbound)
    if category == InboundCategory.BOUNCE:
        if inbound.bounce_permanent:
            return _suppress(inbound.counterpart_email, SuppressionReason.HARD_BOUNCE,
                             f"永久退信 {inbound.bounce_status} {inbound.bounce_diagnostic}".strip(), inbound)
        count = InboundMessage.objects.filter(category=InboundCategory.BOUNCE, counterpart_email=inbound.counterpart_email) \
            .exclude(bounce_permanent=True).exclude(counterpart_email="").count()
        if inbound.counterpart_email and count >= TEMPORARY_BOUNCE_LIMIT:
            return _suppress(inbound.counterpart_email, SuppressionReason.HARD_BOUNCE,
                             f"临时退信已 {count} 次（最近：{inbound.bounce_diagnostic or inbound.bounce_status}）", inbound)
        return f"临时退信，只记录（这个邮箱第 {count} 次；满 {TEMPORARY_BOUNCE_LIMIT} 次才加入禁止发送名单）"
    return ""


def _classify(mailbox: Mailbox, parsed: ParsedEmail) -> Classification:
    own_addresses = set(Mailbox.objects.values_list("email_address", flat=True))
    found = classify(parsed)
    if found.category != InboundCategory.BOUNCE and parsed.from_address in own_addresses:
        return Classification(InboundCategory.OTHER, "我们自己的邮箱发来的", parsed.from_address)
    return found


@transaction.atomic
def store_message(mailbox: Mailbox, raw: InboundRaw) -> InboundMessage | None:
    parsed = parse_email(raw.raw_bytes)
    message_id = _message_id(parsed, raw)
    if InboundMessage.objects.filter(mailbox=mailbox, message_id=message_id).exists():
        return None
    found = _classify(mailbox, parsed)
    outbound = _match_outbound(parsed, found.counterpart) if found.category in NEEDS_MATCH else None
    category, reason = found.category, found.reason
    if category in NEEDS_MATCH and outbound is None:
        category, reason = InboundCategory.OTHER, f"{found.reason}，但对不上我们发过的信，不做自动处理"
    counterpart = found.counterpart or (outbound.to_address if outbound else "")
    attachment_names = parsed.attachment_names[:50] + ([TRUNCATED_NOTE] if raw.truncated else [])
    try:
        with transaction.atomic():
            inbound = InboundMessage.objects.create(
                mailbox=mailbox, message_id=message_id, in_reply_to=parsed.in_reply_to[:300],
                references=" ".join(parsed.references)[:5000], imap_uid=raw.uid, from_address=parsed.from_address[:254],
                from_name=parsed.from_name, to_address=", ".join(parsed.to_addresses)[:500], subject=parsed.subject,
                text_body=parsed.text, attachment_names=attachment_names,
                received_at=raw.received_at or parsed.date or timezone.now(), category=category,
                classified_by=ClassifiedBy.RULE, classify_reason=reason[:300], counterpart_email=counterpart[:254],
                outbound_message=outbound, bounce_status=found.bounce_status, bounce_permanent=found.bounce_permanent,
                bounce_diagnostic=found.bounce_diagnostic[:500],
            )
    except IntegrityError:
        return None  # 另一个 worker 同时存了这封
    inbound.action_taken = apply_actions(inbound)[:300]
    inbound.save(update_fields=["action_taken", "updated_at"])
    if outbound is not None and outbound.mailbox_id and category in (InboundCategory.BOUNCE, InboundCategory.COMPLAINT):
        from ..health import check_mailbox_health
        check_mailbox_health(outbound.mailbox)
    transaction.on_commit(lambda: inbound_received.send(sender=InboundMessage, inbound_id=inbound.pk))
    return inbound


@transaction.atomic
def reclassify(inbound: InboundMessage, category: str, *, by: str = ClassifiedBy.MANUAL, reason: str = "人工改分类",
               notify: bool = True) -> InboundMessage:
    """改分类（人工，或 AI 复核）：按新分类重新处理（进禁止发送名单等）。已经做过的处理不撤销。"""
    inbound = InboundMessage.objects.select_for_update().get(pk=inbound.pk)
    if not inbound.counterpart_email:
        inbound.counterpart_email = inbound.from_address
    inbound.category, inbound.classified_by, inbound.classify_reason = category, by, reason[:300]
    action = apply_actions(inbound)
    who = "人工" if by == ClassifiedBy.MANUAL else "AI"
    inbound.action_taken = "；".join(
        item for item in [inbound.action_taken, f"{who}改为「{InboundCategory(category).label}」", action] if item)[:300]
    inbound.save()
    if notify:
        transaction.on_commit(lambda: inbound_received.send(sender=InboundMessage, inbound_id=inbound.pk, manual=True))
    return inbound
