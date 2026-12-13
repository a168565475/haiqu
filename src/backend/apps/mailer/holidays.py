"""收件人所在国家的公共假期：假期当天不发信，顺延到对方下一个工作日。

只收全国性的法定假日（不含州、省、地区性的），外加欧美澳新的圣诞新年假期（12 月 24 日到 1 月 1 日，
多数公司放假或无人看邮件）。日本收年末年始。没列出的国家只按周末判断。
"""
from datetime import date, timedelta
from functools import lru_cache

MON, TUE, WED, THU, FRI, SAT, SUN = range(7)

# 圣诞新年假期适用的国家（欧洲、美洲、澳新）
XMAS_BREAK = {
    "DE", "AT", "CH", "NL", "BE", "LU", "FR", "IT", "ES", "PT", "GB", "IE", "DK", "SE", "NO", "FI", "PL", "CZ",
    "SK", "HU", "SI", "HR", "EE", "LV", "LT", "GR", "RO", "BG", "US", "CA", "MX", "BR", "AR", "CL", "AU", "NZ", "ZA",
}


def easter(year: int) -> date:
    """复活节（格里历，匿名算法）。"""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """某月第 n 个星期几；n = -1 为最后一个。"""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = (date(year, month + 1, 1) if month < 12 else date(year + 1, 1, 1)) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(day: date, saturday_to_friday: bool = False) -> date:
    """周末遇到的固定假日：顺延到周一（美国周六的提前到周五）。"""
    if day.weekday() == SAT:
        return day - timedelta(days=1) if saturday_to_friday else day + timedelta(days=2)
    if day.weekday() == SUN:
        return day + timedelta(days=1)
    return day


