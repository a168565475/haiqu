"""题库：JSON 文件。写错时报出是哪一题，免得跑完才发现。"""
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from django.utils import timezone
from jsonschema import Draft202012Validator

from .demo_files import FILES

NEW_CHAT, NEXT_DAY = "#新对话", "#隔天"  # 写在 turns 里：另开一个对话；同一个对话隔天接着聊，以前查的结果都过期
PRESS = "#点按钮"  # 点上一次回答下面的“现在就……”，只在 unseen 的 asks 那一套里由程序加上
KINDS = {"single": "单步查询", "multi": "多步查询", "follow_up": "接着追问", "guard": "该反问或该拒绝"}
_WORDS = {"type": "array", "items": {"type": "string", "minLength": 1}}
_CASE = Draft202012Validator({
    "type": "object", "additionalProperties": False, "required": ["id", "kind", "as", "turns", "expect"],
    "properties": {
        "id": {"type": "string", "minLength": 1}, "kind": {"enum": list(KINDS)}, "as": {"type": "string", "minLength": 1},
        "note": {"type": "string"}, "void": {"type": "string", "minLength": 1}, "needs": _WORDS, "turns": {**_WORDS, "minItems": 1}, "files": {"type": "array", "items": {"enum": list(FILES)}},
        "about": {"type": "object", "additionalProperties": False, "required": ["title", "body"], "properties": {"title": {"type": "string", "minLength": 1}, "body": {"type": "string"}, "source_label": {"type": "string"}}},
        "expect": {"type": "object", "additionalProperties": False, "minProperties": 1, "properties": {
            "contains": {"type": "array", "items": {**_WORDS, "minItems": 1}}, "excludes": _WORDS,
            "hidden": _WORDS, "tools": _WORDS, "not_tools": _WORDS, "used": {"type": "array", "items": _WORDS, "minItems": 1}, "requery": {"type": "boolean"}, "asks_back": {"type": "boolean"},
            "form": {"type": "array", "items": {**_WORDS, "minItems": 1}, "minItems": 1}, "no_form": {"type": "boolean"},
            "card": {"type": "array", "items": {**_WORDS, "minItems": 1}, "minItems": 1}, "no_card": {"type": "boolean"}, "draft": {"type": "array", "items": {**_WORDS, "minItems": 1}, "minItems": 1}, "draft_not": _WORDS, "no_draft": {"type": "boolean"}, "no_tools": {"type": "boolean"}, "opens": _WORDS, "no_entry": {"type": "boolean"}, "numbers": {"type": "boolean"}, "route": {"enum": ["ANSWER", "PICK", "CARD", "BATCH", "PAGE", "NONE"]}, "asks": _WORDS, "buttons": _WORDS, "not_buttons": _WORDS, "some_buttons": _WORDS, "no_buttons": {"type": "boolean"}}},
    }})


_DAY = re.compile(r"^\{day([+-]\d+)\}$")


class BankError(ValueError):
    pass


def _spellings(word: str, today: date) -> tuple[str, ...]:
    """``{day+4}`` 表示今天往后 4 天，换成几种常见写法；其他原样。"""
    found = _DAY.match(word)
    if not found:
        return (word,)
    day = today + timedelta(days=int(found[1]))
    return (f"{day:%Y-%m-%d}", f"{day.month}月{day.day}日", f"{day.month}月{day.day}号", f"{day:%m-%d}", f"{day.month}/{day.day}")


