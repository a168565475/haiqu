"""知识库接口。

知识库由独立服务维护，ERP 不保存知识正文，只在草稿里记录引用的条目 ID 与更新时间。
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class KBItem:
    id: str
    category: str
    title: str
    content: str
    updated_at: datetime
    source: str = ""
    confidence: str = "medium"
    # 仅内部条目（价格、内部备注等）不得进入对外邮件。
    external_use_allowed: bool = True


class KnowledgeBaseError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class KnowledgeBaseClient(Protocol):
    def list_items(self, categories: list[str]) -> list[KBItem]:
        """按分类返回全部已审定条目（写开发信主要用这个）。"""

    def search(self, query: str, categories: list[str], top_k: int = 8) -> list[KBItem]:
        """检索条目（搜索客户、回复询盘等场景使用）。"""
