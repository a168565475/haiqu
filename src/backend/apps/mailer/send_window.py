"""收件人工作时间：按国家找时区和公共假期，算出下一个可发送时间。"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .holidays import is_workday

# 主要目标市场的代表时区；多时区国家取商业中心所在时区。未列出的国家用发信设置里的默认时区。
COUNTRY_TIMEZONES = {
    "DE": "Europe/Berlin", "AT": "Europe/Vienna", "CH": "Europe/Zurich", "NL": "Europe/Amsterdam",
    "BE": "Europe/Brussels", "LU": "Europe/Luxembourg", "FR": "Europe/Paris", "IT": "Europe/Rome",
    "ES": "Europe/Madrid", "PT": "Europe/Lisbon", "GB": "Europe/London", "IE": "Europe/Dublin",
    "DK": "Europe/Copenhagen", "SE": "Europe/Stockholm", "NO": "Europe/Oslo", "FI": "Europe/Helsinki",
    "PL": "Europe/Warsaw", "CZ": "Europe/Prague", "SK": "Europe/Bratislava", "HU": "Europe/Budapest",
    "RO": "Europe/Bucharest", "BG": "Europe/Sofia", "GR": "Europe/Athens", "HR": "Europe/Zagreb",
    "SI": "Europe/Ljubljana", "EE": "Europe/Tallinn", "LV": "Europe/Riga", "LT": "Europe/Vilnius",
    "TR": "Europe/Istanbul", "IL": "Asia/Jerusalem", "AE": "Asia/Dubai", "SA": "Asia/Riyadh",
    "US": "America/New_York", "CA": "America/Toronto", "MX": "America/Mexico_City",
    "BR": "America/Sao_Paulo", "AR": "America/Argentina/Buenos_Aires", "CL": "America/Santiago",
    "AU": "Australia/Sydney", "NZ": "Pacific/Auckland", "JP": "Asia/Tokyo", "KR": "Asia/Seoul",
    "SG": "Asia/Singapore", "MY": "Asia/Kuala_Lumpur", "TH": "Asia/Bangkok", "VN": "Asia/Ho_Chi_Minh",
    "ID": "Asia/Jakarta", "PH": "Asia/Manila", "IN": "Asia/Kolkata", "ZA": "Africa/Johannesburg",
    "HK": "Asia/Hong_Kong", "TW": "Asia/Taipei", "CN": "Asia/Shanghai",
}


def recipient_timezone(country_code: str, fallback: str) -> ZoneInfo:
    name = COUNTRY_TIMEZONES.get((country_code or "").upper(), fallback)
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/Berlin")


def next_window_start(now: datetime, tz: ZoneInfo, start_hour: int, end_hour: int, country: str = "") -> datetime | None:
    """现在在收件人的工作日工作时间内则返回 None，否则返回下一个工作时间开始的时刻。

    工作日 = 周一到周五且不是对方国家的公共假期（见 holidays.py）。
    """
    local = now.astimezone(tz)
    day = local.date()
    if is_workday(day, country) and start_hour <= local.hour < end_hour:
        return None
    candidate = day if is_workday(day, country) and local.hour < start_hour else day + timedelta(days=1)
    for _ in range(60):
        if is_workday(candidate, country):
            break
        candidate += timedelta(days=1)
    return datetime(candidate.year, candidate.month, candidate.day, start_hour, tzinfo=tz)
