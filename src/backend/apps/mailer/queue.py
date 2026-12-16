"""发送队列：排队、发送前检查、发送、记录结果。

每轮 worker 调用 ``process_next`` 处理一封到期的信：
1. 收件人在禁止发送名单、发件地址缺失或停用 → 已拦截，不发。
2. 不在收件人工作时间、超过当天全系统或该发件地址上限、离该地址上一封太近 → 顺延，不算失败。
3. 发送：临时错误按 5 分钟 / 30 分钟 / 2 小时重试，再失败标记失败；永久错误直接失败。
4. worker 在「发送中」崩溃：无法知道对方是否已收到，租约过期后标记失败（结果未知），不自动重发。
"""
import html as html_lib
import random
from datetime import datetime, time, timedelta
from uuid import UUID, uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from . import changyou, quoting
from .credentials import CredentialError, decrypt_password
from .models import Mailbox, OutboundMessage, OutboundStatus, SendChannel, SendSettings, Suppression, SuppressionReason
from .safety import OutboundBlocked
from .holidays import holiday_name
from .send_window import next_window_start, recipient_timezone
from .signals import message_finished
from .transport.base import MailSender, OutboundEmail, SmtpEndpoint
from .transport.registry import get_mail_sender

LEASE = timedelta(minutes=5)
RETRY_DELAYS = (timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2))
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1


FINAL_STATUSES = {OutboundStatus.SENT, OutboundStatus.BLOCKED, OutboundStatus.FAILED}


def unsubscribe_url(message: OutboundMessage) -> str:
    base = settings.OUTREACH_PUBLIC_BASE_URL.rstrip("/")
    return f"{base}/api/v1/outreach/unsubscribe/{message.unsubscribe_token}/"


def open_pixel_url(message: OutboundMessage) -> str:
    base = settings.OUTREACH_PUBLIC_BASE_URL.rstrip("/")
    return f"{base}/api/v1/outreach/o/{message.unsubscribe_token}.gif"


def text_to_html(text: str) -> str:
    """纯文本信转成最简单的 HTML（只用于打开追踪），段落和换行照原样。"""
    paragraphs = [p for p in html_lib.escape(text).split("\n\n") if p.strip()]
    return "".join(f'<p style="margin:0 0 1em">{p.replace(chr(10), "<br>")}</p>' for p in paragraphs)


TEST_SUBJECT = "HiTree ERP 测试发信"


def send_test(mailbox: Mailbox, to_address: str, *, now: datetime | None = None, sender: MailSender | None = None,
              changyou_api=None) -> tuple[bool, str]:
    """「测试发信」：按这个邮箱现在的发信方式（畅邮代发 / 邮箱直发）马上发一封测试信。
    不进发送记录、不占每天上限；外发闸门和禁止发送名单照样检查。返回 (发出了没有, 给页面看的结果)。"""
    now = now or timezone.now()
    to = to_address.strip().lower()
    if is_suppressed(to):
        return False, f"{to} 在禁止发送名单里，不发。"
    via_changyou = mailbox.send_channel == SendChannel.CHANGYOU
    channel = "畅邮云投" if via_changyou else "邮箱直发"
    text = (f"这是一封测试信。\n\n发件邮箱：{mailbox.email_address}\n发信方式：{channel}\n"
            f"发送时间：{timezone.localtime(now):%Y-%m-%d %H:%M:%S}\n\nThis is a test email from HiTree ERP.")
    domain = mailbox.email_address.rsplit("@", 1)[-1]
    email = OutboundEmail(from_address=mailbox.email_address, from_name=mailbox.display_name, to_address=to,
                          subject=TEST_SUBJECT, text_body=text, html_body=text_to_html(text),
                          message_id=f"<test-{uuid4().hex}@{domain}>")
    try:
        if via_changyou:
            result = changyou.send(email, track=False, now=now, api=changyou_api)
        else:
            result = (sender or get_mail_sender()).send(_endpoint(mailbox), email)
    except (OutboundBlocked, CredentialError) as exc:
        return False, f"{channel}没有发出：{exc}"
    if not result.accepted:
        return False, f"{channel}没有发出：{result.error_detail or result.error_code}"
    if via_changyou:
        return True, f"畅邮已接收（任务编号 {result.provider_id}），请到 {to} 查收。"
    return True, f"已用邮箱直发发出，请到 {to} 查收。"


