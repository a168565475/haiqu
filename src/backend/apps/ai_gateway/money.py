"""花费给人看一律用人民币；DeepSeek 现在是高峰价还是半价。

库里统一记美元，因为 OpenAI 按美元收。DeepSeek 按人民币收：先照它的人民币价算，除以下面这个汇率记账，看的时候再乘回来，
得到的就是它实际收的数。
"""
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import timezone

# 2026-12-23 中间价 6.7081。只影响 OpenAI 换算得准不准；改了以后，DeepSeek 以前的花费也会跟着变，要改得先换算旧数据。
CNY_PER_USD = Decimal("6.71")
CENT = Decimal("0.000001")
CHINA = ZoneInfo("Asia/Shanghai")
# 法定节假日里落在周一到周五的（国办发明电〔2026〕10 号）。每年 11 月公布下一年的，要补上；没补的按平常工作日算，会估多。
HOLIDAYS = {date(2027, month, day) for month, days in {1: (1,), 2: (5, 8, 9, 10, 11, 12), 4: (5,), 5: (3, 4, 5), 6: (9,), 9: (15,), 10: (1, 4, 5, 6, 7)}.items()
            for day in days}


def yuan(dollars) -> Decimal | None:
    return None if dollars is None else Decimal(str(dollars)) * CNY_PER_USD


def dollars(yuan) -> Decimal:
    return (Decimal(str(yuan)) / CNY_PER_USD).quantize(CENT)


def deepseek_is_peak(now: datetime | None = None) -> bool:
    """官方：北京时间周一到周五（法定节假日除外）9 到 12 点、14 到 18 点是高峰，其他时候半价。"""
    local = (now or timezone.now()).astimezone(CHINA)
    return local.weekday() < 5 and local.date() not in HOLIDAYS and (9 <= local.hour < 12 or 14 <= local.hour < 18)
