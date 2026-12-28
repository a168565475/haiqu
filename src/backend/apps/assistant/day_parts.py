"""派活时说的“明早、中午前、下班前”是几点。厂里的说法不一样，只改上面这几个钟点。

取他说的那一段的最后一刻；“下午前、晚上前”取那一段开始的时候。卡上写着几点，他点确认前看得见。
听不准的不猜：表里没有的（上班前）、分不清上下午的（四点）、一天说了几段分不出哪段要交的，都让模型去问他。
"""
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, time

from .grounding import normalize
from .spoken import _CLOCK, said_dates, said_times

EARLY = time(10)  # 明早、早上、一早
NOON = time(12)  # 上午、中午、中午前；“下午前”
DAY_END = time(18)  # 下午、傍晚、下班前；“晚上前”；只说了哪天的也按这个
NIGHT = time(21)  # 晚上、今晚

# 说法：（哪几个词，这一段的末尾，后面带“前”的时候）。钟点是空的，表里没有，要问
PARTS = (
    ("一大早|大清早|清早|早上|早晨|一早(?!班)", EARLY, EARLY), ("上午", NOON, EARLY), ("中午|晌午|午饭", NOON, NOON), ("下午|午后", DAY_END, NOON), ("傍晚|天黑|下班|收工", DAY_END, DAY_END),
    ("晚上|夜里", NIGHT, DAY_END), ("一?上班(?=的?时候|之?前|以前|就|[,，。]|$)|凌晨|半夜|天亮|早饭|晚饭", None, None))
_NUMBER = "(?:[0-9]+|[零一二两三四五六七八九十百]+)"
_DAY = re.compile(r"大后天|后天|今天|明天|[今明](?=[早晚])|(?:\d{4}\s*[-/.年]\s*)?\d{1,2}\s*[-/月]\s*\d{1,2}\s*[号日]?|\d{1,2}\s*[号日]|下*个?(?:周|星期|礼拜)[一二三四五六日天]|"
                  rf"{_NUMBER}\s*天(?:以后|之后|以内|之内|后|内)|月底|月末|年底")
_PART = re.compile("|".join(f"(?P<p{index}>{words})" for index, (words, *_) in enumerate(PARTS)))
_SHORT = {"早": "早上", "晚": "晚上"}  # “明早”拆成明天、早上
_SAME_AS = {"夜里": "晚上", "晌午": "中午", "午饭": "中午", "午后": "下午", **dict.fromkeys(("一大早", "大清早", "清早", "一早", "早晨"), "早上")}  # 后面跟着几点时，换成认得的说法
_BEFORE, _AFTER = re.compile(r"\s*(?:之?前(?!后)|以前)"), re.compile(r"\s*(?:之后|以后|过后|后)")
_OF = re.compile(r"\s*(?:的?[那这]|的(?!时候))")  # “早上那批货”说的是货
_HAND_IN = re.compile("交(?!货|期|代|接|班)|给我|报(?!废|价|销)|(?:弄|盘|做|办|搞|查|核|点|数|修|装|送|写|补|改|喷|画|填|理|清|搬|排)(?:完|好)|完成|搞定|到位|交差|结束|送到|回话|回我|告诉我|就?要(?=$|[,。])|出结果")
_HIS_OWN = re.compile(r"[,\s]*(?:我|咱|客户|老板)|.{0,6}(?:不在|开会|要用|来[拿看取验])")  # “下午我不在”


@dataclass(frozen=True)
class Spoken:
    clock: time | None = None
    words: str = ""  # 他说的是哪几个字，按表填的才有，回答里要说一句
    ask: str = ""  # 定不下来的，让模型去问


@dataclass(frozen=True)
class _Part:
    words: str
    clocks: frozenset  # 一个是定了；几个是分不清上下午；空的是表里没有
    exact: bool
    close: bool  # 紧跟在日子后面
    hands_in: bool
    aside: bool  # 说的是别的安排：“下午我不在”