def enqueue_message(*, mailbox: Mailbox, to_address: str, subject: str, text_body: str, html_body: str = "",
                    idempotency_key: str, reply_to: str = "", recipient_country: str = "",
                    scheduled_at: datetime | None = None, source_system: str = "", external_id: str = "",
                    is_reply: bool = False, in_reply_to: str = "", references: str = "",
                    language_code: str = "") -> OutboundMessage:
    """排一封信。同一幂等键重复调用只会得到同一封信。"""
    message, _ = OutboundMessage.objects.get_or_create(
        idempotency_key=idempotency_key,
        defaults={
            "mailbox": mailbox, "from_address": mailbox.email_address, "from_name": mailbox.display_name,
            "reply_to": reply_to, "to_address": to_address, "recipient_country": (recipient_country or "").upper(),
            "subject": subject, "text_body": text_body, "html_body": html_body, "language_code": language_code[:10],
            "status": OutboundStatus.QUEUED, "scheduled_at": scheduled_at,
            "source_system": source_system, "external_id": external_id,
            "is_reply": is_reply, "in_reply_to": in_reply_to[:300], "references": references,
        },
    )
    return message


def is_suppressed(address: str) -> Suppression | None:
    domain = address.rsplit("@", 1)[-1] if "@" in address else ""
    return Suppression.objects.filter(Q(email=address) | (Q(domain=domain) & ~Q(domain=""))).first()


def _day_bounds(now: datetime) -> tuple[datetime, datetime]:
    local = timezone.localtime(now)
    start = timezone.make_aware(datetime.combine(local.date(), time.min))
    return start, start + timedelta(days=1)


def _used_today(queryset, now: datetime) -> int:
    start, end = _day_bounds(now)
    return queryset.filter(
        Q(status=OutboundStatus.SENT, sent_at__gte=start, sent_at__lt=end) | Q(status=OutboundStatus.SENDING)
    ).count()


def sent_today(now: datetime | None = None, mailbox: Mailbox | None = None) -> int:
    queryset = OutboundMessage.objects.all()
    if mailbox is not None:
        queryset = queryset.filter(mailbox=mailbox)
    return _used_today(queryset, now or timezone.now())


def expire_stale_leases(now: datetime) -> int:
    return OutboundMessage.objects.filter(status=OutboundStatus.SENDING, lease_expires_at__lt=now).update(
        status=OutboundStatus.FAILED, lease_owner=None, lease_expires_at=None, error_code="RESULT_UNKNOWN",
        error_detail="发送过程中 worker 中断，无法确认对方是否已收到；为避免重复发送，未自动重发。如确认未收到，可人工重新排队。",
        updated_at=now,
    )


def _block(message: OutboundMessage, code: str, detail: str) -> None:
    message.status = OutboundStatus.BLOCKED
    message.error_code = code
    message.error_detail = detail
    message.save(update_fields=["status", "error_code", "error_detail", "updated_at"])
    _notify_finished(message.pk, OutboundStatus.BLOCKED, code)


def _postpone(message: OutboundMessage, until: datetime, code: str, detail: str) -> None:
    message.scheduled_at = until
    message.error_code = code
    message.error_detail = detail
    message.save(update_fields=["scheduled_at", "error_code", "error_detail", "updated_at"])


