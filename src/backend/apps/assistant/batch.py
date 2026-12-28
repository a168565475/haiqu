"""一次办几条时，名单是不是他说的。模型只能报出是哪几条，每一条程序都要对得上他的话；不能由模型自己凑。

说“前两张、第三个”的，按上一次回答里出现的先后去数，数出来的就是这几条才行。
"""
import re
import unicodedata
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

from rest_framework.exceptions import ValidationError

from .asking_now import without_names
from .memory import Said, plain
from .pages import Missing
from .spoken import as_count, requests

_N = r"(\d+|[一两二三四五六七八九十]+)"
_UNIT = "(?:项|张|单|个|条)"
_NOT_TIME = "(?!月|星期|礼拜|小时|钟)"  # “后三个月”不是在数条数
_TOGETHER = re.compile(rf"都|全部|所有|一起|这些|那些|以上|[这那]几{_UNIT}|[这那前后头]{_N}{_UNIT}{_NOT_TIME}|第{_N}")
_FIRST = re.compile(rf"[前头]{_N}{_UNIT}{_NOT_TIME}")
_LAST = re.compile(rf"后{_N}{_UNIT}{_NOT_TIME}")
_THESE = re.compile(rf"[这那]{_N}{_UNIT}{_NOT_TIME}")
_NTH = re.compile(rf"第{_N}(?:{_UNIT}|(?=[、,，和跟与及]))")


@dataclass(frozen=True)
class Entry:
    """能认出来的一条：单号，工作另有标题。"""

    number: str
    title: str = ""

    @property
    def shown_as(self) -> str:
        return self.title or self.number


@dataclass(frozen=True)
class Target:
    entry: Entry
    named: Callable[[str], bool]  # 这句话里点到它的名了没有
    who: str = ""  # 是谁的活


class NotNamed(ValidationError):
    """他说要办几条，可是没说清是哪几条。"""


@contextmanager
def asks_which(field: str):
    """没说清是哪几条时，算缺了 ``field`` 这一项；别的毛病（报错了名单、条数对不上）照原样退给模型改。"""
    try:
        yield
    except NotNamed as exc:
        raise Missing(field, str(exc.detail[0])) from None


def _normal(text: str) -> str:
    return re.sub(r"\s*-\s*", "-", unicodedata.normalize("NFKC", text).upper())


def _bare(text: str) -> str:
    """数“第几个”时标点有用：“第一、三张”去掉顿号就看不懂了。"""
    return re.sub(r"\s+", "", _normal(text))


def _number_pattern(number: str) -> str:
    """单号要整个对得上：说 HT90003-10 不算说了 HT90003-1。只说数字部分也算。"""
    number = number.upper()
    digits = re.sub(r"^[A-Z]+-?", "", number)
    forms = [rf"(?<![A-Z\d]){re.escape(number)}"] + ([rf"(?<![\d-]){re.escape(digits)}"] if len(digits) >= 4 else [])
    return rf"(?:{'|'.join(forms)})(?!\d|-\d)"


def names_number(text: str, number: str) -> bool:
    return bool(re.search(_number_pattern(number), _normal(text)))


def _places(text: str, entry: Entry) -> list[int]:
    """在这段话里的哪些位置出现过；标题中间的空格和标点不算差别。"""
    patterns = [_number_pattern(entry.number)]
    if len(plain(entry.title)) >= 4:
        patterns.append(r"[\W_]*".join(map(re.escape, plain(entry.title).upper())))
    return [found.start() for pattern in patterns for found in re.finditer(pattern, _normal(text))]


def in_order(text: str, entries: list[Entry]) -> list[Entry] | None:
    """这段话里按先后列了哪几条。前面说一遍、后面又按别的先后列一遍的，分不出来，返回 None。"""
    marks = [entry for _, entry in sorted(((place, entry) for entry in entries for place in _places(text, entry)), key=lambda mark: mark[0])]
    first = list(dict.fromkeys(marks))
    return first if first == list(dict.fromkeys(reversed(marks)))[::-1] else None


def _picked(now: str, order: list[Entry]) -> set[Entry]:
    """“前两张、后三项、第一个和第三个”是哪几条；数不到就报错。"""
    first, last, nth = ([as_count(word) for word in pattern.findall(now)] for pattern in (_FIRST, _LAST, _NTH))
    if max([0, *first, *last, *nth]) > len(order) or 0 in nth:
        raise ValidationError(f"上一次只列了 {len(order)} 条，数不出他说的是哪几条。请他说单号或内容。")
    picked = [entry for count in first for entry in order[:count]] + [entry for count in last for entry in order[-count:]] + [order[index - 1] for index in nth]
    return set(picked)


