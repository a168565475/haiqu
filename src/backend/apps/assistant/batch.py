"""一次办几条时，名单是不是他说的。模型只能报出是哪几条，每一条程序都要对得上他的话；不能由模型自己凑。"""
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from rest_framework.exceptions import ValidationError

from .memory import Said, plain
from .spoken import as_count, requests

_N = r"(\d+|[一两二三四五六七八九十]+)"
_UNIT = "(?:项|张|单|个|条)"
_NOT_TIME = "(?!月|星期|礼拜|小时|钟)"  # “后三个月”不是在数条数
_TOGETHER = re.compile(rf"都|全部|所有|一起|这些|那些|以上|[这那]几{_UNIT}|[这那前后头]{_N}{_UNIT}|第{_N}{_UNIT}")
_HOW_MANY = re.compile(rf"[这那前后头]{_N}{_UNIT}{_NOT_TIME}")
_WHICH = re.compile(rf"第{_N}{_UNIT}")


@dataclass(frozen=True)
class Target:
    title: str
    named: Callable[[str], bool]  # 这句话里点到它的名了没有
    listed: bool  # 上一次回答里列过
    who: str = ""  # 是谁的活


def names_number(text: str, number: str) -> bool:
    """单号要整个对得上：说 HT90003-10 不算说了 HT90003-1。只说数字部分也算。"""
    text = re.sub(r"\s*-\s*", "-", unicodedata.normalize("NFKC", text).upper())
    number = number.upper()
    digits = re.sub(r"^[A-Z]+-?", "", number)
    forms = [rf"(?<![A-Z\d]){re.escape(number)}"] + ([rf"(?<![\d-]){re.escape(digits)}"] if len(digits) >= 4 else [])
    return bool(re.search(rf"(?:{'|'.join(forms)})(?!\d|-\d)", text))


def check_together(said: Said, wants: re.Pattern, unless: re.Pattern | None, targets: list[Target], names=()) -> None:
    """两条以上时核对名单。``names`` 是他手下有活的人，用来看他是不是只说了某个人的。"""
    now, asks = said.words[-1], requests(said.words[-1], wants, unless)
    adding = not asks and len(said.words) > 1 and requests(said.words[-2], wants, unless)  # 这一问是来补原因的，连上一问一起看
    texts = [said.words[-2], now] if adding else [now]
    agrees = not asks and not adding  # 只答了“好”：就是上一次回答刚列出的那几条
    named = [target for target in targets if any(target.named(text) for text in texts)]
    spoken = plain(" ".join(texts))
    if named:
        extra = [target.title for target in targets if target not in named]
        if extra:
            raise ValidationError(f"他没有说到：{'、'.join(extra)}。只办他点了名的；要一起办，先列给他看，等他说。")
    else:
        if not agrees and not _TOGETHER.search(spoken):
            raise ValidationError("他没有说是哪几条。先列给他看，等他说是哪几条。")
        missing = [target.title for target in targets if not target.listed]
        if missing:
            raise ValidationError(f"还没有列给他看过：{'、'.join(missing)}。先列出来，等他说“这些都办”再出卡。")
    said_names = {name for name in names if plain(name) in spoken}
    others = [target.title for target in targets if said_names and target.who not in said_names]
    if others:
        raise ValidationError(f"他只说了{'、'.join(sorted(said_names))}的，这些不是：{'、'.join(others)}。")
    counts = {as_count(word) for word in _HOW_MANY.findall(plain(now))} or ({len(_WHICH.findall(plain(now)))} - {0})
    if counts and len(targets) not in counts:
        raise ValidationError(f"他说的是 {'、'.join(map(str, sorted(counts)))} 条，这里有 {len(targets)} 条，对不上。先问清楚。")
