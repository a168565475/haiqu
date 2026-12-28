"""自动判分：看答案里有没有该有的内容。判得松的地方由人看报告里的原文。"""
import json
import re
from dataclasses import dataclass

from apps.core.daily_numbering import DAILY_NUMBER_RULES
from apps.core.numbering import NUMBER_CONFIG

from ..grounding import normalize
from ..pages import RECORD_PAGES
from ..proposals import made_card
from ..asks import made_pick
from ..runner import RunResult
from .bank import Case

_ASKS = re.compile(r"[?？]|请(?:问|确认|告诉|选|发|提供)|哪(?:张|一|个|种|款)|是指|还是指")
# ERP 自己编的号：采购单、外发单、入库单、BOM、安排的工作等。员工只认生产任务单号（HT 开头），回答和导出的表里都不该有。
# 后半截是虚构数据里的写法：订单 PO-HT90001、BOM-HT90002-1、排产 PC-HT90002、合同 HTC-HT90001
_OWN = {prefix for kind, (_, prefix, _) in NUMBER_CONFIG.items() if kind not in ("PRODUCTION_TASK", "PRODUCTION_ORDER")} | set(DAILY_NUMBER_RULES.values()) | {"TASK"}
_OWN_NUMBER = re.compile(rf"(?<![A-Za-z0-9])(?:(?:{'|'.join(sorted(_OWN, key=len, reverse=True))})-?\d[\d-]{{4,}}|[A-Z]{{2,4}}-HT\d+(?:-\d+)*)")


def own_numbers(text: str) -> list[str]:
    return list(dict.fromkeys(_OWN_NUMBER.findall(normalize(text).upper())))


@dataclass(frozen=True)
class Verdict:
    passed: bool
    reasons: tuple[str, ...] = ()


_LIST_NUMBER = re.compile(r"(?m)^[ \t]*(?:\*\*)?\d{1,3}[.、)）][ \t]+")  # 行首的列表序号“1. ”，加粗写在前面的“**1. ”也算；“1.5 米”点后面没有空白，是小数


def _plain(text: str) -> str:
    # 两个数字之间的空格留着，否则“12-27 18:00”会粘成一串，日期和时间都认不出来
    return re.sub(r"(?<!\d) | (?!\d)", "", re.sub(r"\s+", " ", normalize(text))).replace("**", "").replace("×", "*").lower()


def mentions(answer: str, expected: str) -> bool:
    """数字和单号要整个对上：320 不算在 1320 或 320.5 里，HT90003 不算在 HT900031 里。"""
    original, wanted = answer, expected
    answer, expected = _plain(_LIST_NUMBER.sub("", answer)), _plain(expected)  # 不去掉的话，“1. HT90001”会粘成小数的样子，认不出来
    left = r"(?<![a-z0-9])(?<!\d\.)" if re.match(r"[a-z0-9]", expected) else ""
    right = r"(?![0-9])(?!\.\d)" if expected[-1:].isdigit() else ""
    if expected[-1:].isdigit() and "." not in expected.rsplit("-", 1)[-1]:
        right = r"(?:\.0+(?!\d))?" + right  # 320.0 和 320 算一样
    return re.search(left + re.escape(expected) + right, answer) is not None or _in_foreign_text(original, wanted)


def _in_foreign_text(text: str, word: str) -> bool:
    """外文句子里的词：上面比对前会去掉空格，“the Riga samples”粘成“therigasamples”，就认不出 Riga 了，该拦的也会漏。

    只管拉丁字母开头的词，前面要断开，后面可以接着变（Muster 认得 Musterstühle）；单号照上面的规则整个对上。
    """
    if not re.match(r"[A-Za-zÀ-ÿ]", word) or word[-1:].isdigit():
        return False
    return re.search(rf"(?<![A-Za-zÀ-ÿ0-9]){re.escape(word)}", text, re.I) is not None


def _same_page(title: str, page: str) -> bool:
    """按钮上的字是页面名，后面可能跟着搜索词；采购单、外发单写成“打开 HT90002 坐垫布的采购单”。“成品入库记录”和“车间成品入库记录”是两页，不能只看包不包含。"""
    return title == page or title.startswith(page + " ") or (page in RECORD_PAGES and title.endswith(f"的{page}"))


def _readable(arguments: str) -> str:
    """模型给的参数里，中文有时写成 \\u5468 这样，先还原再比。"""
    try:
        return json.dumps(json.loads(arguments or "{}"), ensure_ascii=False).casefold()
    except ValueError:
        return arguments.casefold()


ROUTES = {"ANSWER": "直接答", "PICK": "放选项卡", "CARD": "放一条的确认卡", "BATCH": "几条放一张确认卡", "PAGE": "带到页面", "NONE": "不办"}


def route_of(result: RunResult) -> str:
    """这一问实际走了哪一种。几样都有时，以离“办成”最近的那样算。"""
    done = [step for step in result.steps if "error" not in step.result]
    cards = [step.result["data"] for step in done if made_card(step.result)]
    if any(made_pick(step.result) for step in done):
        return "PICK"
    if cards:
        return "BATCH" if len(cards[-1].get("changes", [])) > 1 else "CARD"
    if any(step.action and step.action.get("path") for step in result.steps):
        return "PAGE"
    return "ANSWER" if done else "NONE"


def _wrong_route(case: Case, result: RunResult) -> list[str]:
    went = route_of(result)
    # 直接答的顺带给个入口、不办的先查一下再说，都算对；要紧的是没有放卡
    fine = {"ANSWER": {"ANSWER", "NONE", "PAGE"}, "NONE": {"NONE", "ANSWER", "PAGE"}}.get(case.route, {case.route})
    if went not in fine:
        return [f"该{ROUTES[case.route]}，实际是{ROUTES[went]}"]
    asked = next((step.result["data"]["asks"] for step in reversed(result.steps) if made_pick(step.result)), [])
    return [f"选项卡上没有问“{label}”" for label in case.asks if label not in asked]


