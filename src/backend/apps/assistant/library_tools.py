"""查公司资料库：只读非机密页（读取程序本来就跳过机密页和过期页），给最对题的几页和出处。

客户名、邮箱、电话由 ``Redactor`` 在发出去之前统一换掉；这里另外把具体金额换掉，价格不给模型。
"""
import logging
import re

from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.ai_gateway.kb.base import KBItem, KnowledgeBaseError
from apps.ai_gateway.kb.matching import rank, terms
from apps.ai_gateway.registry import get_kb_client

from .prompts import as_material
from .tool_queries import Found

logger = logging.getLogger(__name__)

PERMISSION = "knowledge_base.view_knowledge"
MOST_PAGES = 5
EXCERPT = 600
WHOLE = 6000
MOST_SOURCES = 5
NO_PRICE = "[价格]"
# 数字整段吃掉不回头：不然“30 天”会退成“3”，后面那道“不是天数”的检查就没有用了
# 千位分隔各国写法不一样：3,416、1.234,50、1 234,50、1'234.50
_ONE_NUMBER = r"(?:\d{1,3}(?:[ .,'’\u00a0\u202f]\d{3})+(?!\d)|\d[\d,]*)(?:[.,]\d+)?"
_NUMBER = rf"(?>{_ONE_NUMBER}(?:(?:\s*[-–~至到]\s*|\s+(?:to|and|or|bis)\s+){_ONE_NUMBER})?)"
_START = r"(?<![A-Za-z0-9.,])"  # 前面是汉字也算开头：“每把68美元”
_TIMES = r"(?:\s?(?:百万|千万|十万|[万千亿]|(?:million|billion|thousand|mio|mln|mrd|bn)(?![a-z])\.?)|[km](?![a-z]))"  # 69.8 万、3.4m
_CODES = "USD|EUR|GBP|HKD|JPY|RMB|CNY|AUD|CAD|SEK|NOK|DKK|CHF|PLN"
_CURRENCY = rf"美元|美金|美分|欧元|欧(?=\s*(?:[/一每，。,.;；、！!？?）)]|$))|英镑|日元|港币|港元|澳元|加元|人民币|元(?![件素旦宵])|块钱|dollars?|cents?|euros?|pounds?|kronor|zł|US\$|[$€£¥￥]|{_CODES}"
_NOT_MONEY = (r"(?!\s?(?:[%％]|[-/年月日天周时点折]|个月|个点|个工作日|小时|分钟|件|把|套|张|箱|柜|支|米|款|种|层|级|人|倍|次|家|单|毫米|厘米|公斤|days?|weeks?|months?|years?|pcs|pieces|sets?|units?"
              r"|models?|colou?rs?|styles?|kinds?|times?|people|employees|containers?|mm|cm|kg|m\b)|[-/]\d)")
_ONE = r"(?:per\s+(?:piece|pc|pcs|unit|chair)|apiece|一[把件套个张只])"
_DECIMAL = r"\d+[.,]\d{1,2}(?!\d)"
# 数字后面就是句末标点，或“一把、每把”：说到价钱的多半是这样；后面跟着“尺柜、个颜色”的是数量，换掉了模型就不知道客户要多少
_ENDS = r"(?=\s*(?:[，。,.;；!！?？](?!\d)|一[把件套个张只]|per\s+(?:piece|pc|unit|chair)\b))"
_PRICE = re.compile("|".join((
    rf"(?:(?:US|HK|AU|CA|CAD|AUD)\$|[$€£¥￥]|(?<![a-z])(?:{_CODES})\s?)\s?{_NUMBER}{_TIMES}?(?:\s*(?:{_CURRENCY})(?![a-z]))?",  # $12.50、USD 9.9、€3.4m
    rf"{_START}{_NUMBER}{_TIMES}?\s?(?:{_CURRENCY})(?![a-z])",  # 12 美元、0.35 cents、69.8 万欧元
    rf"{_START}{_NUMBER}\s?[块刀](?=\s|[，。,.;；、！!？?）)]|每|一|的|$)",  # 每把 35 块；“5 块面料”不算
    rf"[一二两三四五六七八九十百千万亿零〇点半]+\s?(?:美元|美金|美分|欧元|英镑|日元|港币|港元|澳元|加元|人民币|元(?![件素旦宵])|块钱)",  # 五十元
    rf"{_START}{_NUMBER}\s?/\s?(?:件|把|套|个|张|支|只|pcs?|pieces?|units?|sets?)(?![a-z])",  # 12.5/pc
    rf"{_START}{_NUMBER}\s?{_ONE}",  # 11.80 per piece、68 一把
    rf"{_START}{_DECIMAL}\s?(?:(?:each|per\s+set)\b|每[把件套个张只])",  # 11.80 each、9.5 每把；“200 each for red”“2 每个颜色”是数量，不算
)), re.I)
# 价格两个字后面跟的数：单价：12.5、FOB Ningbo 12.5、price is 12.50、到手价一百二
_AFTER_WORD = re.compile(
    rf"((?:单价|报价|价格|售价|底价|成本|出厂价|到岸价|离岸价|到手价|(?<![a-z])(?:unit\s+)?(?:prices?|costs?|quotes?|quotation|target|preise?|precios?|prix|prezz[oi]|prijs|preços?|cena)|(?<![a-z])(?:FOB|CIF|CFR|CNF|EXW|DDP)(?:\s+[a-z一-鿿]{{2,12}})?)"
    rf"\s*(?:[:：=]|是|为|约|大概|在|at|is|of|about|around|ist|es|est|è)?\s*(?:约|about)?\s*)(?:{_NUMBER}|[一二两三四五六七八九十百千万]{{2,}}){_NOT_MONEY}", re.I)
