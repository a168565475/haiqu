"""是不是他说的：填表和办事之前核对。单号、料名、数量、日期、要办的事都得是本人的话，文件、备注、查询结果里的不算。"""
import calendar
import re
from datetime import date, time, timedelta
from decimal import Decimal

from .grounding import normalize, without_references
from .memory import Said, plain

_AGREES = re.compile("填|好|对|是|行|可以|嗯|要|没错|确认")
_AGREE_CHARS = 12
_DROPS = re.compile("算了|不用|先不|不要|别|取消")
_CLAUSE = re.compile(r"(?<=[，,。；;！!？?\n])")
_ASKS = re.compile("要不要|该不该|是不是|为什么|为啥|有没有|了吗|了没|哪些|哪几|哪项|什么时候")  # 在问情况或商量，不是要办
_PARTS = re.compile(r"[\s,，、/]+")
_DIGITS = {char: index for index, char in enumerate("零一二三四五六七八九")} | {"两": 2}
_UNITS = {"十": 10, "百": 100, "千": 1000}
_WEEK = "一二三四五六日"
_CN = "[零一二两三四五六七八九十百千万]"


def requests(text: str, wants: re.Pattern, unless: re.Pattern | None) -> bool:
    """有一小句是明说要办的；“要不要停、停了吗”是在商量和问情况，不算。"""
    if unless is not None and unless.search(plain(text)):
        return False
    return any(wants.search(clause) and not _ASKS.search(clause) for clause in map(plain, _CLAUSE.split(text)))


def asked(said: Said, wants: re.Pattern, *, verb: str = "", listed_only: bool = False, unless: re.Pattern | None = None,
          agreeing: bool = True) -> bool:
    """这一问里他明说了要办这件事；只答了“好、确认”的，要接着上一次的回答。

    ``verb`` 是只说动作不说办什么的词，例如“填上吧”。``listed_only`` 办事时用：提问和商量不算；“好”只认上一次回答里刚列出的，不翻他更早的话。
    ``unless`` 是意思相反的说法，这一问里有就不算。``agreeing`` 为假时，只答“好、确认”不算。
    """
    now = plain(said.words[-1])
    if requests(said.words[-1], wants, unless) if listed_only else wants.search(now):
        return True
    if listed_only and (_DROPS.search(now) or _ASKS.search(now) or (unless is not None and unless.search(now))):
        return False
    if listed_only and len(said.words) > 1 and requests(said.words[-2], wants, unless) and wants.search(said.shown):
        return True  # 上一问他说了要办，回答里问他缺的（例如原因），这一问是来补的
    if not agreeing:
        return False
    agrees = (verb and verb in now) or (len(now) <= _AGREE_CHARS and _AGREES.search(now))
    earlier = [said.shown] if listed_only else [*said.words, said.shown]
    return bool(agrees and wants.search(" ".join(earlier)))


def knows_task(said: Said, number: str) -> bool:
    digits = re.sub(r"^[A-Za-z]+", "", number)
    return (said.has(number) or (len(digits) >= 4 and said.has(digits)) or said.showed(number)
            or number in said.page.split())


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
        found |= {today + timedelta(days=days) for word, days in (("今天", 0), ("明天", 1), ("大后天", 3)) if word in text}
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