def _claim(owner_id: UUID, now: datetime) -> OutboundMessage | None | bool:
    """领取一封可以立即发送的信。返回 None：没有到期的信；True：处理了一封但不用发送（拦截/顺延）。"""
    with transaction.atomic():
        SendSettings.load()
        # 锁住设置行：多个 worker 同时检查上限时串行，避免超发。
        config = SendSettings.objects.select_for_update().get(singleton=True)
        message = (
            OutboundMessage.objects.select_for_update(skip_locked=True)
            .filter(status=OutboundStatus.QUEUED)
            .filter(Q(scheduled_at__isnull=True) | Q(scheduled_at__lte=now))
            .order_by(F("scheduled_at").asc(nulls_first=True), "created_at")
            .first()
        )
        if message is None:
            return None

        suppression = is_suppressed(message.to_address)
        if suppression:
            target = suppression.email or f"整个域名 @{suppression.domain}"
            _block(message, "SUPPRESSED", f"收件人在禁止发送名单（{target}，{suppression.get_reason_display()}）。")
            return True
        mailbox = Mailbox.objects.select_for_update().filter(pk=message.mailbox_id).first()
        if mailbox is None or not mailbox.is_active:
            _block(message, "MAILBOX_INACTIVE", "发件地址不存在或已停用。")
            return True
        if mailbox.paused_at:
            _postpone(message, now + timedelta(hours=1), "MAILBOX_PAUSED", f"发件地址已自动暂停：{mailbox.pause_reason}。恢复后继续发送。")
            return True

        if message.is_reply:  # 回客户的信马上发：不等对方工作时间，不占开发信的每天上限和间隔
            return _start_sending(message, owner_id, now)
        tz = recipient_timezone(message.recipient_country, config.fallback_timezone)
        window = next_window_start(now, tz, config.window_start_hour, config.window_end_hour, message.recipient_country)
        if window:
            holiday = holiday_name(now.astimezone(tz).date(), message.recipient_country)
            reason = f"对方今天是{holiday}" if holiday else f"不在收件人工作时间（{tz.key}）"
            _postpone(message, window, "HOLIDAY" if holiday else "OUTSIDE_WINDOW", f"{reason}，顺延到对方下一个工作时间。")
            return True
        _, tomorrow = _day_bounds(now)
        if _used_today(OutboundMessage.objects.all(), now) >= config.daily_limit:
            _postpone(message, tomorrow, "DAILY_LIMIT", f"今天全系统已达上限 {config.daily_limit} 封，顺延到明天。")
            return True
        mailbox_limit = min(mailbox.daily_limit, config.mailbox_daily_cap)
        if _used_today(OutboundMessage.objects.filter(mailbox=mailbox), now) >= mailbox_limit:
            _postpone(message, tomorrow, "MAILBOX_DAILY_LIMIT", f"该发件地址今天已达上限 {mailbox_limit} 封，顺延到明天。")
            return True
        if mailbox.next_send_at and mailbox.next_send_at > now:
            _postpone(message, mailbox.next_send_at, "SPACING", "与该发件地址上一封信间隔不足，稍后发送。")
            return True

        mailbox.next_send_at = now + timedelta(seconds=random.randint(config.min_gap_seconds, config.max_gap_seconds))
        mailbox.save(update_fields=["next_send_at", "updated_at"])
        return _start_sending(message, owner_id, now)


def _start_sending(message: OutboundMessage, owner_id: UUID, now: datetime) -> OutboundMessage:
    message.status = OutboundStatus.SENDING
    message.lease_owner = owner_id
    message.lease_expires_at = now + LEASE
    message.attempt_count += 1
    message.error_code = ""
    message.error_detail = ""
    message.save(update_fields=["status", "lease_owner", "lease_expires_at", "attempt_count",
                                "error_code", "error_detail", "updated_at"])
    return message


# 退订那行跟着信的语言：（纯文本一行，HTML 里的「点这里退订」前后两段）
UNSUBSCRIBE_LINES = {
    "en": ("If you would rather not hear from us again, unsubscribe here: {url}",
           "If you would rather not hear from us again, ", "unsubscribe here", "."),
    "de": ("Wenn Sie keine weiteren Nachrichten von uns wünschen, können Sie sich hier abmelden: {url}",
           "Wenn Sie keine weiteren Nachrichten von uns wünschen, können Sie sich ", "hier abmelden", "."),
    "fr": ("Si vous ne souhaitez plus recevoir nos messages, désinscrivez-vous ici : {url}",
           "Si vous ne souhaitez plus recevoir nos messages, ", "désinscrivez-vous ici", "."),
    "es": ("Si prefiere no recibir más mensajes nuestros, puede darse de baja aquí: {url}",
           "Si prefiere no recibir más mensajes nuestros, puede ", "darse de baja aquí", "."),
    "it": ("Se preferisce non ricevere altri messaggi da noi, può annullare l'iscrizione qui: {url}",
           "Se preferisce non ricevere altri messaggi da noi, può ", "annullare l'iscrizione qui", "."),
    "pt": ("Se preferir não receber mais mensagens nossas, cancele a inscrição aqui: {url}",
           "Se preferir não receber mais mensagens nossas, ", "cancele a inscrição aqui", "."),
    "nl": ("Wilt u geen berichten meer van ons ontvangen? Meld u hier af: {url}",
           "Wilt u geen berichten meer van ons ontvangen? ", "Meld u hier af", "."),
    "pl": ("Jeśli nie chce Pan/Pani otrzymywać od nas wiadomości, można wypisać się tutaj: {url}",
           "Jeśli nie chce Pan/Pani otrzymywać od nas wiadomości, można ", "wypisać się tutaj", "."),
    "ru": ("Если вы не хотите больше получать наши письма, отпишитесь здесь: {url}",
           "Если вы не хотите больше получать наши письма, ", "отпишитесь здесь", "."),
    "ja": ("今後のご案内が不要な場合は、こちらから配信停止できます：{url}",
           "今後のご案内が不要な場合は、", "こちらから配信停止", "できます。"),
}


