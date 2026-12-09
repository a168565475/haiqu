from uuid import uuid4

from .base import InboundRaw, OutboundEmail, SendResult, SmtpEndpoint


class FakeMailSender:
    """把邮件存进内存发件箱，不连接任何服务器。"""

    def __init__(self):
        self.outbox: list[tuple[SmtpEndpoint, OutboundEmail]] = []

    def send(self, endpoint: SmtpEndpoint, message: OutboundEmail) -> SendResult:
        self.outbox.append((endpoint, message))
        return SendResult(accepted=True, message_id=message.message_id or f"<{uuid4().hex}@fake.local>")


class FakeMailFetcher:
    def __init__(self, inbox: dict[str, list[InboundRaw]] | None = None):
        self.inbox = {key: list(items) for key, items in (inbox or {}).items()}

    def fetch_new(self, mailbox_key: str, since_uid: str = "") -> list[InboundRaw]:
        items = self.inbox.get(mailbox_key, [])
        return [item for item in items if not since_uid or item.uid > since_uid]
