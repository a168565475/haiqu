from django.utils import timezone

from .base import FetchedPage, ProviderError, SearchHit


class FakeSearchProvider:
    def __init__(self, results: dict[str, list[SearchHit]] | None = None):
        self.results = dict(results or {})
        self.queries: list[str] = []

    def search(self, query: str) -> list[SearchHit]:
        self.queries.append(query)
        return list(self.results.get(query, []))


class FakePageFetcher:
    def __init__(self, pages: dict[str, str] | None = None):
        self.pages = dict(pages or {})
        self.requested: list[str] = []

    def fetch(self, url: str) -> FetchedPage:
        self.requested.append(url)
        if url not in self.pages:
            raise ProviderError("PAGE_NOT_FOUND")
        return FetchedPage(url=url, status=200, text=self.pages[url], fetched_at=timezone.now())
