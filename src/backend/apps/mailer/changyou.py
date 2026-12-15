"""畅邮云投对接：用畅邮的接口代发开发信，接收畅邮推回来的送达、追踪、审核、收信转发回调。

- 发信：选了「畅邮云投」的发件邮箱，开发信由 queue.py 交给这里发；回客户的信仍走邮箱自己的 SMTP
  （畅邮不能带 In-Reply-To，客户的对话会断）。
- 回调：畅邮不签名，回调地址里带一个随机串（ChangyouSettings.callback_token）。回调先存成 ChangyouEvent
  马上返回 200，worker 再处理：送达 / 退信 / 退订 / 投诉 / 审核未过 / 打开 / 客户回信。
- 接口只认白名单 IP（在畅邮后台设）。非生产环境只能发给 OUTREACH_TEST_RECIPIENTS 里的地址。
"""
import hashlib
import json
import logging
import uuid
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.outreach.net import DIRECT
from apps.outreach.normalization import normalize_email

from .credentials import CredentialError, decrypt_password, encrypt_password
from .models import (ChangyouEvent, ChangyouSettings, OutboundMessage, OutboundStatus, SendChannel, Suppression,
                     SuppressionReason)
from .safety import OutboundBlocked, outreach_environment
from .transport.base import InboundRaw, OutboundEmail, SendResult

logger = logging.getLogger(__name__)

BASE_URL = "https://api.cy-email.com/"
TIMEOUT = 30
# 回调地址的最后一段 → 畅邮后台对应的那一栏
CALLBACK_KINDS = {
    "track": "追踪回调地址",
    "status": "邮件状态回调地址",
    "task": "任务状态回调地址",
    "forward": "收信转发回调地址",
    "verify": "验证回调地址",
}
KIND_BY_TYPE = {1: "status", 2: "track", 3: "task", 4: "forward", 5: "verify"}
PERMANENT_ERRORS = {98}  # 98 = 账户不存在：重试也没用


class ChangyouError(Exception):
    def __init__(self, message: str, *, code: str = "CHANGYOU_ERROR", temporary: bool = True):
        super().__init__(message)
        self.code = code
        self.temporary = temporary


# ── 接口 ──

@dataclass(frozen=True)
class Credentials:
    user_id: str
    user_key: str


