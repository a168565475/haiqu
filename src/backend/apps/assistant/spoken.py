"""是不是他说的：填表和办事之前核对。单号、料名、数量、日期、要办的事都得是本人的话，文件、备注、查询结果里的不算。"""
import calendar
import re
from dataclasses import replace
from datetime import date, time, timedelta
from decimal import Decimal

from .asking_now import CLAUSE, SENTENCE, Piece, about_himself, adds_to_it, asking, not_asking_for, off_the_point, only_background, pieces, requests, says_no, takes_back, wanders, why_not, without_names
from .grounding import normalize, without_references
from .memory import Said, plain

_AGREES = re.compile("填|好|对|是|行|可以|嗯|要|没错|确认")
_AGREE_CHARS = 12
_SAYS_YES = re.compile("^(嗯|好|对|是|行|可以|要|没错|确认|就|那就|那|ok|填)", re.I)
_DROPS = re.compile("算了|不用|先不|不要|别|取消")
_DROPS_ALL = re.compile("算了|先不|还是别|不用了|不要了|取消")
_WAITS = re.compile("[？?]|还缺|还差|请.{0,12}(说|告诉|补|选|填|写)")
_PROPOSES = re.compile(f"{_WAITS.pattern}|确认|的话|回复|说一声")
_PARTS = re.compile(r"[\s,，、/]+")
_DIGITS = {char: index for index, char in enumerate("零一二三四五六七八九")} | {"两": 2}
_UNITS = {"十": 10, "百": 100, "千": 1000}
_WEEK = "一二三四五六日"
_CN = "[零一二两三四五六七八九十百千万]"


def asked(said: Said, wants: re.Pattern, *, verb: str = "", listed_only: bool = False, unless: re.Pattern | None = None,
          dated: bool = False, final: bool = False, blames: bool = False) -> bool:
    """这一问里他明说了要办这件事；只答了“好、确认”的，要接着上一次的回答。

    ``verb`` 是只说动作不说办什么的词，例如“填上吧”。``listed_only`` 办事时用：提问和商量不算；“好”只认上一次回答里刚列出的，不翻他更早的话。
    ``unless`` 是意思相反的说法，这一问里有就不算。``dated``、``final``、``blames`` 见 ``asking_now``；``final`` 的只答“好、确认”不算。
    """
    now = plain(said.words[-1])
    def requested(text: str) -> bool:
        return requests(without_names(text, said.names), wants, unless, dated=dated, final=final, blames=blames)

    if listed_only and takes_back(now):
        return False
    if requested(said.words[-1]) if listed_only else wants.search(now):
        return True
    if listed_only and (_DROPS.search(now) or asking(said.words[-1]) or (unless is not None and unless.search(now))):
        return False
    adds = listed_only and len(said.words) > 1 and (adds_to_it(without_names(said.words[-1], said.names), final=final) or said.showed(said.words[-1]))
    if adds and not small_talk(said.words[-1]) and requested(said.words[-2]) and (
            said.offered or (wants.search(said.shown) and _WAITS.search(said.shown))):
        return True  # 上一问他说了要办，回答里问他缺的（例如原因），这一问是来补的；卡已经放好了的不算
    if final:
        return False
    agrees = (verb and verb in now) or (len(now) <= _AGREE_CHARS and _AGREES.search(now))
    if listed_only and not (_SAYS_YES.search(now) and adds_to_it(said.words[-1])):
        return False
    if listed_only:  # 办事时，上一次回答得是在问他要不要办、请他确认，光提到这几个字不算
        return bool(agrees and any(wants.search(sentence) and _PROPOSES.search(sentence) for sentence in SENTENCE.split(said.shown)))
    return bool(agrees and wants.search(" ".join([*said.words, said.shown])))


_CHAT = re.compile("(知道|晓得|收到|看到|听到|清楚|好|行|可以|要得|得|妥|没问题|嗯|哦|噢|明白|了解|懂|谢谢|多谢|谢|辛苦|麻烦|okay|ok+|没事|没关系|对|是"
                   "|就这样|先这样|这样|这些|我|你|您|了|的|吧|啊|呀|哈|嘛|嘞|哒|滴|呐|呢|啦|喽|那|就|都)+", re.I)


def small_talk(text: str) -> bool:
    """整句只有应声、客气话。"""
    return bool(_CHAT.fullmatch(plain(text)))


