"""回答说已经带他到某一页了，其实没有调用 open_page，什么都没打开：退回去重来一次，让它真的打开。

做法和 ``card_claims`` 一样。只认“我已经打开、我带你到”加上真有的页面名字；问要不要打开、以后再打开、说前一问开过的，都不算。
"""
import re
from collections.abc import Iterable
from typing import NamedTuple

from .menu_pages import LIST_PAGES
from .page_guides import GUIDES

_GAP = r"[^，。；！？\n]"
_SAYS = re.compile("|".join((rf"已(?:经|把|将|用|通过|为|替|给|帮|直接|打开|带){_GAP}{{0,20}}?(?:打开|带[你您](?:到|去|过去))", r"已(?:打开|带[你您](?:到|去))", rf"我(?:直接|先|就|这就|现在就)?(?:给|替|帮|为)[你您]{_GAP}{{0,16}}打开",
                             r"(?:下面|这里|现在|^)(?:就|先)?(?:给|替|帮|为)[你您]打开", rf"(?:把|将){_GAP}{{0,24}}页面?(?:给[你您])?(?:带给[你您]|打开了|开好了)",
                             r"(?:我(?:直接|先|这就|现在就)?|(?:^|(?<=[。；！？\n，]))(?:这就|现在就|直接|先)?)带[你您](?:到|去)",
                             rf"(?:给|替|帮|为)[你您]调出(?:来)?了{_GAP}{{0,24}}页", r"(?:入口|按钮)已经?(?:替[你您]|给[你您])?(?:备好|放好|准备好|放在(?:回答|下面|下方|这里))", rf"我(?:用|从|在){_GAP}{{1,20}}(?:给|替|帮|为)[你您]打开")), re.M)
_THIS_PAGE = re.compile("(?:这|那|该)(?:一|个)?页面?|打开了页面")  # 只说“已打开该页面、带你到那一页”的，页面名字在前面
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


# ── 说采购单、领料单已经替他备好了 ──

_FORM = "(?:采购单|领料单|买料单)(?!号)"
_READY = "(?:备好|准备好|填好|开好|打开|弄好|建好|备上|填上)"
_FORM_SAYS = re.compile("|".join((rf"{_FORM}{_GAP}{{0,12}}已经?{_GAP}{{0,8}}{_READY}", rf"已经?{_GAP}{{0,16}}{_READY}{_GAP}{{0,8}}{_FORM}", rf"(?:替|帮|给|为)[你您]{_GAP}{{0,12}}{_FORM}{_GAP}{{0,4}}{_READY}了",
                                  rf"{_FORM}{_GAP}{{0,4}}(?:替|帮|给|为)[你您]{_GAP}{{0,6}}{_READY}了")))
_BY_ME = re.compile("(?:替|帮|给|为)[你您]|我")  # “采购单已经开好了”可能说的是查到的事；“我替你备好了”才是说自己办的
FORM_AGAIN = "\n\n（程序核对：你刚才说表已经备好了，可是这一问没有调用 prepare_form，什么都没打开、什么都没填。他要开采购单、领料单，就现在调用；填不了的直说没有备，不要说备好了。）"
FORM_NOTE = "（程序核对：表没有打开，也没有填。要开的话再跟我说一次是哪张单、什么料。）"


def claimed_form(text: str) -> bool:
    """说采购单、领料单已经替他备好了。"""
    for found in _FORM_SAYS.finditer(text):
        start = max((mark.end() for mark in _SENTENCE.finditer(text, 0, found.start())), default=0)
        end = next((mark.start() for mark in _SENTENCE.finditer(text, found.end())), len(text))
        part = next((part for part in re.split("[，,]", text[start:end]) if _FORM_SAYS.search(part)), text[start:end])
        if _BY_ME.search(part) and "试" not in part and not _NOT_THIS.search(part) and text[end:end + 1] != "？":
            return True
    return False


def no_form(steps: Iterable, earlier: Iterable[str]) -> bool:
    """这一问没有填过表，也没有放过选项（选完接着填的）；前面几问也没填过。"""
    return "prepare_form" not in set(earlier) and not any("error" not in step.result and (step.tool in OPENS or (step.action or {}).get("path") or isinstance(
        step.result.get("data"), dict) and "pick" in step.result["data"]) for step in steps)


# ── 说下面有按钮、说已经放到后台了 ──

_BUTTON = re.compile(rf"点(?:一下|击)?(?:回答)?下[面方]的?{_GAP}{{0,6}}按钮|下[面方]就?(?:是|有|放了?)(?:它的|这个|这一页的)?(?:打开)?入口|入口就?(?:在|放在)(?:回答)?下[面方]")
_BEHIND = re.compile(rf"(?:已经?|都|正){_GAP}{{0,12}}(?:安排|转|放|交|挪)(?:到|给|在|进)了?后台|后台(?:已经|正)在?(?:执行|查|跑|做)")
BEHIND = "start_task"
BEHIND_AGAIN = "\n\n（程序核对：你刚才说已经放到后台了，可是这一问没有调用 start_task，后台什么都没在跑。他要放后台的就现在调用，不放的就不要这么说。）"
BEHIND_NOTE = "（程序核对：没有放到后台，现在什么都没在跑。要放的话再跟我说一声。）"


def _button_page(text: str) -> str:
    """让他点下面的按钮：说的是前面最近的那一页。"""
    found = _BUTTON.search(text)
    names = list(_NAMES.finditer(text, 0, found.end())) if found else []
    return names[-1][0] if names and names[-1][0] in LIST_PAGES else ""


class Claim(NamedTuple):
    key: str
    again: str  # 退回去重来时说的
    note: str  # 再这么说，由程序补的一句


def unfounded(text: str, steps: list, earlier: list[str], tools) -> Claim | None:
    """说了没做的：页面打开了、表备好了、放到后台了。``earlier`` 是历史里调用过的工具，``tools`` 是这一问能用的。"""
    if "open_page" in tools and nothing_opened(steps, earlier):
        # 什么都没调用过，下面就不会有按钮；调用过别的，可能是那个工具放的
        if page := claimed_page(text) or ("" if steps or earlier else _button_page(text)):
            return Claim("page", ASK_AGAIN, NOTE.format(page))
    if "prepare_form" in tools and claimed_form(text) and no_form(steps, earlier):
        return Claim("form", FORM_AGAIN, FORM_NOTE)
    if BEHIND in tools and BEHIND not in earlier and _BEHIND.search(text) and not any(step.tool == BEHIND and "error" not in step.result for step in steps):
        return Claim("behind", BEHIND_AGAIN, BEHIND_NOTE)
    return None