# 英文里“能做 11.80、能不能跟 9.5”：只认带小数的，不然“offer 5 models”也会换掉
_AFTER_VERB = re.compile(r"((?<![a-z])(?:can\s+do|could\s+do|match|quoted?|offer(?:ed)?|accept)\s+(?:you\s+)?(?:at\s+|about\s+)?)\d+[.,]\d{1,2}(?!\d)" + _NOT_MONEY, re.I)
# 这几个词后面更多是数量，所以要带小数，或数字后面就断句了才认；“最低、做到”后面常是起订量，只认带小数的
_AFTER_LOOSE = re.compile(rf"((?:给到|一[把件套个张只])\s*)(?:{_DECIMAL}|{_NUMBER}{_ENDS}){_NOT_MONEY}|((?:做到|最低)\s*){_DECIMAL}{_NOT_MONEY}")


def without_prices(text: str) -> str:
    """具体金额换掉，别的数字（起订量、天数、尺寸、百分比）照留。来往邮件也用它。

    只能尽量换：来信里不带货币、也不带价格词的光数字认不出来，会原样到模型。
    """
    text = _PRICE.sub(NO_PRICE, text)
    for rule in (_AFTER_WORD, _AFTER_VERB, _AFTER_LOOSE):
        text = rule.sub(lambda match: next(filter(None, match.groups())) + NO_PRICE, text)
    return text


def _pages() -> list[KBItem]:
    try:
        items = get_kb_client().list_items([])
    except (KnowledgeBaseError, OSError, ImproperlyConfigured) as exc:
        logger.warning("资料库读不了 error=%s", type(exc).__name__)
        raise ValidationError("资料库现在读不了，请他告诉管理员。不能说成资料里没有。") from None
    if not items:
        raise ValidationError("资料库还没有接上，一页都读不到，请他告诉管理员。不能说成资料里没有。")
    return items


def _excerpt(content: str, words: list[str]) -> str:
    """先挑和关键词最对得上的几段，字数还够就带上它后面的几段：标题对上了，内容在下一段。按原来的先后排。"""
    blocks = [block.strip() for block in re.split(r"\n(?=#|\n)", content) if block.strip()]
    wanted, lowered = set().union(*(terms(word) for word in words)), [word.casefold() for word in words]
    points = [5 * sum(word in block.casefold() for word in lowered) + len(wanted & terms(block)) for block in blocks]
    best = [index for index in sorted(range(len(blocks)), key=lambda index: (-points[index], index)) if points[index]]
    after = [index + step for index in best for step in (1, 2, 3) if index + step < len(blocks)]
    chosen, used = [], 0
    for index in dict.fromkeys([*best, *after, *range(len(blocks))]):
        if chosen and used + len(blocks[index]) > EXCERPT:
            continue
        chosen.append(index)
        used += len(blocks[index])
    chosen.sort()
    return "\n".join(("" if not place or chosen[place - 1] == index - 1 else "…\n") + blocks[index][:EXCERPT] for place, index in enumerate(chosen))


def _row(item: KBItem, text: str) -> dict:
    return {"page": item.title, "category": item.category, "updated": timezone.localdate(item.updated_at),
            **({} if item.confidence == "high" else {"status": "草稿，没有审核"}), "text": as_material(without_prices(text))}


def _page_name(name: str) -> str:
    """模型常带上书名号、多打空格。"""
    return " ".join(name.strip(" 　《》“”\"").split())


def search_library(actor, args) -> Found:
    items, title = _pages(), _page_name(args.get("page", ""))
    if title:
        item = next((item for item in items if _page_name(item.title) == title), None)
        if item is None:
            raise ValidationError(f"没有叫“{title}”的页，先用 words 找。")
        cut = (f"“{title}”太长，只给了前 {WHOLE} 字。",) if len(item.content) > WHOLE else ()
        return Found([_row(item, item.content[:WHOLE])], total=1, warnings=cut)
    words = [word for word in (" ".join(word.split()) for word in args.get("words") or []) if word]
    if not words:
        raise ValidationError("要给关键词（words），或给页名（page）。")
    found = rank(words, items, MOST_PAGES)
    if not found:
        return Found([], total=0, warnings=("资料库里没有搜到。换几个说法再搜一次；还是没有，就说资料里没有写，不要自己编。",))
    return Found([_row(item, _excerpt(item.content, words)) for item in found], total=len(found))


def sources(text: str, steps) -> tuple[str, list[str]]:
    """（怎么说，哪几页）。回答里写了页名的是资料来源；一个都没写，只能说查过哪几页，不能当成出处。"""
    given = list(dict.fromkeys(row["page"] for step in steps if step.tool == "search_library" and "error" not in step.result for row in step.result.get("data") or []))
    used = [page for page in given if page in text][:MOST_SOURCES]
    return ("资料来源", used) if used else ("查过的资料", given[:3])
