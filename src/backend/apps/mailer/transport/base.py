"""邮件收发接口。SMTP 发送见 smtp.py（M2），IMAP 收信见 imap.py（M4）；测试用 fake。"""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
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
    provider_id: str = ""  # 交给畅邮这类代发服务时，对方返回的任务编号


@dataclass(frozen=True)
class InboundRaw:
    uid: str
    raw_bytes: bytes
    received_at: datetime | None = None
    truncated: bool = False  # 信太大，只读了前面一段


class MailSender(Protocol):
    def send(self, endpoint: SmtpEndpoint, message: OutboundEmail) -> SendResult: ...


@dataclass(frozen=True)
class ImapEndpoint:
    host: str
    port: int
    username: str
    password: str
    security: str


@dataclass(frozen=True)
class FetchResult:
    uidvalidity: str
    last_uid: str  # 下次从它后面接着读
    has_more: bool = False


class FetchError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


OnMessage = Callable[[str, InboundRaw], None]  # （uidvalidity，一封信）


class MailFetcher(Protocol):
    """每读到一封就交给 on_message，不把整批信留在内存里（附件大时会用满 worker 的内存）。"""

    def fetch(self, endpoint: ImapEndpoint, *, uidvalidity: str, last_uid: str, since: date, on_message: OnMessage,
              limit: int = 50) -> FetchResult: ...


class GuardedSender:
    """包装任意 MailSender，发送前强制经过外发安全闸门。"""

    def __init__(self, inner: MailSender):
        self.inner = inner

    def send(self, endpoint: SmtpEndpoint, message: OutboundEmail) -> SendResult:
        check_outbound_allowed(endpoint.host, endpoint.security, message.to_address)
        return self.inner.send(endpoint, message)