def unsubscribe_lines(language: str):
    return UNSUBSCRIBE_LINES.get((language or "en").split("-")[0].lower(), UNSUBSCRIBE_LINES["en"])


def build_email(message: OutboundMessage, track_opens: bool = False, force_html: bool = False) -> OutboundEmail:
    """组一封信。track_opens：加我们自己的打开追踪小图；force_html：纯文本信也带一份 HTML（畅邮的追踪要 HTML）。"""
    if message.is_reply:  # 一对一回信：原样发，带上对方来信的编号，邮件客户端会接在同一个对话里
        headers = {"Reply-To": message.reply_to} if message.reply_to else {}
        return OutboundEmail(
            from_address=message.from_address, from_name=message.from_name, to_address=message.to_address,
            subject=message.subject, text_body=message.text_body, html_body="", message_id=message.message_id,
            headers=headers, in_reply_to=message.in_reply_to, references=tuple(message.references.split()),
        )
    url = unsubscribe_url(message)
    body = (message.text_body or "").rstrip()
    plain, before, link, after = unsubscribe_lines(message.language_code)
    previous = quoting.previous_messages(message)  # 跟进信：下面附上之前发过的几封
    text = body + ("\n\n\n" + quoting.quote_text(message, previous) if previous else "")
    text += "\n\n--\n" + plain.format(url=url) + "\n"
    html = message.html_body
    if track_opens or force_html:
        html = html or text_to_html(body)
    if html and previous:
        html += quoting.quote_html(message, previous, text_to_html)
    if track_opens:
        html += f'<img src="{open_pixel_url(message)}" width="1" height="1" alt="" style="display:block;border:0">'
    if html:
        html += f'<p style="font-size:12px;color:#888">{before}<a href="{url}">{link}</a>{after}</p>'
    headers = {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    if message.reply_to:
        headers["Reply-To"] = message.reply_to
    return OutboundEmail(
        from_address=message.from_address, from_name=message.from_name, to_address=message.to_address,
        subject=message.subject, text_body=text, html_body=html, message_id=message.message_id, headers=headers,
    )


def _endpoint(mailbox: Mailbox) -> SmtpEndpoint:
    password = decrypt_password(mailbox.password_ciphertext) if mailbox.password_ciphertext else ""
    return SmtpEndpoint(host=mailbox.smtp_host, port=mailbox.smtp_port, username=mailbox.username,
                        password=password, security=mailbox.smtp_security)


def _notify_finished(message_id, status: str, error_code: str = "") -> None:
    if status in FINAL_STATUSES:
        transaction.on_commit(lambda: message_finished.send(
            sender=OutboundMessage, message_id=message_id, status=status, error_code=error_code))


def _finish(message: OutboundMessage, owner_id: UUID, now: datetime, **fields) -> None:
    # 只有仍持有租约的 worker 能写结果。
    updated = OutboundMessage.objects.filter(pk=message.pk, lease_owner=owner_id, status=OutboundStatus.SENDING).update(
        lease_owner=None, lease_expires_at=None, updated_at=now, **fields,
    )
    if updated and "status" in fields:
        _notify_finished(message.pk, fields["status"], fields.get("error_code", ""))


def process_next(owner_id: UUID, sender: MailSender | None = None, now: datetime | None = None, changyou_api=None) -> bool:
    now = now or timezone.now()
    expired = expire_stale_leases(now)
    claimed = _claim(owner_id, now)
    if claimed is None:
        return bool(expired)
    if claimed is True:
        return True
    message = claimed
    if not message.message_id:
        domain = message.from_address.rsplit("@", 1)[-1]
        message.message_id = f"<{message.pk.hex}@{domain}>"
        OutboundMessage.objects.filter(pk=message.pk).update(message_id=message.message_id)

    track = SendSettings.load().track_opens
    via_changyou = changyou.uses_changyou(message)
    try:
        if via_changyou:  # 畅邮代发：打开追踪用畅邮自己的（回调回来），不加我们的小图
            result = changyou.send(build_email(message, force_html=True), track=track, now=now, api=changyou_api)
        else:
            sender = sender or get_mail_sender()
            result = sender.send(_endpoint(message.mailbox), build_email(message, track_opens=track))
    except OutboundBlocked as exc:
        _finish(message, owner_id, now, status=OutboundStatus.BLOCKED, error_code=exc.code, error_detail=str(exc))
        return True
    except CredentialError as exc:
        _finish(message, owner_id, now, status=OutboundStatus.FAILED, error_code=exc.code, error_detail=str(exc))
        return True

    if result.accepted:
        _finish(message, owner_id, now, status=OutboundStatus.SENT, sent_at=now, open_tracked=track and not message.is_reply,
                message_id=result.message_id or message.message_id, error_code="", error_detail="",
                channel=SendChannel.CHANGYOU if via_changyou else SendChannel.SMTP, provider_id=result.provider_id[:100])
    elif result.temporary and message.attempt_count < MAX_ATTEMPTS:
        delay = RETRY_DELAYS[message.attempt_count - 1]
        _finish(message, owner_id, now, status=OutboundStatus.QUEUED, scheduled_at=now + delay,
                error_code=result.error_code, error_detail=f"第 {message.attempt_count} 次发送失败，{int(delay.total_seconds() // 60)} 分钟后重试：{result.error_detail}")
    else:
        _finish(message, owner_id, now, status=OutboundStatus.FAILED, error_code=result.error_code,
                error_detail=f"共尝试 {message.attempt_count} 次：{result.error_detail}")
        if result.error_code == "RECIPIENT_REJECTED" and not result.temporary:
            _reject_recipient(message, result.error_detail, now)
    return True


def _reject_recipient(message: OutboundMessage, detail: str, now: datetime) -> None:
    """对方服务器当场拒收（地址不存在等 5xx）：和永久退信一样处理——加入禁止发送名单、计入退信率。"""
    from .health import check_mailbox_health

    if not Suppression.objects.filter(email=message.to_address).exists():
        Suppression.objects.create(email=message.to_address, reason=SuppressionReason.HARD_BOUNCE,
                                   detail=f"发信时对方服务器拒收：{detail}"[:500], source_system="smtp_reject",
                                   external_id=str(message.pk))
    if message.mailbox_id:
        check_mailbox_health(message.mailbox, now)


@transaction.atomic
def cancel_message(message_id) -> OutboundMessage:
    message = OutboundMessage.objects.select_for_update().get(pk=message_id)
    if message.status != OutboundStatus.QUEUED:
        raise ValueError("只有排队中的邮件可以取消。")
    message.status = OutboundStatus.CANCELLED
    message.save(update_fields=["status", "updated_at"])
    return message


def record_open(token, now: datetime | None = None) -> bool:
    """追踪小图被加载：记第一次打开时间和次数。只认发出时带了追踪的信。"""
    now = now or timezone.now()
    rows = OutboundMessage.objects.filter(unsubscribe_token=token, open_tracked=True, status=OutboundStatus.SENT)
    updated = rows.update(open_count=F("open_count") + 1, updated_at=now)
    rows.filter(opened_at__isnull=True).update(opened_at=now)
    return bool(updated)


@transaction.atomic
def unsubscribe(token) -> Suppression | None:
    """收件人点击退订：把邮箱加入禁止发送名单。令牌无效返回 None；已在名单里则原样返回。"""
    message = OutboundMessage.objects.filter(unsubscribe_token=token).first()
    if message is None:
        return None
    existing = Suppression.objects.filter(email=message.to_address).first()
    if existing:
        return existing
    return Suppression.objects.create(
        email=message.to_address, reason=SuppressionReason.UNSUBSCRIBE,
        detail=f"收件人点击退订链接（来信主题：{message.subject[:150]}）",
        source_system="unsubscribe_link", external_id=str(token),
    )
