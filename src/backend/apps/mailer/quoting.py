"""跟进信下面附上之前已经发给对方的几封（最新的在上面），像邮件客户端里的往来记录。

发信模块不认识开发信：哪些信算「之前的几封」由业务模块按 source_system 注册（见 ``register_source``，
获客模块在 apps.outreach.apps 里注册）。每封都带完整的发件人 / 时间 / 收件人 / 主题，一封一块，用分隔线隔开。
只附真的发出去了的（有发送时间）；附上的是当时发出的正文，不带当时的退订那行。
"""
import html as html_lib
from collections.abc import Callable

from .models import OutboundMessage, OutboundStatus, SendSettings
from .send_window import recipient_timezone

Source = Callable[[OutboundMessage], list[OutboundMessage]]
MAX_QUOTED = 10
SEPARATOR = "_" * 32

# 发件人、时间、收件人、主题（和常见邮件客户端里转发 / 回复时的写法一致）
LABELS = {
    "en": ("From", "Sent", "To", "Subject"),
    "de": ("Von", "Gesendet", "An", "Betreff"),
    "fr": ("De", "Envoyé", "À", "Objet"),
    "es": ("De", "Enviado", "Para", "Asunto"),
    "it": ("Da", "Inviato", "A", "Oggetto"),
    "pt": ("De", "Enviado", "Para", "Assunto"),
    "nl": ("Van", "Verzonden", "Aan", "Onderwerp"),
    "pl": ("Od", "Wysłano", "Do", "Temat"),
    "ru": ("От", "Отправлено", "Кому", "Тема"),
    "ja": ("差出人", "送信日時", "宛先", "件名"),
}

_sources: dict[str, Source] = {}


def register_source(source_system: str, source: Source) -> None:
    _sources[source_system] = source


def previous_messages(message: OutboundMessage) -> list[OutboundMessage]:
    """之前已经发给同一个人的几封，最新的在前。"""
    source = _sources.get(message.source_system)
    if source is None or message.is_reply:
        return []
    found = [m for m in source(message)
             if m.pk != message.pk and m.status == OutboundStatus.SENT and m.sent_at and m.to_address == message.to_address]
    return sorted(found, key=lambda m: m.sent_at, reverse=True)[:MAX_QUOTED]


def labels(language: str) -> tuple[str, str, str, str]:
    return LABELS.get((language or "en").split("-")[0].lower(), LABELS["en"])


def _sender(message: OutboundMessage) -> str:
    return f"{message.from_name} <{message.from_address}>" if message.from_name else message.from_address


def _header_values(message: OutboundMessage, previous: OutboundMessage) -> list[tuple[str, str]]:
    tz = recipient_timezone(message.recipient_country, SendSettings.load().fallback_timezone)
    sent = previous.sent_at.astimezone(tz).strftime("%Y-%m-%d %H:%M")
    return list(zip(labels(message.language_code), (_sender(previous), sent, previous.to_address, previous.subject)))


def quote_text(message: OutboundMessage, previous: list[OutboundMessage]) -> str:
    blocks = []
    for item in previous:
        header = "\n".join(f"{label}: {value}" for label, value in _header_values(message, item))
        blocks.append(f"{SEPARATOR}\n{header}\n\n{(item.text_body or '').strip()}")
    return "\n\n\n".join(blocks)


def quote_html(message: OutboundMessage, previous: list[OutboundMessage], to_html: Callable[[str], str]) -> str:
    parts = []
    for item in previous:
        header = "<br>".join(f"<b>{html_lib.escape(label)}:</b> {html_lib.escape(value)}"
                             for label, value in _header_values(message, item))
        body = item.html_body or to_html((item.text_body or "").strip())
        parts.append('<div style="border-top:1px solid #d0d0d0;margin-top:28px;padding-top:12px">'
                     f'<p style="margin:0 0 14px;font-size:13px;color:#555">{header}</p>{body}</div>')
    return "".join(parts)