def _multipart(fields: dict[str, str]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode() + str(value).encode("utf-8") + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _urlopen(request, timeout):
    """直连，不走获客代理：畅邮白名单按来源 IP，要看到服务器自己的出网 IP（见 apps/outreach/net.py）。"""
    return DIRECT.open(request, timeout=timeout)


class ChangyouApi:
    """真实接口。只在这里发 HTTP 请求。"""

    @sensitive_variables("credentials", "fields")
    def call(self, path: str, credentials: Credentials, fields: dict[str, str]) -> dict:
        body, content_type = _multipart({"user_id": credentials.user_id, "user_key": credentials.user_key, **fields})
        request = urllib.request.Request(BASE_URL + path, data=body, method="POST", headers={
            "Content-Type": content_type, "Accept": "application/json", "User-Agent": "HitreeERP-Outreach/1.0"})
        try:
            with _urlopen(request, TIMEOUT) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read() or b""
            if not raw.strip().startswith(b"{"):
                raise ChangyouError(f"畅邮接口返回 HTTP {exc.code}", code=f"CHANGYOU_HTTP_{exc.code}",
                                    temporary=exc.code >= 500 or exc.code == 429) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ChangyouError(f"连不上畅邮接口：{getattr(exc, 'reason', exc)}", code="CHANGYOU_NETWORK") from None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ChangyouError("畅邮接口返回的不是 JSON", code="CHANGYOU_BAD_RESPONSE") from None
        code = data.get("errorCode")
        if code not in (0, "0"):
            try:
                number = int(code)
            except (TypeError, ValueError):
                number = -1
            raise ChangyouError(f"畅邮返回错误 {code}：{data.get('errorMsg') or ''}".strip(), code=f"CHANGYOU_{code}",
                                temporary=number not in PERMANENT_ERRORS)
        return data.get("data") or {}


class FakeChangyouApi:
    """测试 / 本地假接口：记下调用，返回假的任务编号。"""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def call(self, path: str, credentials: Credentials, fields: dict[str, str]) -> dict:
        self.calls.append((path, dict(fields)))
        if path.endswith("account/summary"):
            return {"white_ips": "127.0.0.1", "balance_count": 1000, "today_count": 0, "yesterday_count": 0,
                    "week_count": 0, "track_url": None, "log_url": "", "task_url": None, "forward_url": None,
                    "updated_at": "2026-12-15 10:00:00"}
        return {"sender_id": f"FAKE{uuid.uuid4().hex[:20]}"}


def get_api():
    return FakeChangyouApi() if settings.OUTREACH_MAIL_TRANSPORT == "fake" else ChangyouApi()


def credentials(config: ChangyouSettings | None = None) -> Credentials:
    config = config or ChangyouSettings.load()
    if not config.configured:
        raise ChangyouError("还没填畅邮的 Token ID 和 Token Key。", code="CHANGYOU_NOT_CONFIGURED", temporary=False)
    try:
        return Credentials(config.user_id, decrypt_password(config.key_ciphertext))
    except CredentialError as exc:
        raise ChangyouError(str(exc), code=exc.code, temporary=False) from None


# ── 设置 ──

def callback_urls(config: ChangyouSettings | None = None) -> dict[str, str]:
    config = config or ChangyouSettings.load()
    base = settings.OUTREACH_PUBLIC_BASE_URL.rstrip("/")
    return {kind: f"{base}/api/v1/outreach/changyou/{config.callback_token}/{kind}/" for kind in CALLBACK_KINDS}


@transaction.atomic
def update_settings(*, user_id: str | None = None, key: str | None = None, from_mailbox: bool | None = None) -> ChangyouSettings:
    config = ChangyouSettings.objects.select_for_update().get(pk=ChangyouSettings.load().pk)
    if user_id is not None:
        config.user_id = user_id.strip()
    if key:
        key = key.strip()
        config.key_ciphertext = encrypt_password(key)
        config.key_hint = key[-4:]
    if from_mailbox is not None:
        config.from_mailbox = from_mailbox
    config.save()
    return config


def check_account(api=None) -> ChangyouSettings:
    """「测试连接」：查一次账号信息（余额、今日用量、白名单 IP、畅邮那边填的回调地址），记下结果。"""
    config = ChangyouSettings.load()
    now = timezone.now()
    try:
        data = (api or get_api()).call("api/waibu/account/summary", credentials(config), {})
    except ChangyouError as exc:
        ChangyouSettings.objects.filter(pk=config.pk).update(checked_at=now, check_error=str(exc)[:300], updated_at=now)
    else:
        keep = ("white_ips", "balance_count", "today_count", "yesterday_count", "week_count", "track_url", "log_url",
                "task_url", "forward_url", "updated_at")
        ChangyouSettings.objects.filter(pk=config.pk).update(
            summary={key: data.get(key) for key in keep}, checked_at=now, check_error="", updated_at=now)
    config.refresh_from_db()
    return config


# ── 发信 ──

def check_allowed(to_address: str) -> None:
    """畅邮的外发闸门：非生产环境只能发给测试收件白名单；生产环境要打开 OUTREACH_SEND_ENABLED。"""
    if outreach_environment() != "production":
        recipient = (to_address or "").strip().lower()
        allowed = {item.strip().lower() for item in settings.OUTREACH_TEST_RECIPIENTS if item and item.strip()}
        if recipient not in allowed:
            raise OutboundBlocked("TEST_RECIPIENT_NOT_ALLOWED",
                                  f"非生产环境用畅邮发信时只能发给测试收件白名单，拒绝发给 {recipient or '（空）'}。")
        return
    if not settings.OUTREACH_SEND_ENABLED:
        raise OutboundBlocked("SEND_DISABLED", "生产环境外发开关 OUTREACH_SEND_ENABLED 未打开。")


def uses_changyou(message: OutboundMessage) -> bool:
    return not message.is_reply and message.mailbox is not None and message.mailbox.send_channel == SendChannel.CHANGYOU


def send(email: OutboundEmail, *, track: bool, now: datetime, api=None) -> SendResult:
    """把一封已组好的信交给畅邮。返回的 provider_id 是畅邮的任务编号。"""
    check_allowed(email.to_address)
    config = ChangyouSettings.load()
    try:
        data = (api or get_api()).call("api/waibu/mail/send", credentials(config), {
            "fromName": email.from_name or email.from_address,
            "replyTo": email.headers.get("Reply-To") or email.from_address,
            "to": email.to_address,
            "subject": email.subject,
            "html": email.html_body,
            "text": email.text_body,
            "date": timezone.localtime(now).strftime("%Y-%m-%d %H:%M:%S"),
            "is_track": "1" if track else "0",
            "options": json.dumps({"reply_address": 1, "sender": 1 if config.from_mailbox else 0, "link_track": 0}),
        })
    except ChangyouError as exc:
        return SendResult(accepted=False, message_id="", error_code=exc.code, temporary=exc.temporary, error_detail=str(exc))
    sender_id = str(data.get("sender_id") or "")
    if not sender_id:
        return SendResult(accepted=False, message_id="", error_code="CHANGYOU_BAD_RESPONSE", temporary=False,
                          error_detail="畅邮没有返回任务编号，不确定是否已提交，没有自动重发。")
    return SendResult(accepted=True, message_id=email.message_id, provider_id=sender_id)


# ── 回调 ──

def _dedupe_key(kind: str, item: dict) -> str:
    if kind == "track" and item.get("id") not in (None, ""):
        key = f"track:{item.get('id')}"
    else:
        fields = {"status": ("sender_id", "email", "event", "substat", "updated_at"),
                  "task": ("sender_id", "status", "updated_at"),
                  "forward": ("sender_id", "from_email", "subject", "forwarded_at"),
                  "verify": ("validate_id", "email", "is_exist", "updated_at")}.get(kind)
        values = [str(item.get(name, "")) for name in fields] if fields else [json.dumps(item, sort_keys=True, ensure_ascii=False)]
        key = f"{kind}:" + "|".join(values)
    return key if len(key) <= 300 else f"{kind}:#" + hashlib.sha256(key.encode()).hexdigest()


def store_callbacks(path_kind: str, data) -> int:
    """回调接口收到的数据（一条或一组）逐条存下来，重复推送的跳过。返回新存的条数。"""
    items = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    created = 0
    for item in items[:5000]:
        if not isinstance(item, dict):
            continue
        try:
            kind = KIND_BY_TYPE.get(int(item.get("callback_type")), path_kind)
        except (TypeError, ValueError):
            kind = path_kind
        try:
            with transaction.atomic():
                ChangyouEvent.objects.create(kind=kind, dedupe_key=_dedupe_key(kind, item), payload=item)
            created += 1
        except IntegrityError:
            continue
    return created


def _parse_time(value) -> datetime | None:
    try:
        return timezone.make_aware(datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError):
        return None


def _messages(item: dict):
    rows = OutboundMessage.objects.filter(provider_id=str(item.get("sender_id") or "-"))
    email = normalize_email(str(item.get("email") or ""))
    return rows.filter(to_address=email) if email else rows


# 子状态 → （中文说明，加入禁止发送名单的原因或 None，是否算「没发出去」）
SUBSTATS = {
    "401": ("无效邮件：收件人在畅邮黑名单里", None, True),
    "402": ("无效邮件：收件人已退订", SuppressionReason.UNSUBSCRIBE, True),
    "403": ("无效邮件：对方邮件服务器连不上", None, True),
    "404": ("无效邮件：邮箱地址格式错误", SuppressionReason.HARD_BOUNCE, True),
    "405": ("无效邮件：发信 IP 或域名被对方拒收", None, True),
    "406": ("无效邮件：邮箱地址不存在", SuppressionReason.HARD_BOUNCE, True),
    "407": ("无效邮件：被判为垃圾邮件", None, True),
    "408": ("无效邮件：发件人或收件人被拒", None, True),
    "409": ("无效邮件：其他原因", None, True),
    "410": ("收件人举报为垃圾邮件", SuppressionReason.COMPLAINT, False),
    "411": ("收件人退订", SuppressionReason.UNSUBSCRIBE, False),
    "503": ("软退信：对方服务不可达", None, True),
    "505": ("软退信：发信 IP 或域名被拒", None, True),
    "506": ("软退信：邮箱地址不存在", None, True),
    "507": ("软退信：被对方反垃圾拦截", None, True),
    "508": ("软退信：发件人或收件人被拒", None, True),
    "509": ("软退信：其他原因", None, True),
    "601": ("畅邮取消发送：平台黑名单", None, True),
    "602": ("畅邮取消发送：收件人在退订名单", SuppressionReason.UNSUBSCRIBE, True),
    "603": ("畅邮取消发送：系统或发送通道出错", None, True),
    "604": ("畅邮取消发送：邮箱地址不存在", SuppressionReason.HARD_BOUNCE, True),
}
# 没带子状态时按事件名兜底
EVENT_REASON = {"unsubscribe": SuppressionReason.UNSUBSCRIBE, "report_spam": SuppressionReason.COMPLAINT}
EVENT_TEXT = {"sending": "投递中", "deliver": "已送达", "invalid": "无效邮件", "report_spam": "被举报垃圾邮件",
              "unsubscribe": "收件人退订", "soft_bounce": "软退信", "cancel": "畅邮取消发送", "system": "畅邮发送失败"}


def provider_text(message: OutboundMessage) -> str:
    if message.channel != SendChannel.CHANGYOU:
        return ""
    if not message.provider_event:
        return "已交给畅邮"
    if message.provider_event in ("sending", "deliver"):
        return EVENT_TEXT[message.provider_event]
    return SUBSTATS.get(message.provider_substat, (EVENT_TEXT.get(message.provider_event, message.provider_event),))[0]


def _fail(message: OutboundMessage, code: str, detail: str, now: datetime) -> None:
    from .queue import _notify_finished

    if message.status == OutboundStatus.FAILED:
        return
    OutboundMessage.objects.filter(pk=message.pk).update(status=OutboundStatus.FAILED, error_code=code,
                                                         error_detail=detail[:1000], updated_at=now)
    _notify_finished(message.pk, OutboundStatus.FAILED, code)


def _suppress(email: str, reason: str, detail: str, event: ChangyouEvent) -> None:
    if email and not Suppression.objects.filter(email=email).exists():
        Suppression.objects.create(email=email, reason=reason, detail=detail[:500], source_system="changyou",
                                   external_id=str(event.pk))


def _handle_status(event: ChangyouEvent, item: dict, now: datetime) -> None:
    name = str(item.get("event") or "")
    substat = str(item.get("substat") or "")
    at = _parse_time(item.get("updated_at")) or now
    for message in _messages(item):
        if message.provider_updated_at and at < message.provider_updated_at:
            continue  # 比已记下的旧，跳过（回调可能乱序）
        fields = {"provider_event": name[:20], "provider_substat": substat[:10], "provider_updated_at": at, "updated_at": now}
        if name == "deliver":
            fields["delivered_at"] = message.delivered_at or at
        OutboundMessage.objects.filter(pk=message.pk).update(**fields)
        if name in ("sending", "deliver"):
            continue
        text, reason, undelivered = SUBSTATS.get(substat, (EVENT_TEXT.get(name, name or "畅邮回执异常"), EVENT_REASON.get(name),
                                                           name not in EVENT_REASON))
        if reason:
            _suppress(message.to_address, reason, f"畅邮回执：{text}", event)
        if undelivered:
            _fail(message, f"CHANGYOU_{substat or name}".upper()[:100], f"畅邮回执：{text}。", now)


def _handle_track(item: dict, now: datetime) -> None:
    if str(item.get("is_robot")) != "1" or item.get("track_url"):
        return  # 只记真人打开；点击（track_url 有值）不记
    at = _parse_time(item.get("track_time")) or now
    rows = _messages(item).filter(status=OutboundStatus.SENT)
    rows.update(open_count=F("open_count") + 1, updated_at=now)
    rows.filter(opened_at__isnull=True).update(opened_at=at)


def _handle_task(item: dict, now: datetime) -> None:
    if str(item.get("status")) != "2":
        return
    for message in OutboundMessage.objects.filter(provider_id=str(item.get("sender_id") or "-")):
        _fail(message, "CHANGYOU_REJECTED", "畅邮审核未通过，这封没有发出。", now)


def _handle_forward(event: ChangyouEvent, item: dict, now: datetime) -> None:
    """客户回到畅邮那边的信：拼成一封普通邮件，交给收信流程（分类、对上开发信、停发、通知业务员）。"""
    from .inbound.service import store_message

    outbound = OutboundMessage.objects.filter(provider_id=str(item.get("sender_id") or "-")).select_related("mailbox").first()
    mime = EmailMessage()
    mime["From"] = str(item.get("from") or item.get("from_email") or "")
    mime["To"] = str(item.get("to") or item.get("recipient") or "")
    mime["Subject"] = str(item.get("subject") or "")
    received = _parse_time(item.get("forwarded_at")) or now
    mime["Date"] = format_datetime(received)
    mime["Message-ID"] = f"<changyou-{hashlib.sha256(event.dedupe_key.encode()).hexdigest()[:32]}@cy-email.com>"
    if outbound and outbound.message_id:
        mime["In-Reply-To"] = outbound.message_id
    mime.set_content(str(item.get("text") or ""))
    if item.get("html"):
        mime.add_alternative(str(item["html"]), subtype="html")
    store_message(outbound.mailbox if outbound else None, InboundRaw(uid="", raw_bytes=mime.as_bytes(), received_at=received))


def handle(event: ChangyouEvent, now: datetime) -> None:
    item = event.payload if isinstance(event.payload, dict) else {}
    if event.kind == "status":
        _handle_status(event, item, now)
    elif event.kind == "track":
        _handle_track(item, now)
    elif event.kind == "task":
        _handle_task(item, now)
    elif event.kind == "forward":
        _handle_forward(event, item, now)
    # verify：系统没用畅邮验证邮箱，收下不处理


def process_events(owner_id=None, now: datetime | None = None, limit: int = 100) -> bool:
    """worker 每轮处理一批还没处理的回调。单条出错只记下原因，不挡后面的。"""
    now = now or timezone.now()
    with transaction.atomic():
        events = list(ChangyouEvent.objects.select_for_update(skip_locked=True)
                      .filter(processed_at__isnull=True).order_by("created_at")[:limit])
        for event in events:
            error = ""
            try:
                with transaction.atomic():
                    handle(event, now)
            except Exception as exc:  # noqa: BLE001 - 一条坏数据不能卡住整个回调队列
                logger.exception("处理畅邮回调失败：%s", event.pk)
                error = f"{type(exc).__name__}: {exc}"[:300]
            ChangyouEvent.objects.filter(pk=event.pk).update(processed_at=now, error=error, updated_at=now)
    return bool(events)
