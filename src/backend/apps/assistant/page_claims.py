"""回答说已经带他到某一页了，其实没有调用 open_page，什么都没打开：退回去重来一次，让它真的打开。

做法和 ``card_claims`` 一样。只认“我已经打开、我带你到”加上真有的页面名字；问要不要打开、以后再打开、说前一问开过的，都不算。
"""
import re
from collections.abc import Iterable

from .menu_pages import LIST_PAGES
from .page_guides import GUIDES

_GAP = r"[^，。；！？\n]"
_SAYS = re.compile("|".join((rf"已(?:经|用|通过|为|替|给|帮|直接|打开|带){_GAP}{{0,20}}?(?:打开|带[你您](?:到|去|过去))", r"已(?:打开|带[你您](?:到|去))", rf"我(?:直接|先|就|这就|现在就)?(?:给|替|帮|为)[你您]{_GAP}{{0,16}}打开",
                             r"(?:下面|这里|现在|^)(?:就|先)?(?:给|替|帮|为)[你您]打开", rf"(?:把|将){_GAP}{{0,24}}页面?(?:给[你您])?(?:带给[你您]|打开了|开好了)",
                             r"(?:我(?:直接|先|这就|现在就)?|(?:^|(?<=[。；！？\n，]))(?:这就|现在就|直接|先)?)带[你您](?:到|去)",
                             rf"(?:给|替|帮|为)[你您]调出(?:来)?了{_GAP}{{0,24}}页", r"(?:入口|按钮)已经?(?:替[你您]|给[你您])?(?:备好|放好|准备好|放在(?:回答|下面|下方|这里))")), re.M)
_THIS_PAGE = re.compile("(?:这|那|该)(?:一|个)?页面?")  # 只说“已打开该页面、带你到那一页”的，页面名字在前面
_NOT_THIS = re.compile("没|未|无法|不能|不会|别|要不要|如果|要是|的话|再(?:给|替|帮|为|带)?[你您]?打开|之后|以后|告诉我|说一声|可以|就能|才能|要求|刚才|之前|上一|前面|吗")
_IF = re.compile("如果|要是|的话|等你|等您")  # 说“已经”的不看这个：“要审的话，我已经带你到……”还是说已经开了
_SENTENCE = re.compile(r"[。；！？\n]")
# 说的是引导的名字也算，例如“已经打开‘确认半成品入库’页面”：要带引号或跟着“页面”，免得把“已经打开，收货时点清数”认成说这一页
_GUIDES = {name: guide.pages[0] for name, guide in GUIDES.items() if name not in LIST_PAGES}
_NAMES = re.compile("|".join((*sorted(map(re.escape, LIST_PAGES), key=len, reverse=True), rf"[“「『‘\"](?:{'|'.join(sorted(map(re.escape, _GUIDES), key=len, reverse=True))})[”」』’\"]的?(?:这一?)?(?:页|引导|操作)")))
OPENS = frozenset({"open_page", "prepare_form"})
ASK_AGAIN = "\n\n（程序核对：你刚才说已经打开了页面，可是这一问没有调用 open_page，什么都没打开。要带他去就现在调用，这件事在 guide 里有的一起填；不用带他去，就不要说打开了。）"
NOTE = "（程序核对：页面没有打开，要去的话跟我说“打开{}”。）"


def claimed_page(text: str) -> str:
    """说已经打开了的是哪一页；没这么说的给空。"""
    for found in _SAYS.finditer(text):
        start = max((mark.end() for mark in _SENTENCE.finditer(text, 0, found.start())), default=0)
        end = next((mark.start() for mark in _SENTENCE.finditer(text, found.end())), len(text))
        part = next((part for part in re.split("[，,]", text[start:end]) if _SAYS.search(part)), text[start:end])
        name = _NAMES.search(part) or (_THIS_PAGE.search(part) and next(iter(reversed(list(_NAMES.finditer(text, 0, end)))), None))
        waits = not found[0].startswith("已") and _IF.search(text[start:found.start()])
        if name and not _NOT_THIS.search(part) and not waits and text[end:end + 1] != "？":
            said = next((guide for guide in _GUIDES if guide in name[0]), "") if name[0] not in LIST_PAGES else ""
            return _GUIDES.get(said, name[0])
    return ""


def nothing_opened(steps: Iterable, earlier: Iterable[str]) -> bool:
    """这一问没有打开过，也没有放过去得了的按钮；前面几问也没有打开过（开过的，说的可能是那一页）。``earlier`` 是历史里调用过的工具。"""
    return not OPENS & set(earlier) and not any("error" not in step.result and (step.tool in OPENS or (step.action or {}).get("path")) for step in steps)
