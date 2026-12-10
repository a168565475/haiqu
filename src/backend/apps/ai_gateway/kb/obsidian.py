"""读本机 Obsidian 知识库（D19）：wiki/ 下每个 .md 是一条，页头 YAML 里有分类、状态、访问级别。

- 「机密」页和「已过期」页不读；默认只读「已审核」页，OUTREACH_KB_INCLUDE_DRAFTS=1 时草稿页也读。
- 正文里的「待确认」「冲突」提示段落去掉（没定的说法不给模型）；双链只留显示文字。
"""
import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .base import KBItem, KnowledgeBaseError

FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n?", re.S)
CALLOUT = re.compile(r"^>\s*\[!(待确认|冲突)\].*(?:\n>.*)*\n?", re.M)
DROPPED_SECTION = re.compile(r"^## (待确认事项|相关页面)\s*\n.*?(?=^## |\Z)", re.M | re.S)
LINK = re.compile(r"!?\[\[([^\]|#]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")


def _link_text(match: re.Match) -> str:
    return match.group(2) or match.group(1).rsplit("/", 1)[-1]


def clean_body(text: str) -> str:
    text = DROPPED_SECTION.sub("", text)
    text = CALLOUT.sub("", text)
    text = LINK.sub(_link_text, text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class ObsidianKnowledgeBaseClient:
    def __init__(self, root: str | Path, *, include_drafts: bool = False):
        self.root = Path(root)
        self.include_drafts = include_drafts

    def _pages(self):
        wiki = self.root / "wiki"
        if not wiki.is_dir():
            raise KnowledgeBaseError("KB_NOT_FOUND", f"知识库目录不存在：{wiki}")
        for path in sorted(wiki.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            match = FRONT_MATTER.match(text)
            try:
                meta = yaml.safe_load(match.group(1)) if match else {}
            except yaml.YAMLError:
                continue
            if not isinstance(meta, dict):
                continue
            status, access = str(meta.get("status", "")), str(meta.get("访问级别", ""))
            if access == "机密" or status == "已过期" or (status != "已审核" and not self.include_drafts):
                continue
            yield path, meta, text[match.end():] if match else text

    def _item(self, path: Path, meta: dict, body: str) -> KBItem:
        updated = str(meta.get("更新日期", ""))
        try:
            updated_at = datetime.fromisoformat(updated).replace(tzinfo=timezone.utc)
        except ValueError:
            updated_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        return KBItem(
            id=str(path.relative_to(self.root).with_suffix("")), category=str(meta.get("分类", "")),
            title=str(meta.get("title") or path.stem), content=clean_body(body), updated_at=updated_at,
            source="obsidian", confidence="high" if meta.get("status") == "已审核" else "medium",
            external_use_allowed=meta.get("访问级别") == "公开",
        )

    def list_items(self, categories: list[str]) -> list[KBItem]:
        wanted = set(categories)
        return [self._item(path, meta, body) for path, meta, body in self._pages()
                if not wanted or str(meta.get("分类", "")) in wanted]

    def search(self, query: str, categories: list[str], top_k: int = 8) -> list[KBItem]:
        terms = [term for term in query.casefold().split() if term]
        items = self.list_items(categories)
        scored = [(sum((item.title + item.content).casefold().count(term) for term in terms), item) for item in items]
        return [item for score, item in sorted(scored, key=lambda pair: -pair[0]) if score][:top_k]
