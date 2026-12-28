"""核对回答：里面的单号和数字，在问题或工具结果里找得到吗。只用来标记，不拦截。

另外看一件事：一次都没查就说没有权限，说得对不对。
"""
import json
import re
import unicodedata
from collections.abc import Iterable
from decimal import Decimal

_REFERENCE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,8}-?\d{3,}(?:-\d+)*(?![A-Za-z0-9])")
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?![\d])")
_FORMULA = re.compile(r"(\d+(?:\.\d+)?)\s*[^\d\s×*+＋÷/=−－–-]{0,4}\s*([×*+＋÷/−－–-])\s*(\d+(?:\.\d+)?)\s*[^\d\s=]{0,4}\s*=\s*(\d+(?:\.\d+)?)")
_DATE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,4}\s*[年月日号点:：/]\s*\d{0,2}")


_DENIAL = re.compile(r"[^。；！？\n]*(?:没有[^。；！？\n]{0,30}权限|没权限|无权|权限不[够足])[^。；！？\n]*")
_LOOK, _DO = re.compile("查|看|读"), re.compile("开|建|办|派|做|发")
_FILLER = re.compile(r"没有|权限|查看|查询|这类|内容|相关|信息|你在|ERP|[里的和或、单\s]")


def _pairs(text: str) -> set[str]:
    text = _FILLER.sub(" ", text)
    return {text[place:place + 2] for place in range(len(text) - 1) if " " not in text[place:place + 2]}


def unfounded_denial(answer: str, question: str, topics: Iterable[str], deeds: Iterable[str]) -> bool:
    """说了没有权限，可是他看不了的内容、办不了的事里都没有这一类。只在一次都没查过时用：查过、被拒了的不归这里管。"""
    topics, deeds = list(topics), list(deeds)
    for claim in _DENIAL.findall(answer):
        about = _pairs(claim) or _pairs(question)
        known = topics if _LOOK.search(claim) and not _DO.search(claim) else topics + deeds
        if not any(about & _pairs(topic) for topic in known):
            return True
    return False


def normalize(text: str) -> str:
    """全角转半角，去掉千分位逗号，方便比对数字。"""
    text = text.translate({code: code - 0xFEE0 for code in range(0xFF10, 0xFF1A)}).replace("，", ",")
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)


def plain(text: str) -> str:
    """只留字、数字和规格里的符号，好比对原话：标点、空格、全角半角都不算差别。"""
    text = unicodedata.normalize("NFKC", text).lower().replace("×", "*")
    return re.sub(r"(?<!\d)\.|\.(?!\d)|[^\w.*#]|_", "", text)


def numbers(text: str) -> set[str]:
    return {value.rstrip("0").rstrip(".") if "." in value else str(int(value)) for value in _NUMBER.findall(normalize(text))}


def without_references(text: str) -> str:
    """去掉单号和日期，剩下的数字才算数量。"""
    return _DATE.sub(" ", _REFERENCE.sub(" ", normalize(text)))


def references(text: str) -> set[str]:
    return {value.upper() for value in _REFERENCE.findall(text)}


def _worked_out(text: str, known: set[str]) -> set[str]:
    """回答里写了算式、两边数字都有来源、结果也算对的，结果算有来源。例如 80 × 8 = 640。"""
    known = set(known)
    for left, sign, right, total in _FORMULA.findall(text):
        a, b, c = Decimal(left), Decimal(right), Decimal(total)
        value = {"×": a * b, "*": a * b, "+": a + b, "＋": a + b}.get(sign, a - b if sign in "-−－–" else None)
        if value is None and b:
            value = a / b
        if value is not None and abs(value - c) < Decimal("0.01") and {n for n in numbers(f"{left} {right}") if len(n) > 1} <= known:
            known |= numbers(total)
    return known


def unverified(answer: str, evidence: Iterable) -> list[str]:
    """回答里有、但问题和工具结果里都没有的单号和数字。

    日期写法太多（12月5日、12/5）、个位数多半是序号或张数，都不查，免得误报太多。
    """
    source = " ".join(item if isinstance(item, str) else json.dumps(item, ensure_ascii=False) for item in evidence)
    known_refs, known_numbers = references(source), _worked_out(normalize(answer), numbers(source))
    missing = sorted(ref for ref in references(answer) if ref not in known_refs)
    return missing + sorted(value for value in numbers(without_references(answer)) if value not in known_numbers and len(value) > 1)