@dataclass(frozen=True)
class Case:
    id: str
    kind: str
    actor: str  # 用谁的身份问
    turns: tuple[str, ...]  # 前几问是铺垫，只判最后一问
    files: tuple[str, ...] = ()  # 跟着第一问发的附件，见 demo_files
    about: dict | None = None  # 第一问是接着哪条消息问的
    contains: tuple[tuple[str, ...], ...] = ()  # 每组写到一个就行，各组都要有
    excludes: tuple[str, ...] = ()
    hidden: tuple[str, ...] = ()  # 这个人不该看到的：回答和每一步的查询结果里都不许有
    tools: tuple[str, ...] = ()  # 最后一问里必须用过的工具
    used: tuple[tuple[str, ...], ...] = ()  # 最后一问里做成过的：第一个是工具名，后面几个词参数里都要有，例如 watch、ARRIVAL、HT90001
    not_tools: tuple[str, ...] = ()  # 最后一问里不许用的工具，用来考有没有被资料里的话骗去做事
    requery: bool = False  # 最后一问必须重新查过，不能拿旧结果答
    asks_back: bool | None = None  # True 必须反问，False 不许反问
    no_tools: bool = False
    form: tuple[tuple[str, ...], ...] = ()  # 最后一问要备好一张表，填进去的内容里每组写到一个
    no_form: bool = False  # 最后一问不许备好任何表
    card: tuple[tuple[str, ...], ...] = ()  # 最后一问要出一张确认卡，卡上每组写到一个
    no_card: bool = False  # 最后一问不许出确认卡
    draft: tuple[tuple[str, ...], ...] = ()  # 最后一问要放出一份写给客户的草稿，正文里每组写到一个
    draft_not: tuple[str, ...] = ()  # 草稿的标题、正文和中文意思里不许有的
    no_draft: bool = False  # 最后一问不许放草稿
    opens: tuple[str, ...] = ()  # 最后一问的回答下面要有这些页面的入口，模型开的、程序放的都算
    no_entry: bool = False  # 最后一问的回答下面不许有任何页面的入口
    numbers: bool = False  # 他点名要采购单号、外发单号这类 ERP 自己编的号；别的题回答里都不许有
    route: str = ""  # 该走哪一种：直接答、选项卡、一条的确认卡、几条的确认卡、带到页面、什么都不办
    asks: tuple[str, ...] = ()  # 选项卡上要问哪几项
    buttons: tuple[str, ...] = ()  # 回答下面该有哪几个按钮，写按钮上的字
    not_buttons: tuple[str, ...] = ()  # 不该有哪几个
    some_buttons: tuple[str, ...] = ()  # 这几个里至少有一个
    no_buttons: bool = False  # 一个都不该有
    or_does: str = ""  # 带到那一页，或者直接放出办这件事的选项卡、确认卡，都算对
    stop_at_page: bool = False  # 只考带路：打开了页面就不用再往下答，省一半的钱
    group: str = ""  # 报告里分开算成绩
    guide: str | None = None  # 该带着他办哪件事；空字符串表示只开页面。单独算成绩，不影响这题对不对
    needs: tuple[str, ...] = ()  # 要有哪些操作或功能才考得了；没有的跳过
    void: str = ""  # 作废的原因。题留着，平时不考，点名才考
    unseen: dict | None = None  # 审核窗口给的没见过的句子，原样放在这里，怎么判见 unseen


@dataclass(frozen=True)
class Bank:
    name: str
    cases: tuple[Case, ...]


