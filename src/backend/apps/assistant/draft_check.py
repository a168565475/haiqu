"""检查写给客户的草稿。只看字面，不分语言都能查的归程序；意思对不对由人看，草稿本来就不会自动发出去。

``must_fix`` 是不能出现的，退回去改；``look_at`` 是可以写但要人核对的，放在草稿卡上提醒。
"""
import re
from dataclasses import dataclass

from apps.outreach.research_card import INTERNAL_WORDS

from .leads import without_contacts
from .library_tools import without_prices

_LEFTOVER = re.compile(r"客户\s*#\s*\d+|\[[A-Za-zÀ-ÿ一-鿿][^\]\n]{0,40}\]|【(?:您的|对方|客户的?|贵)?(?:姓名|名字|称呼|客户名?称?|公司名?称?|日期|产品名?称?|请?填写?|待填写?)】|<资料>|</资料>|\{\{|\}\}|\bX{3,}\b", re.I)
_LINK = re.compile(r"https?://|\bwww\.", re.I)
_MODEL = re.compile(r"\b(?:XY|HT)-?\s?\d{2,}", re.I)
# 对方的经营情况：风险、股东、规模，哪种语言写出来都不行
_INTERNAL = re.compile(
    r"\b(?:insolven\w*|bankrupt\w*|liquidation|credit\s+(?:rating|score|check)|(?:payment|financial)\s+(?:difficult\w+|problems?|troubles?)|cash\s+flow|lawsuits?|litigation|sued"
    r"|your\s+(?:debts?|losses|shareholders?|parent\s+company)|insolvenz\w*|konkurs|zahlungsschwierigkeiten|verluste\w*|gesellschafter\w*|insolvencia|quiebra|deudas|accionistas?|faillite|dettes|actionnaires?|fallimento|debiti)\b"
    , re.I)
_SIZE = re.compile(r"\d[\d.,]*\s*(?:million|mio|mln|m|k|万|亿)?\s*(?:employees|staff|turnover|revenue|mitarbeiter\w*|umsatz|empleados|employés|dipendenti|名?员工)|(?:turnover|revenue|umsatz|营业额|员工)[^.。!?！？\n]{0,20}\d", re.I)
_ABOUT_THEM = re.compile(r"\b(?:your|you\s+have|you\s+are|with\s+only|(?-i:Ihre?[nmrs]?|Sie)|su|sus|usted(?:es)?|votre|vos|vous|voi|vostr[aeio])\b|贵司|贵公司|你们|您", re.I)
_ABOUT_US = re.compile(r"\b(?:we|our|us|wir|unser\w*|nous|notre|nos|nosotros|nuestr\w*)\b|我们|我司|我方|我厂|本厂|本公司", re.I)
_PROMISE = re.compile(r"\b(?:guarantee[sd]?|warrant(?:y|ies)|garantier\w*|garantie\w*|garantiz\w*|garanti(?:r|ssons|amo))\b|保证|包退|包换", re.I)
_TIME = re.compile(r"\d+\s?(?:-\s?\d+\s?)?(?:working\s+|business\s+)?(?:days?|weeks?|tagen?|werktagen?|wochen|d[ií]as?|semanas?|jours?|semaines?|giorni|settimane|dagen|weken|dni|tygodni\w*)\b|\d+\s?(?:个?工作日|天|周)", re.I)
_PERCENT = re.compile(r"\d+(?:[.,]\d+)?\s?[%％]")
_LESS = re.compile(r"\d+(?:[.,]\d+)?\s?(?:[%％]|percent|prozent|个点)|[一二两三四五六七八九十]+个点", re.I)
_DISCOUNT = re.compile(r"\b(?:discount\w*|rabatt\w*|nachlass|descuento\w*|remise\w*|sconto|sconti|korting|rabat)\b|折扣|优惠|让利|让价|降价|便宜|打折|让\s?[\d一二两三四五六七八九十]+\s?个点|[%％]\s?off\b", re.I)
# 缩写按大小写认：“reach me” 不是 REACH
_CERTIFIED = re.compile(r"\b(?:ISO\s?\d{3,5}|BSCI|FSC|SGS|REACH|RoHS|ROHS|EN\s?\d{3,5}|GS[- ]?[Mm]ark|(?i:certifi\w+|zertifi\w+|certificad\w+))\b|认证")
_ANY_NUMBER = re.compile(r"(?<![\w.,×*-])\d[\d,]*(?:\.\d+)?(?![\w×*]|[.,]\d)")
_COUNTED = re.compile(r"\s?(?:[%％]|[-–~至到]\s?\d|[/x×*]\s?\d|件|把|套|张|箱|柜|支|个|只|款|种|米|人|天|周|年|月|日|号|点|小时|pcs|pieces|sets?|units?|chairs?|tables?|beds?|stools?|benches|cartons?|containers?|pallets?"
                      r"|(?:working\s+|business\s+)?(?:days?|weeks?|months?|years?|hours?)|models?|colou?rs?|styles?|mm|cm|kg|g|lbs?|inch(?:es)?|ft|tagen?|wochen|stück|d[ií]as?|jours?|january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)(?![a-z])", re.I)