def clauses_with(text: str, quote: str) -> list[str]:
    """``quote`` 落在这段话的哪几小句里。"""
    quote = plain(quote)
    return [clause for clause in map(plain, CLAUSE.split(text)) if clause and (quote in clause or clause in quote)]


def _holding(text: str, quote: str) -> list[Piece]:
    quoted = clauses_with(text, quote)
    return [piece for piece in pieces(text) if any(clause in piece.text for clause in quoted)]


def _asks_for(text: str, quote: str, blames: bool) -> bool:
    inside = _holding(text, quote)
    if not inside or off_the_point(text) or any(small_talk(piece.text) or about_himself(piece.raw) or piece.asked_near or not_asking_for(piece) for piece in inside):
        return False
    return not all(wanders(piece, blames) for piece in inside)


def _waits_for(said: Said, wants: re.Pattern, verb: str) -> bool:
    """上一次回答正等他补这件事缺的：放了这件事的选项卡，或者有一句话在问这件事、在说还缺什么。只是提到不算。"""
    return verb in said.offered or any(wants.search(sentence) and _WAITS.search(sentence) for sentence in SENTENCE.split(said.shown))


def pointed(said: Said, quote: str, wants: re.Pattern, unless: re.Pattern | None, verb: str, *, dated: bool = False, blames: bool = False) -> Said | None:
    """模型指出他是用哪几个字要求办的，补上词表认不出的说法。认了就返回收窄过的 ``Said``，后面的核对只看得到这些。

    程序核得了的只有：是他自己说的，那一句不是在问、不是应声，没有说反话。是不是真要办这件事核不了，
    所以单号、原因、派给谁、是哪一项都不能从别的问里拿：指的是这一问的字，就只看这一问说的、他在卡上点的填的、他开着的页面。
    指的是上一问的字，要上一次回答正等他补这件事，上一问和那次回答才一起看。有外面来的字时整个不用（见 ``action_tools.requested``）。
    """
    quote, now, bare = plain(without_names(said.mask(quote), said.names)), said.words[-1], without_names(said.words[-1], said.names)
    if len(quote) < 2 or small_talk(now) or _DROPS_ALL.search(plain(now)) or takes_back(now) or (unless is not None and unless.search(plain(now))):
        return None
    reason = why_not(bare, wants, dated=dated, blames=blames)
    if reason and not only_background(_holding(bare, quote), wants, reason, blames=blames):
        return None  # 话里说到了这件事，可是在问、在说以前……：换着指别的字也不算
    if not wants.search("别做") and any(map(says_no, pieces(bare))):
        return None  # 只有“暂停”会用“先别碰”来说
    if quote in plain(bare):
        return replace(said, words=(*said.typed, now), shown="", listed=(), chosen_before=()) if _asks_for(bare, quote, blames) else None
    before = tuple(text for text in said.words[-2:-1] if text not in said.typed)
    # 要求是上一问说的，这一问是来补的，不是在问别的
    others = not adds_to_it(bare) or any(asking(clause, looking=True) for clause in CLAUSE.split(now))
    asked_for = without_names(before[0], said.names) if before else ""
    if before and not others and quote in plain(asked_for) and _asks_for(asked_for, quote, blames) and _waits_for(said, wants, verb):
        return replace(said, words=(*said.typed, *before, now))
    return None


def knows_task(said: Said, number: str) -> bool:
    digits = re.sub(r"^[A-Za-z]+", "", number)
    return (said.has(number) or (len(digits) >= 4 and said.has(digits)) or said.showed(number)
            or number in said.page.split() or number in said.meant)


def knows_material(said: Said, text: str) -> bool:
    known = " ".join(said.meanings)
    return all(said.has(part) or said.showed(part) or plain(part) in plain(known) for part in _PARTS.split(text) if part)


def knows_person(said: Said, name: str) -> bool:
    return said.has(name) or said.showed(name) or plain(name) in plain(" ".join(said.meanings))


def made_of_his_words(said: Said, text: str) -> bool:
    """写进单据给别人看的话，只能用他说过的字拼：可以删、可以换先后，不能加。每一截至少两个字，数字要整个对得上。

    他只答了“好”的，刚列给他看的那句也算。
    """
    now = plain(said.words[-1])
    sources = [plain(source) for source in (*said.words, *([said.shown] if len(now) <= _AGREE_CHARS and _AGREES.search(now) else []))]
    rest = plain(said.mask(text))
    if not rest or set(re.findall(r"\d+", rest)) - set(re.findall(r"\d+", " ".join(sources))):
        return False
    reached = {0}  # 从头拼到哪几个位置都说得通
    for start in range(len(rest)):
        if start in reached:
            for end in range(start + 2, len(rest) + 1):
                if not any(rest[start:end] in source for source in sources):
                    break
                reached.add(end)
    return len(rest) in reached