def _rules(country: str, year: int) -> dict[date, str]:
    e = easter(year)
    egg = {
        "maundy": (e - timedelta(days=3), "濯足节"), "gf": (e - timedelta(days=2), "耶稣受难日"),
        "em": (e + timedelta(days=1), "复活节星期一"), "asc": (e + timedelta(days=39), "耶稣升天节"),
        "wm": (e + timedelta(days=50), "圣灵降临节星期一"), "cc": (e + timedelta(days=60), "基督圣体节"),
    }

    def fixed(month: int, day: int, name: str) -> tuple[date, str]:
        return date(year, month, day), name

    def pick(*keys: str) -> list[tuple[date, str]]:
        return [egg[key] for key in keys]

    labour = fixed(5, 1, "劳动节")
    assumption = fixed(8, 15, "圣母升天节")
    all_saints = fixed(11, 1, "诸圣节")
    epiphany = fixed(1, 6, "主显节")
    immaculate = fixed(12, 8, "圣母无原罪节")
    midsummer_eve = (next(date(year, 6, d) for d in range(19, 26) if date(year, 6, d).weekday() == FRI), "仲夏节前夜")
    rows: list[tuple[date, str]]
    if country == "DE":
        rows = pick("gf", "em", "asc", "wm") + [labour, fixed(10, 3, "德国统一日")]
    elif country == "AT":
        rows = pick("em", "asc", "wm", "cc") + [epiphany, labour, assumption, fixed(10, 26, "国庆日"), all_saints, immaculate]
    elif country == "CH":
        rows = pick("gf", "em", "asc", "wm") + [fixed(8, 1, "国庆日")]
    elif country == "NL":
        kings = date(year, 4, 27)
        rows = pick("gf", "em", "asc", "wm") + [(kings - timedelta(days=1) if kings.weekday() == SUN else kings, "国王节")]
    elif country == "BE":
        rows = pick("em", "asc", "wm") + [labour, fixed(7, 21, "国庆日"), assumption, all_saints, fixed(11, 11, "停战纪念日")]
    elif country == "LU":
        rows = pick("em", "asc", "wm") + [labour, fixed(5, 9, "欧洲日"), fixed(6, 23, "国庆日"), assumption, all_saints]
    elif country == "FR":
        rows = pick("em", "asc", "wm") + [labour, fixed(5, 8, "二战胜利日"), fixed(7, 14, "国庆日"), assumption, all_saints,
                                         fixed(11, 11, "停战纪念日")]
    elif country == "IT":
        rows = pick("em") + [epiphany, fixed(4, 25, "解放日"), labour, fixed(6, 2, "共和国日"), assumption, all_saints, immaculate]
    elif country == "ES":
        rows = pick("gf") + [epiphany, labour, assumption, fixed(10, 12, "国庆日"), all_saints, fixed(12, 6, "宪法日"), immaculate]
    elif country == "PT":
        rows = pick("gf", "cc") + [fixed(4, 25, "自由日"), labour, fixed(6, 10, "葡萄牙日"), assumption, fixed(10, 5, "共和国日"),
                                  all_saints, fixed(12, 1, "独立恢复日"), immaculate]
    elif country == "GB":
        rows = pick("gf", "em") + [(nth_weekday(year, 5, MON, 1), "五月银行假日"), (nth_weekday(year, 5, MON, -1), "春季银行假日"),
                                  (nth_weekday(year, 8, MON, -1), "夏季银行假日")]
    elif country == "IE":
        brigid = date(year, 2, 1) if date(year, 2, 1).weekday() == FRI else nth_weekday(year, 2, MON, 1)
        rows = pick("em") + [(brigid, "圣布里吉德节"), (_observed(date(year, 3, 17)), "圣帕特里克节"),
                             (nth_weekday(year, 5, MON, 1), "五月假日"), (nth_weekday(year, 6, MON, 1), "六月假日"),
                             (nth_weekday(year, 8, MON, 1), "八月假日"), (nth_weekday(year, 10, MON, -1), "十月假日")]
    elif country == "DK":
        rows = pick("maundy", "gf", "em", "asc", "wm") + [fixed(6, 5, "宪法日")]
    elif country == "SE":
        rows = pick("gf", "em", "asc") + [epiphany, labour, fixed(6, 6, "国庆日"), midsummer_eve]
    elif country == "NO":
        rows = pick("maundy", "gf", "em", "asc", "wm") + [labour, fixed(5, 17, "宪法日")]
    elif country == "FI":
        rows = pick("gf", "em", "asc") + [epiphany, labour, midsummer_eve, fixed(12, 6, "独立日")]
    elif country == "PL":
        rows = pick("em", "cc") + [epiphany, labour, fixed(5, 3, "宪法日"), assumption, all_saints, fixed(11, 11, "独立日")]
    elif country == "CZ":
        rows = pick("gf", "em") + [labour, fixed(5, 8, "解放日"), fixed(7, 5, "圣西里尔和美多德日"), fixed(7, 6, "胡斯纪念日"),
                                  fixed(9, 28, "国家日"), fixed(10, 28, "独立日"), fixed(11, 17, "自由民主日")]
    elif country == "US":
        thanksgiving = nth_weekday(year, 11, THU, 4)
        rows = [(nth_weekday(year, 1, MON, 3), "马丁·路德·金纪念日"), (nth_weekday(year, 2, MON, 3), "总统日"),
                (nth_weekday(year, 5, MON, -1), "阵亡将士纪念日"), (_observed(date(year, 6, 19), True), "六月节"),
                (_observed(date(year, 7, 4), True), "独立日"), (nth_weekday(year, 9, MON, 1), "劳动节"),
                (thanksgiving, "感恩节"), (thanksgiving + timedelta(days=1), "感恩节次日")]
    elif country == "CA":
        victoria = date(year, 5, 24) - timedelta(days=date(year, 5, 24).weekday())
        rows = pick("gf") + [(victoria, "维多利亚日"), (_observed(date(year, 7, 1)), "加拿大日"),
                             (nth_weekday(year, 9, MON, 1), "劳动节"), (nth_weekday(year, 10, MON, 2), "感恩节")]
    elif country == "MX":
        rows = pick("maundy", "gf") + [(nth_weekday(year, 2, MON, 1), "宪法日"), (nth_weekday(year, 3, MON, 3), "华雷斯诞辰"),
                                      labour, fixed(9, 16, "独立日"), (nth_weekday(year, 11, MON, 3), "革命纪念日")]
    elif country == "BR":
        rows = pick("gf", "cc") + [(e - timedelta(days=48), "狂欢节"), (e - timedelta(days=47), "狂欢节"), fixed(4, 21, "蒂拉登特斯日"),
                                  labour, fixed(9, 7, "独立日"), fixed(10, 12, "圣母显灵日"), fixed(11, 2, "亡灵节"),
                                  fixed(11, 15, "共和国日"), fixed(11, 20, "黑人意识日")]
    elif country == "AU":
        rows = pick("gf", "em") + [(_observed(date(year, 1, 26)), "澳大利亚日"), fixed(4, 25, "澳新军团日"),
                                  (nth_weekday(year, 6, MON, 2), "国王生日")]
    elif country == "NZ":
        rows = pick("gf", "em") + [(_observed(date(year, 2, 6)), "怀唐伊日"), (_observed(date(year, 4, 25)), "澳新军团日"),
                                  (nth_weekday(year, 6, MON, 1), "国王生日"), (nth_weekday(year, 10, MON, 4), "劳动节")]
    elif country == "JP":
        vernal = date(year, 3, 20 if year % 4 in (0, 1) else 21)
        autumn = date(year, 9, 22 if year % 4 == 0 else 23)
        rows = [(nth_weekday(year, 1, MON, 2), "成人节"), fixed(2, 11, "建国纪念日"), fixed(2, 23, "天皇诞辰"), (vernal, "春分"),
                fixed(4, 29, "昭和日"), fixed(5, 3, "宪法纪念日"), fixed(5, 4, "绿之日"), fixed(5, 5, "儿童节"),
                (nth_weekday(year, 7, MON, 3), "海之日"), fixed(8, 11, "山之日"), (nth_weekday(year, 9, MON, 3), "敬老日"),
                (autumn, "秋分"), (nth_weekday(year, 10, MON, 2), "体育日"), fixed(11, 3, "文化日"), fixed(11, 23, "勤劳感谢日")]
        rows += [(date(year, 12, d), "年末年始") for d in range(29, 32)] + [(date(year, 1, d), "年末年始") for d in range(1, 4)]
    elif country == "ZA":
        rows = pick("gf") + [(e + timedelta(days=1), "家庭日"), (_observed(date(year, 3, 21)), "人权日"),
                             (_observed(date(year, 4, 27)), "自由日"), (_observed(date(year, 5, 1)), "劳动节"),
                             (_observed(date(year, 6, 16)), "青年节"), (_observed(date(year, 8, 9)), "妇女节"),
                             (_observed(date(year, 9, 24)), "传统节"), (_observed(date(year, 12, 16)), "和解日")]
    else:
        rows = []
    if country in XMAS_BREAK:
        rows += [(date(year, 12, d), "圣诞新年假期") for d in range(24, 32)] + [(date(year, 1, 1), "圣诞新年假期")]
    return dict(rows)


@lru_cache(maxsize=256)
def holidays(country: str, year: int) -> dict[date, str]:
    return _rules((country or "").upper(), year)


def holiday_name(day: date, country: str) -> str:
    """对方国家这一天是公共假期则返回假期名，否则返回空字符串。"""
    return holidays((country or "").upper(), day.year).get(day, "")


def is_workday(day: date, country: str) -> bool:
    return day.weekday() < 5 and not holiday_name(day, country)
