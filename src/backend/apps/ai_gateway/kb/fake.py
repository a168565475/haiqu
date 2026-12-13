from .base import KBItem


class FakeKnowledgeBaseClient:
    """内存中的知识库，不访问网络。"""

    def __init__(self, items: list[KBItem] | None = None):
        self.items: list[KBItem] = list(items or [])

    def list_items(self, categories: list[str]) -> list[KBItem]:
        wanted = set(categories)
        return [item for item in self.items if item.category in wanted]

    def search(self, query: str, categories: list[str], top_k: int = 8) -> list[KBItem]:
        terms = [term for term in query.casefold().split() if term]
        matches = [
            item
            for item in self.list_items(categories)
            if any(term in (item.title + " " + item.content).casefold() for term in terms)
        ]
        return matches[:top_k]
