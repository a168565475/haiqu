"""资料库按词找页。中文没有空格，按两字词比；英文和数字按整词比。获客挑方法、挑页面也用同一份分词。"""
import re
from collections.abc import Iterable

from .base import KBItem

FILLER = re.compile("我们|你们|咱们|有没有|是不是|要不要|怎么办|怎么样|怎么|多少|什么|哪些|哪个|多久|可以|需要|请问|[的吗呢了是要有在]")  # 问话里的虚词，不拿来比
ENOUGH = 0.6  # 没有整个关键词对上时，两字词至少对上这么多才算


def terms(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{2,}", str(text).lower()))
    for run in re.findall(r"[一-鿿]+", str(text)):
        tokens.update(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).casefold()


def _count(word: str, text: str) -> int:
    """整个关键词出现几次。英文和数字要是完整的词：MOQ 不算在 MOQs 以外的长词里，XY-12 不算 XY-121。"""
    if re.fullmatch(r"[\x00-\x7f]+", word):
        return len(re.findall(rf"(?<![a-z0-9]){re.escape(word)}(?:s|es)?(?![a-z0-9])", text))
    return text.count(word)


def score(words: Iterable[str], title: str, content: str) -> float:
    """几个关键词是同一件事的几种说法，取对得最好的一种，别的说法对上了再加一点。"""
    title, content, found = _plain(title), _plain(content), []
    title_terms, content_terms = terms(title), terms(content)
    for word in filter(None, (_plain(word).strip() for word in words)):
        here = _count(word, content)
        points = 10 * min(_count(word, title), 1) + (1 + min(here, 5) if here else 0)  # 整个词对上一次就该找得到，例如 GS
        pieces = terms(FILLER.sub(" ", word))
        if pieces:
            in_title, in_content = len(pieces & title_terms) / len(pieces), len(pieces & content_terms) / len(pieces)
            points += 6 * in_title + (3 * in_content if in_content >= ENOUGH or points else 0)
        found.append(points)
    found.sort(reverse=True)
    return found[0] + 0.3 * sum(found[1:]) if found else 0.0


def rank(words: Iterable[str], items: Iterable[KBItem], top_k: int) -> list[KBItem]:
    words = list(words)
    scored = [(score(words, item.title, item.content), item) for item in items]
    return [item for points, item in sorted(scored, key=lambda pair: (-pair[0], pair[1].title)) if points >= 1.5][:top_k]