def _parts(text: str, day: date, today: date) -> tuple[bool, list[_Part]]:
    """这句话里有没有说到这一天；说到的话，后面跟着哪几段。到说另一天为止。"""
    days, mentioned, found = list(_DAY.finditer(text)), False, []
    for index, said in enumerate(days):
        short = said[0] in ("今", "明")
        if day not in said_dates([said[0] + "天" if short else said[0]], today):
            continue
        mentioned = True
        rest = text[said.end():days[index + 1].start() if index + 1 < len(days) else len(text)]
        rest = _SHORT[rest[0]] + rest[1:].removeprefix("上") if short else rest
        found += _within(rest, said[0], short)
    return mentioned, found


def _is_part(what) -> bool:
    return isinstance(what, re.Match) and what.re is _PART


def _within(rest: str, day: str, short: bool) -> list[_Part]:
    places, clocks = [], [clock for clock in _CLOCK.finditer(rest) if said_times([clock[0]])]
    for part in _PART.finditer(rest):
        if not any(clock.start() <= part.start() < clock.end() for clock in clocks) and not _OF.match(rest, part.end()) and not _AFTER.match(rest, part.end()):
            places.append((part.start(), part.end(), part))
    for clock in clocks:
        named = next((part for part in _PART.finditer(rest) if part.end() == clock.start()), None)  # “夜里十一点”
        places = [place for place in places if place[2] is not named and not (named and place[0] == named.start())]
        places.append((named.start() if named else clock.start(), clock.end(), clock if not named else named[0]))
    places.sort(key=lambda place: place[0])
    places = [place for index, place in enumerate(places) if not (index and place[0] == places[index - 1][1] and not _is_part(places[index - 1][2]))]  # “五点下班前”就是五点
    found = []
    for index, (start, end, what) in enumerate(places):
        before = _BEFORE.match(rest, end)
        stop = before.end() if before else end
        tail = rest[stop:places[index + 1][0] if index + 1 < len(places) else len(rest)]
        close = not rest[:start].strip(" 的")
        shown = day + rest[0] + rest[2:stop] if short and not start else day + ("天" if short else "") + rest[start:stop]  # “明早”照他说的写回去
        words = shown.replace(" ", "")
        if _is_part(what):
            _, last, first = PARTS[int(what.lastgroup[1:])]
            clock = first if before else last
            clocks_of, exact = frozenset([clock] if clock else ()), False
        else:
            text = _SAME_AS.get(what, what) + rest[start + len(what):end] if isinstance(what, str) else what[0]
            clocks_of, exact = frozenset(said_times([text])), True
        found.append(_Part(words, clocks_of, exact, close, bool(before or _HAND_IN.search(tail)), bool(_HIS_OWN.match(tail))))
    return found


def _settled(parts: list[_Part]) -> Spoken | None:
    if not any(part.close or (part.hands_in and not part.aside) for part in parts):
        return None
    usable = [part for part in parts if not part.aside] or parts
    usable = [part for part in usable if part.hands_in] or usable
    if len({part.clocks for part in usable}) > 1 or (len(usable) > 1 and not usable[0].clocks):
        return Spoken(ask=f"他说了{'、'.join(f'“{part.words}”' for part in usable)}，分不出几点要交。先问他几点，不要替他定。")
    part = usable[0]
    if len(part.clocks) == 1:
        return Spoken(next(iter(part.clocks)), "" if part.exact else part.words)
    if part.clocks:
        return Spoken(ask=f"他说的“{part.words}”分不清是上午还是下午。先问他，不要替他定。")
    return Spoken(ask=f"他说的是“{part.words}”，不知道厂里算几点。先问他几点，不要替他定。")


def said_clock(texts: Iterable[str], day: date, today: date) -> Spoken | None:
    """这一天他说的是几点。先看最近说到这一天的那一问；没说哪一段的返回空。"""
    for text in reversed(list(texts)):
        mentioned, parts = _parts(normalize(text), day, today)
        if mentioned:
            return _settled(parts)
    return None
