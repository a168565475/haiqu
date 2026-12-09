"""邮件收发接口。真实 SMTP/IMAP 实现在 M2/M4 加入，测试只用 fake。"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from ..safety import check_outbound_allowed


@dataclass(frozen=True)
class SmtpEndpoint:
    host: str
    port: int
    username: str
    password: str
    security: str  # "SSL" 或 "STARTTLS"


@dataclass(frozen=True)
class OutboundEmail:
    from_address: str
    from_name: str
    to_address: str
    subject: str
    text_body: str
    html_body: str = ""
    message_id: str = ""
    in_reply_to: str = ""
    references: tuple[str, ...] = ()
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SendResult:
    accepted: bool
    message_id: str
    error_code: str = ""


@dataclass(frozen=True)
class InboundRaw:
    uid: str
    raw_bytes: bytes
    received_at: datetime | None = None


class MailSender(Protocol):
    def send(self, endpoint: SmtpEndpoint, message: OutboundEmail) -> SendResult: ...


class MailFetcher(Protocol):
    def fetch_new(self, mailbox_key: str, since_uid: str = "") -> list[InboundRaw]: ...


class GuardedSender:
    """包装任意 MailSender，发送前强制经过外发安全闸门。"""

    def __init__(self, inner: MailSender):
        self.inner = inner

    def send(self, endpoint: SmtpEndpoint, message: OutboundEmail) -> SendResult:
        check_outbound_allowed(endpoint.host)
        return self.inner.send(endpoint, message)
