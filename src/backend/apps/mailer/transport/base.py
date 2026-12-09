"""邮件收发接口。SMTP 发送见 smtp.py（M2），IMAP 收信在 M4 加入；测试用 fake。"""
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
    security: str  # "SSL"、"STARTTLS" 或 "NONE"（仅开发）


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
    # 临时错误（网络中断、对方 4xx）可以稍后重试；永久错误（5xx、认证失败）重试也没用。
    temporary: bool = False
    error_detail: str = ""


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
        check_outbound_allowed(endpoint.host, endpoint.security)
        return self.inner.send(endpoint, message)
