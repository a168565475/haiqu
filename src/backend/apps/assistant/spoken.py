"""是不是他说的：填表和办事之前核对。单号、料名、数量、日期、要办的事都得是本人的话，文件、备注、查询结果里的不算。"""
import calendar
import re
from datetime import date, timedelta
from decimal import Decimal

from .grounding import normalize, without_references
from .memory import Said, plain

_AGREES = re.compile("填|好|对|是|行|可以|嗯|要|没错|确认")
_AGREE_CHARS = 12
_DROPS = re.compile("算了|不用|先不|不要|别|取消")
_PARTS = re.compile(r"[\s,，、/]+")
_DIGITS = {char: index for index, char in enumerate("零一二三四五六七八九")} | {"两": 2}
_UNITS = {"十": 10, "百": 100, "千": 1000}
_WEEK = "一二三四五六日"
_CN = "[零一二两三四五六七八九十百千万]"


def asked(said: Said, wants: re.Pattern, *, verb: str = "", listed_only: bool = False) -> bool:
    """这一问里他明说了要办这件事；只答了“好、确认”的，要接着上一次的回答。

    ``verb`` 是只说动作不说办什么的词，例如“填上吧”。``listed_only`` 为真时，“好”只认上一次回答里刚列出的，不翻他更早的话。
    """
    now = plain(said.words[-1])
    if wants.search(now):
        return True
    if listed_only and _DROPS.search(now):
        return False
    if listed_only and len(said.words) > 1 and wants.search(plain(said.words[-2])) and wants.search(said.shown):
        return True  # 上一问他说了要办，回答里问他缺的（例如原因），这一问是来补的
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