# “500 grey folding chairs”：中间隔着一两个形容词也算有单位；“68 for the chairs”隔的是介词，不算
_COUNTED_LATER = re.compile(r"(?:\s+(?!(?:for|per|on|each|is|are|and|or|but|with|if|to|in|at|as|of|from|the|we|you)\b)[a-z]+){1,3}\s+(?:chairs?|tables?|beds?|stools?|benches|pcs|pieces|sets?|units?|cartons?|containers?|samples?|stores?|colou?rs?|models?)\b", re.I)


def _bare_numbers(text: str) -> list[str]:
    """不带单位的数字。草稿里数字本来就少，说不清是什么的都请他看一眼，很可能是价格。"""
    text = re.sub(r"(?m)^[ \t]*\d{1,2}[.)、][ \t]+", "", text)  # 列表的序号
    found = [match[0] for match in _ANY_NUMBER.finditer(text) if not re.fullmatch(r"20\d\d", match[0]) and not _COUNTED.match(text, match.end()) and not _COUNTED_LATER.match(text, match.end())]
    return list(dict.fromkeys(found))[:5]


def _sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?。！？])\s+|(?<=[。！？])|\n", text)


def _gives_discount(text: str) -> bool:
    """百分比和“折扣”在同一句里。30% 定金这种不算；off 只认紧跟在百分比后面的。"""
    return any(_LESS.search(sentence) and _DISCOUNT.search(sentence) for sentence in _sentences(text))


def _their_size(text: str) -> bool:
    """说的是对方的人数、营业额：前面 40 个字里有“贵司、your”，中间没有再说到自己。介绍自己、后面才提到对方的可以。"""
    for sentence in _sentences(text):
        for size in _SIZE.finditer(sentence):
            before = sentence[max(0, size.start() - 40):size.start()]
            them = list(_ABOUT_THEM.finditer(before))
            if them and not _ABOUT_US.search(before, them[-1].end()):
                return True
    return False


@dataclass(frozen=True)
class Checked:
    must_fix: tuple[str, ...] = ()
    look_at: tuple[str, ...] = ()


def check(text: str) -> Checked:
    must, look = [], []
    for wrong, why in (
        (without_prices(text) != text, "写了具体金额。价格由他自己填，改成不带数字的说法"),
        (without_contacts(text) != text or bool(_LINK.search(text)), "写了邮箱、电话、链接或社交账号，去掉"),
        (_gives_discount(text), "给了折扣。让不让价由他自己定，去掉"),
        (bool(_LEFTOVER.search(text)), "留着代号或占位符，换成真的内容，或者整句去掉"),
        (bool(_INTERNAL.search(text) or INTERNAL_WORDS.search(text)) or _their_size(text), "带出了对方的经营风险、债务、股东或规模。这些只供自己分析，去掉，也不要暗示"),
        (bool(_PROMISE.search(text)), "做了保证，改成会跟他确认的说法"),
    ):
        if wrong:
            must.append(why)
    for there, why in ((_TIME, "写了天数或周数，核对做不做得到"), (_PERCENT, "写了百分比，核对付款比例或折扣"), (_CERTIFIED, "提到了认证，核对有没有、过没过期"), (_MODEL, "写了我们的型号，对方多半看不懂"),
                       (_SIZE, "写了人数或营业额：说我们自己可以，说对方的去掉")):
        if there.search(text):
            look.append(why)
    if bare := _bare_numbers(without_prices(text)):
        look.append(f"写了没有单位的数字（{'、'.join(bare)}），核对是不是价格")
    return Checked(tuple(must), tuple(look))
