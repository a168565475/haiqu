"""客户搜索与网页读取接口。真实来源（搜索 API、BrowserAct、Hunter 等）在 M5 加入。"""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class SearchHit:
    url: str
    title: str
    snippet: str = ""


@dataclass(frozen=True)
class FetchedPage:
    url: str
    status: int
    text: str
    fetched_at: datetime


class ProviderError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class SearchProvider(Protocol):
    def search(self, query: str) -> list[SearchHit]: ...


class PageFetcher(Protocol):
    def fetch(self, url: str) -> FetchedPage: ...