def _counts_by_place(now: str) -> bool:
    return any(pattern.search(now) for pattern in (_FIRST, _LAST, _NTH))


def check_places(said: Said, targets: list[Entry], known: list[Entry]) -> None:
    """``known`` 是他的话里可能指到的全部单据。上一次的回答和待办卡都数一遍，数出来不是同一批就不算。"""
    now = _bare(said.words[-1])
    results = []
    for text in (said.shown, "\n".join(said.listed)):
        order = in_order(text, known)
        if order is None:
            raise ValidationError("上一次回答里先后列得不一样，分不出他说的是哪几条。请他说单号或内容。")
        if order:
            results.append(_picked(now, order))
    if not results or any(result != results[0] for result in results):
        raise ValidationError("分不出他说的是哪几条：上一次没有列出来，或者列了两处、先后不一样。请他说单号或内容。")
    if set(targets) != results[0]:
        meant = "、".join(entry.shown_as for entry in results[0])
        raise ValidationError(f"他说的是：{meant}。这里报的不是这几条，请照他说的重新报。")


def check_one(said: Said, target: Target, known: list[Entry]) -> None:
    """只有一条，他说的是“第二个”：也要数得对。点了名的不用数。"""
    if _counts_by_place(_bare(said.words[-1])) and not target.named(said.words[-1]):
        check_places(said, [target.entry], known)


def check_together(said: Said, intent, targets: list[Target], known: list[Entry], names=(), by_quote: bool = False) -> None:
    """两条以上时核对名单。``names`` 是他手下有活的人，用来看他是不是只说了某个人的。

    ``by_quote`` 是词表没认出来、凭模型指的那几个字过来的：他得点名，或者说“这几张、都”，不能当成他答了“好”。
    """
    def requested(text: str) -> bool:
        return requests(without_names(text, said.names), intent.wants, intent.unless, **intent.how)

    now, asks = said.words[-1], requested(said.words[-1])
    adding = not asks and len(said.words) > 1 and requested(said.words[-2])  # 这一问是来补原因的，连上一问一起看
    texts = list(said.words) if by_quote else [said.words[-2], now] if adding else [now]
    agrees = not asks and not adding and not by_quote  # 只答了“好”：就是上一次回答刚列出的那几条
    named = [target for target in targets if any(target.named(text) for text in texts)]
    spoken = plain(" ".join(texts))
    if named:
        extra = [target.entry.shown_as for target in targets if target not in named]
        if extra:
            raise ValidationError(f"他没有说到：{'、'.join(extra)}。只办他点了名的；要一起办，先列给他看，等他说。")
    else:
        if not agrees and not _TOGETHER.search(spoken):
            raise NotNamed("他没有说是哪几条。先列给他看，等他说是哪几条。")
        seen = known_in("\n".join([said.shown, *said.listed]), known)
        missing = [target.entry.shown_as for target in targets if target.entry not in seen]
        if missing:
            raise NotNamed(f"还没有列给他看过：{'、'.join(missing)}。先列出来，等他说“这些都办”再出卡。")
        if _counts_by_place(_bare(now)):
            check_places(said, [target.entry for target in targets], known)
    said_names = {name for name in names if plain(name) in spoken}
    others = [target.entry.shown_as for target in targets if said_names and target.who not in said_names]
    if others:
        raise ValidationError(f"他只说了{'、'.join(sorted(said_names))}的，这些不是：{'、'.join(others)}。")
    counts = {as_count(word) for word in _THESE.findall(_bare(now))}
    if counts and len(targets) not in counts:
        raise ValidationError(f"他说的是 {'、'.join(map(str, sorted(counts)))} 条，这里有 {len(targets)} 条，对不上。先问清楚。")


def known_in(text: str, known: list[Entry]) -> list[Entry]:
    return [entry for entry in known if _places(text, entry)]


def numbers_in(*texts: str) -> set[str]:
    """这些话里像单号的词；是不是真的单据，由调用的人按本人权限去查。"""
    return {word for text in texts for word in re.findall(r"(?<![A-Z\d])[A-Z]{1,6}-?\d{4,}(?:-\d+)*", _normal(text))}