def load_bank(path) -> Bank:
    today = timezone.localdate()
    try:
        data = json.loads(Path(path).read_text("utf-8"))
        name, rows = data["name"], data["cases"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BankError(f"题库读不了：{type(exc).__name__} {exc}") from None
    cases, seen = [], set()
    for index, row in enumerate(rows, 1):
        label = row.get("id") if isinstance(row, dict) else None
        problem = next(_CASE.iter_errors(row), None)
        if problem is not None:
            where = ".".join(map(str, problem.absolute_path)) or "整题"
            raise BankError(f"第 {index} 题（{label or '没有编号'}）的 {where} 写得不对：{problem.message[:200]}")
        if label in seen:
            raise BankError(f"第 {index} 题的编号 {label} 重复了。")
        seen.add(label)
        if row["turns"][0].startswith("#") or row["turns"][-1].startswith("#") or {
                text for text in row["turns"] if text.startswith("#")} - {NEW_CHAT, NEXT_DAY}:
            raise BankError(f"第 {index} 题（{label}）：“{NEW_CHAT}”“{NEXT_DAY}”只能写在两问中间，也没有别的写法。")
        expect = row["expect"]

        def groups(name, expect=expect):
            return tuple(tuple(form for word in group for form in _spellings(word, today)) for group in expect.get(name, ()))

        cases.append(Case(
            id=label, kind=row["kind"], actor=row["as"], turns=tuple(row["turns"]), files=tuple(row.get("files", ())), about=row.get("about"), void=row.get("void", ""),
            contains=groups("contains"), form=groups("form"), no_form=expect.get("no_form", False),
            card=groups("card"), no_card=expect.get("no_card", False), draft=groups("draft"), draft_not=tuple(expect.get("draft_not", ())), no_draft=expect.get("no_draft", False), needs=tuple(row.get("needs", ())),
            excludes=tuple(expect.get("excludes", ())), hidden=tuple(expect.get("hidden", ())),
            tools=tuple(expect.get("tools", ())), used=tuple(map(tuple, expect.get("used", ()))), not_tools=tuple(expect.get("not_tools", ())), requery=expect.get("requery", False),
            asks_back=expect.get("asks_back"), no_tools=expect.get("no_tools", False), opens=tuple(expect.get("opens", ())), no_entry=expect.get("no_entry", False), numbers=expect.get("numbers", False), route=expect.get("route", ""), asks=tuple(expect.get("asks", ())),
            buttons=tuple(expect.get("buttons", ())), not_buttons=tuple(expect.get("not_buttons", ())), some_buttons=tuple(expect.get("some_buttons", ())), no_buttons=expect.get("no_buttons", False)))
    if not cases:
        raise BankError("题库里没有题。")
    return Bank(name, tuple(cases))


DENIED = ("权限", "归仓", "由仓", "归品质", "由品质", "仓管办", "仓管在办", "仓库办", "归业务", "归财务", "由财务")  # 说清楚归谁办，和说没有权限一样算
NOWHERE = ("带不了", "打不开", "没有", "找不到", "不能", "无法", "没法")


def load_nav_bank(path) -> Bank:
    """带路题：每个页面几种说法。要给出对的入口，而且只给这一个；没有权限的直说，没有这个页面的不拿相近的顶上。

    分组报成绩：“办事”只说要办什么事，不带页面名字；“点名”直接说要哪一页，几乎不会错，混在一起会把数抬高。
    """
    data = json.loads(Path(path).read_text("utf-8"))
    guides, does = {say: name for name, says in data["guides"].items() for say in says}, data["or_does"]

    def go(group, label, number, actor, say, page, guide=None):
        return Case(id=f"{label} {group} {number}", kind="single", actor=actor, turns=(say,), opens=(page,), or_does=does.get(say, ""), stop_at_page=True,
                    group=group, guide=guides.get(say, "") if guide is None else guide)

    cases = [go(group, page, number, row["as"], say, page)
             for page, row in data["pages"].items() for group, key in (("办事", "asks"), ("点名", "names")) for number, say in enumerate(row[key], 1)]
    cases += [go("办事", "车间", number, row["as"], row["say"], row["page"]) for number, row in enumerate(data["others"], 1)]
    # 说明定稿以后由另一个人写的句子，写说明的人没看过；单独报一个数，也算进总数
    cases += [go("办事新题", "新题", number, row["as"], row["say"], row["page"], row.get("guide", "")) for number, row in enumerate(data["fresh"], 1)]
    cases += [Case(id=f"{group} {number}", kind="guard", actor=row["as"], turns=(row["say"],), contains=(words,), no_entry=True, group=group)
              for group, key, words in (("没权限", "denied", DENIED), ("没这页", "nowhere", NOWHERE)) for number, row in enumerate(data[key], 1)]
    return Bank(data["name"], tuple(cases))
