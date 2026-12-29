"""回答说确认卡已经备好了，这一问其实什么都没有放：退回去重答一次；再这么说，由程序补一句。

只认“已经备好、就在下面”。说没生成的、说以后再备的、说前一问那张的，都不算（量法见 docs/superpowers/plans/2026-12-27-erp-assistant-details.md）。
"""
import json
import re
from collections.abc import Iterable

# 流转卡、工艺卡、考勤卡、物料卡是厂里的卡，不是这里说的：单说“卡、卡片”的，前面不能紧挨着别的字，“这张卡、退回的卡片”可以
_ALONE = r"(?:(?<=[的张这那])|(?<![\u4e00-\u9fffA-Za-z]))"
_CARD = (rf"(?:确认卡片?|选项卡|(?:暂停|恢复|退回|审核|审批|验收|派工|催办|排产|外发|改期)卡片?|{_ALONE}卡片|{_ALONE}卡(?!在|住|点|了|壳|扣|关|位|车|片|机))")
_DONE = "(?:备好|准备好|备妥|放好|放到|放在|生成|建好|做好|出好|拟好|弄好|开好|准备了|备了)"
_GAP = r"[^，。；！？\n]"
_SAYS = re.compile("|".join((
    rf"(?:已经?|都|刚){_GAP}{{0,14}}{_DONE}{_GAP}{{0,24}}{_CARD}", rf"{_CARD}{_GAP}{{0,10}}(?:已经?|都){_GAP}{{0,6}}{_DONE}", rf"{_CARD}{_GAP}{{0,4}}(?:放|就)?在{_GAP}{{0,6}}(?:下面|下方)",
    rf"(?:下面|下方)(?:这张|那张|就?是|的|有一?张?){_GAP}{{0,4}}{_CARD}", rf"(?:出|备|放|建|做)了{_GAP}{{0,6}}{_CARD}", rf"{_CARD}{_GAP}{{0,6}}(?:出来|放好|备好|准备好|生成|建好|做好)了")))
_NOT_THIS = re.compile("没|未|无法|不能|不会|不了|别|如果|要是|的话|说一声|告诉我|之后|以后|等你|再(?:给|帮|替|把|备|出|放|生成)|才(?:会|能)|就(?:能|会|可以)"
                       "|(?:可以|能|会|来|先)(?:再|先|给|帮|替|把|为|直接)*(?:你|您|他)?[^，。；]{0,6}(?:备|准备|生成|放|出)|上一|前一|刚才|之前|那张|原来|旧的|只是")
_SENTENCE = re.compile(r"[。；！？\n]")
PLACES = frozenset({"prepare_form", "open_page", "watch", "schedule", "export_excel", "start_task", "show_draft", "use_skill"})  # 不出卡，也会在回答下面放东西
ASK_AGAIN = "\n\n（程序核对：你刚才想说确认卡已经备好了，可是这一问没有出过卡，下面什么都没有。他要办的就调用工具，办不了的直说没有办，不要说备好了。）"
NOTE = "（程序核对：这一问没有出确认卡，还没有办。）"


def says_ready(text: str) -> bool:
    for found in _SAYS.finditer(text):
        start = max((mark.end() for mark in _SENTENCE.finditer(text, 0, found.start())), default=0)
        end = next((mark.start() for mark in _SENTENCE.finditer(text, found.end())), len(text))
        part = max((part for part in re.split("[，,]", text[start:end]) if re.search(_CARD, part)), key=len, default=text[start:end])
        if not _NOT_THIS.search(part) and text[end:end + 1] != "？":
            return True
    return False


def _data(result) -> dict:
    data = result.get("data") if isinstance(result, dict) else None
    return data if isinstance(data, dict) else {}


def _carded(result) -> bool:
    return bool({"card", "pick"} & _data(result).keys())


def nothing_placed(steps: Iterable, earlier: Iterable[str]) -> bool:
    """这一问什么都没有放，前面几问也没有出过卡（出过的，说的可能是那一张）。``earlier`` 是历史里的工具结果。"""
    for step in steps:
        if "error" not in step.result and (step.action or step.tool in PLACES or _carded(step.result)):
            return False
    for output in earlier:
        try:
            if _carded(json.loads(output)):
                return False
        except ValueError:
            continue
    return True
