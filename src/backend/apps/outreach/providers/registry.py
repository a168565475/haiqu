from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .base import PageFetcher, SearchProvider
from .fake import FakePageFetcher, FakeSearchProvider
from .web import WebPageFetcher

SEARCH_PROVIDERS = {"fake": FakeSearchProvider}
PAGE_FETCHERS = {"fake": FakePageFetcher, "web": WebPageFetcher}


def get_search_provider() -> SearchProvider:
    name = settings.OUTREACH_SEARCH_PROVIDER
    try:
        return SEARCH_PROVIDERS[name]()
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_SEARCH_PROVIDER={name!r} 尚未实现。") from None


def get_page_fetcher() -> PageFetcher:
    name = settings.OUTREACH_PAGE_FETCHER
    try:
        return PAGE_FETCHERS[name]()
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_PAGE_FETCHER={name!r} 尚未实现。") from None
