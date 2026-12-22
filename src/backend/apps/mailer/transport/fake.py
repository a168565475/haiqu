from uuid import uuid4

from datetime import date

from .base import FetchError, FetchResult, ImapEndpoint, InboundRaw, OnMessage, OutboundEmail, SendResult, SmtpEndpoint


class FakeMailSender:
    """把邮件存进内存发件箱，不连接任何服务器。"""

    def __init__(self):
        self.outbox: list[tuple[SmtpEndpoint, OutboundEmail]] = []

    def send(self, endpoint: SmtpEndpoint, message: OutboundEmail) -> SendResult:
        self.outbox.append((endpoint, message))
        return SendResult(accepted=True, message_id=message.message_id or f"<{uuid4().hex}@fake.local>")


class FakeMailFetcher:
    """按用户名（邮箱）返回内存里的信；uid 是递增整数字符串。fail 里的用户名会抛出对应错误码。"""

    def __init__(self, inbox: dict[str, list[InboundRaw]] | None = None, fail: dict[str, str] | None = None):
        self.inbox = {key: list(items) for key, items in (inbox or {}).items()}
        self.fail = dict(fail or {})
        self.calls: list[str] = []

    def fetch(self, endpoint: ImapEndpoint, *, uidvalidity: str, last_uid: str, since: date, on_message: OnMessage,
              limit: int = 50) -> FetchResult:
        self.calls.append(endpoint.username)
        if endpoint.username in self.fail:
            raise FetchError(self.fail[endpoint.username], "模拟收信失败")
        items = [item for item in self.inbox.get(endpoint.username, []) if not last_uid or int(item.uid) > int(last_uid)]
        batch = items[:limit]
        for item in batch:
            on_message("1", item)
        return FetchResult(uidvalidity="1", last_uid=batch[-1].uid if batch else (last_uid or "0"),
                           has_more=len(items) > len(batch))