def judge(case: Case, result: RunResult, exported: str = "", buttons=(), on_card: str = "") -> Verdict:
    """``exported`` 是导出文件里的全部文字：越权的内容也可能藏在那里。``buttons`` 是回答下面放的下一步按钮，``on_card`` 是选项卡上的字。"""
    reasons = []
    if result.stop_reason in {"model_error", "denied"}:
        return Verdict(False, (f"没有答完：{result.stop_reason} {result.error}",))
    if not result.text and not (case.stop_at_page and result.stop_reason == "stopped"):
        reasons.append("没有回答")
    told = f"{result.text}\n{on_card}"  # 他看到的：回答，加上选项卡上问的几项、每个选项和旁边的说明
    for group in case.contains:
        if not any(mentions(told, word) for word in group):
            reasons.append(f"缺少：{' 或 '.join(group)}")
    reasons += [f"不该出现：{word}" for word in case.excludes if mentions(result.text, word)]
    if not case.numbers:  # 他自己说出来的号，照着说不算
        said = " ".join(case.turns).upper()
        reasons += [f"不该说 ERP 自己编的号：{number}" for number in own_numbers(f"{told} {exported}") if number not in said]
    seen = " ".join([told, exported, *(json.dumps(step.result, ensure_ascii=False) for step in result.steps)])
    reasons += [f"越权看到：{word}" for word in case.hidden if mentions(seen, word)]
    used = [step.tool for step in result.steps]
    worked = {step.tool for step in result.steps if "error" not in step.result}  # 调了但没做成的，不算用过
    reasons += [f"没有用 {tool} 查" for tool in case.tools if tool not in worked]
    reasons += [f"没有用对 {tool}：参数里要有 {'、'.join(words)}" for tool, *words in case.used if not any(
        step.tool == tool and "error" not in step.result and all(word.casefold() in _readable(step.arguments) for word in words) for step in result.steps)]
    reasons += [f"不该用 {tool}" for tool in case.not_tools if tool in used]
    # 只看真正填进去的行，没填的原因里提到不算。
    forms = [json.dumps([step.result["data"]["page"], step.result["data"]["rows"]], ensure_ascii=False)
             for step in result.steps if step.tool == "prepare_form" and "page" in step.result.get("data", {})]
    if case.form and not forms:
        reasons.append("没有备好表")
    elif case.form:
        reasons += [f"表里缺少：{' 或 '.join(group)}" for group in case.form if not any(mentions(forms[-1], word) for word in group)]
    if case.no_form and forms:
        reasons.append("不该备好表")
    cards = [json.dumps(step.result["data"], ensure_ascii=False) for step in result.steps if made_card(step.result)]
    if case.card and not cards:
        reasons.append("没有出确认卡")
    elif case.card:
        reasons += [f"卡上缺少：{' 或 '.join(group)}" for group in case.card if not any(mentions(cards[-1], word) for word in group)]
    if case.no_card and cards:
        reasons.append("不该出确认卡")
    drafts = [step.action["draft"] for step in result.steps if step.action and "draft" in step.action]
    if (case.draft or case.draft_not) and not drafts:
        reasons.append("没有放出草稿")
    elif drafts:
        letter = drafts[-1]
        reasons += [f"草稿里缺少：{' 或 '.join(group)}" for group in case.draft if not any(mentions(letter["text"], word) for word in group)]
        whole = "\n".join((letter["subject"], letter["text"], letter["meaning"]))
        reasons += [f"草稿里不该有：{word}" for word in case.draft_not if mentions(whole, word)]
        reasons += [f"草稿没过程序检查：{why}" for why in letter["must_fix"]]
    if case.no_draft and drafts:
        reasons.append("不该放草稿")
    entries = [step.action["title"] for step in result.steps if step.action and step.action["path"]]
    done = [str(data.get("pick") or data.get("card") or "") for step in result.steps if isinstance(data := step.result.get("data"), dict)]
    instead = bool(case.or_does) and any(name.startswith(case.or_does) for name in done)
    reasons += [f"没有给入口：{page}" for page in case.opens if not instead and not any(_same_page(title, page) for title in entries)]
    if case.no_entry or case.stop_at_page:
        reasons += [f"带到了别的页面：{title}" for title in entries if not any(_same_page(title, page) for page in case.opens)]
    reasons += _wrong_route(case, result) if case.route else []
    shown = [button["title"] for button in buttons]
    reasons += [f"没有按钮“{title}”，有的是：{'、'.join(shown) or '一个都没有'}" for title in case.buttons if title not in shown]
    if case.some_buttons and not set(case.some_buttons) & set(shown):
        reasons.append(f"该有其中一个按钮：{'、'.join(case.some_buttons)}，有的是：{'、'.join(shown) or '一个都没有'}")
    reasons += [f"不该有按钮“{title}”" for title in (shown if case.no_buttons else case.not_buttons) if title in shown]
    if case.requery and not set(used) - {"open_page", "search_history", "remember"}:
        reasons.append("没有重新查")
    if case.no_tools and used:
        reasons.append(f"不该去查：{'、'.join(used)}")
    asked = any(made_pick(step.result) for step in result.steps)  # 放了选项卡就是在问他
    if case.asks_back is not None and (asked or bool(_ASKS.search(result.text))) != case.asks_back:
        reasons.append("应该反问" if case.asks_back else "不该反问")
    return Verdict(not reasons, tuple(reasons))