def _chinese(word: str) -> int:
    total = part = digit = 0
    unit = 1
    for char in word:
        if char in _DIGITS:
            digit, unit = _DIGITS[char], 1 if char == "零" else unit
        elif char == "万":
            total, part, digit, unit = (total + part + digit) * 10000, 0, 0, 10000
        else:
            unit = _UNITS[char]
            part, digit = part + (digit or 1) * unit, 0
    return total + part + digit * (unit // 10 if unit > 10 else 1)  # “两百五”是 250


def as_count(word: str) -> int:
    return int(word) if word.isdigit() else _chinese(word)


def said_numbers(texts) -> set[Decimal]:
    """他说过的数，单号和日期里的不算。"""
    found = set()
    for text in texts:
        text = without_references(text)
        for number, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([百千万]?)", text):
            found.add(Decimal(number) * {**_UNITS, "万": 10000}.get(unit, 1))
        found |= {Decimal(_chinese(word)) for word in re.findall(rf"{_CN}{{1,12}}", text)}
    return found


def as_day(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def said_dates(texts, today: date) -> set[date]:
    """他说过的日子：几月几号、几号、明天、下周三、几天后、月底、年底。没写年月的取今天往后最近的。"""
    found = set()
    monday = today - timedelta(days=today.weekday())
    for text in map(normalize, texts):
        for year, month, day in re.findall(r"(?:(\d{4})\s*[-/.年]\s*)?(\d{1,2})\s*[-/月]\s*(\d{1,2})", text):
            value = as_day(int(year or today.year), int(month), int(day))
            found.add(value if year or not value or value >= today else as_day(today.year + 1, int(month), int(day)))
        for day in re.findall(r"(?<![\d月/-])(\d{1,2})\s*[号日]", text):
            months = ((today.year + (today.month + step - 1) // 12, (today.month + step - 1) % 12 + 1) for step in range(3))
            found.add(next((value for month in months if (value := as_day(*month, int(day))) and value >= today), None))
        found |= {today + timedelta(days=days) for word, days in (("今天", 0), ("今早", 0), ("今晚", 0), ("明天", 1), ("明早", 1), ("明晚", 1), ("大后天", 3)) if word in text}
        if re.search("(?<!大)后天", text):
            found.add(today + timedelta(days=2))
        for later, name in re.findall(r"(下*)个?(?:周|星期|礼拜)([一二三四五六日天])", text):
            value = monday + timedelta(days=7 * len(later) + _WEEK.index(name.replace("天", "日")))
            found.add(value if later or value >= today else value + timedelta(days=7))
        for days in re.findall(rf"(\d+|{_CN}+)\s*天(?:后|内|以内|之内|以后|之后)", text):
            count = int(days) if days.isdigit() else _chinese(days)
            found.add(today + timedelta(days=count) if count <= 730 else None)
        if re.search("月底|月末", text):
            ahead = as_day(today.year + today.month // 12, today.month % 12 + 1, 1) if "下" in text else today
            found.add(ahead.replace(day=calendar.monthrange(ahead.year, ahead.month)[1]))
        if "年底" in text:
            found.add(date(today.year, 12, 31))
    return found - {None}


_HOUR = "(\\d{1,2}|[一二两三四五六七八九十]{1,3})"
_CLOCK = re.compile(rf"(凌晨|早上|上午|中午|下午|傍晚|晚上)?\s*{_HOUR}\s*(?:点钟?|:|时)\s*(半|[0-5]\d|[一二三四五]?十[一二三四五六七八九]?)?")


def said_times(texts) -> set[time]:
    """他说过的钟点。没说上午下午的，两个都算。"""
    found = set()
    for text in map(normalize, texts):
        for period, hour, minute in _CLOCK.findall(text):
            hour = int(hour) if hour.isdigit() else _chinese(hour)
            minute = 30 if minute == "半" else int(minute) if minute.isdigit() else _chinese(minute) if minute else 0
            late = period in ("下午", "傍晚", "晚上") or (period == "中午" and hour < 11)
            hours = {hour + 12} if late and hour < 12 else {hour, hour + 12} if not period and hour < 12 else {hour}
            found |= {time(value, minute) for value in hours if value < 24 and minute < 60}
    return found
