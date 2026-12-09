from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .base import GuardedSender, MailFetcher
from .fake import FakeMailFetcher, FakeMailSender

SENDERS = {"fake": FakeMailSender}
FETCHERS = {"fake": FakeMailFetcher}


def get_mail_sender() -> GuardedSender:
    """返回的发送器一定包着安全闸门。"""

    name = settings.OUTREACH_MAIL_TRANSPORT
    try:
        return GuardedSender(SENDERS[name]())
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_MAIL_TRANSPORT={name!r} 尚未实现。") from None


def get_mail_fetcher() -> MailFetcher:
    name = settings.OUTREACH_MAIL_TRANSPORT
    try:
        return FETCHERS[name]()
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_MAIL_TRANSPORT={name!r} 尚未实现。") from None
