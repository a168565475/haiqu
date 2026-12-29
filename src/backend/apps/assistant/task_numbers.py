"""他说的单号对成 ERP 里完整的：工人平时只说 90001，单子是 HT90001。

只在他看得到的单里对，字母后面的数字要整个对得上；对上的不止一个号，就原样交回去。
这里只管“指的是哪一张”。是不是叫现在办，各工具先看过了才会用到单号，所以补了单号也不会多出卡来。
"""
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import replace

from rest_framework.exceptions import APIException

from .other_order import means_another
from .pages import WAGES, _visible_outsourcing, purchase_tasks, visible_tasks

FIELDS = ("task_number", "task_numbers")
FILLED = {"prepare_form", "change_task", "create_schedule", "review_wage", "hand_in_wage", "submit_reports", "watch"}  # 模型漏了单号时替它补的；派工作里单号不是必填，不补
RECORDS = {"生产任务单", "采购单", "外发单"}  # open_page 里按生产任务单号找的单据；清单页的搜索词不动
_WHOLE_ORDER = {"ARRIVAL", "RETURN"}  # 盯这两样时说大单号就行，几张分单一起盯

_DIGITS = re.compile(r"\d{4,}(?:-\d+)*")
_NUMBER = re.compile(r"(?:[A-Z]{1,6}-?)?\d{4,}(?:-\d+)*")
_SPOKEN = re.compile(rf"(?<![A-Z\d.\-*×])(?:{_NUMBER.pattern})(?![A-Z\d*×]|\.\d)")
_DAY = re.compile(r"20\d\d[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?")
_COUNTED = re.compile(r"\s*(?:个|米|支|根|套|件|颗|只|片|卷|箱|桶|公斤|千克|斤|吨|KG|元|块钱|年|小时|分钟)")


def _normal(text: str) -> str:
    return unicodedata.normalize("NFKC", text).upper()


def _seen(actor) -> Iterable:
    """他看得到的单：生产订单页、采购单页、外发页，各按自己的权限。"""
    for rows, field in ((visible_tasks, "task_number"), (purchase_tasks, "task_number"), (_visible_outsourcing, "product_line__production_task__task_number")):
        try:
            yield rows(actor), field
        except APIException:  # 他没有这一页
            continue


def _choices(actor, tool: str, args: dict) -> list[str]:
    """这件事现在能选的单；还不知道盯什么、领哪一道的，先不管。"""
    from .operations import operation_of, options_of

    operation = operation_of(tool, args)
    wanted = next((row for row in operation.fields if row.name in FIELDS), None) if operation else None
    if wanted is None or any(not args.get(name) for name in wanted.after):
        return []
    try:
        return [row.value for row in options_of(actor, wanted, args)]
    except APIException:
        return []


def matching(actor, spoken: str, choices: Iterable[str] = ()) -> list[str]:
    """他说的这个号是哪几张。有整个一样的只算那一张，没有才算它的分单。"""
    number = _normal(spoken).strip()
    if not _NUMBER.fullmatch(number):
        return []
    whole = re.compile(rf"{'' if number[0].isalpha() else '[A-Za-z]+-?'}{re.escape(number)}(?:-[0-9]+)*", re.I)
    found = {choice for choice in choices if whole.fullmatch(choice)}
    for rows, field in _seen(actor):
        found.update(rows.filter(**{f"{field}__iregex": f"^{whole.pattern}$"}).order_by().values_list(field, flat=True))
    exact = {one for one in found if re.fullmatch(rf"(?:[A-Za-z]+-?)?{re.escape(number)}", one, re.I)}
    return sorted(exact or found)


def _same_order(found: list[str], spoken: str) -> str:
    """这几张是同一个大单号的，返回他说的那个号的完整写法；不是同一个就空着。"""
    parts = {re.match(rf"(?:[A-Za-z]+-?)?{re.escape(re.sub(r'^[A-Z]+-?', '', _normal(spoken).strip()))}", number, re.I)[0].upper() for number in found}
    return parts.pop() if len(parts) == 1 else ""


def _wholes(numbers: Iterable[str]) -> list[str]:
    """HT90003-1、-2 的大单号 HT90003。"""
    return sorted({re.sub(r"(?<=\d{4})(?:-\d+)+$", "", number) for number in numbers})


def which_part(numbers: tuple[str, ...]) -> str:
    """选项卡上的提示。"""
    return f"{'、'.join(_wholes(numbers))} 有 {len(numbers)} 张分单，请选是哪一张。"


def same_order(said, numbers: list[str]) -> bool:
    """他说的是一个大单号，这几张正是程序对上的分单。"""
    return set(numbers) == set(said.meant) and len(_wholes(numbers)) == 1


def settle(actor, tool, args: dict) -> dict:
    """调用工具之前过一遍单号，返回改好的参数。认不准的一律不动。"""
    if tool.name == "open_page":
        names = ("number",) if args.get("page") in RECORDS else ("number", "search") if args.get("page") == WAGES or args.get("guide") else ()
        return {**args, **{name: _complete(actor, args[name]) for name in names if _DIGITS.fullmatch(_normal(args.get(name, "")).strip())}}
    field = next((name for name in FIELDS if name in tool.parameters["properties"]), None)
    if field is None:
        return args
    given = args.get(field) or []
    given = [number for number in ([given] if isinstance(given, str) else given) if number.strip()]
    if tool.name not in FILLED:
        if not any(_DIGITS.fullmatch(_normal(number).strip()) for number in given):
            return args
        whole = [_complete(actor, number) for number in given]
        return {**args, field: whole if field == "task_numbers" else whole[0]}
    return _for_a_deed(actor, tool, args, field, given)


def _complete(actor, number: str) -> str:
    if not _DIGITS.fullmatch(_normal(number).strip()):
        return number
    return _same_order(matching(actor, number), number) or number


def _for_a_deed(actor, tool, args: dict, field: str, given: list[str]) -> dict:
    """办事的要落到一张单上：只对上一张就用它；是几张分单的，空着，让选项卡只列这几张。"""
    if args.get("action") == "LIST" or given and all(_exists(actor, number) for number in given):
        return args
    choices = _watched(actor) if args.get("action") == "STOP" else _choices(actor, tool.name, args)
    found = {number: matching(actor, number, choices) for number in given} if given else _left_out(actor, tool.name, args, choices)
    if not found or not all(numbers and _same_order(numbers, spoken) for spoken, numbers in found.items()):
        return args
    if tool.name == "watch" and args.get("kind") in _WHOLE_ORDER:
        found = {spoken: [_same_order(numbers, spoken)] for spoken, numbers in found.items()}
    every = list(dict.fromkeys(number for numbers in found.values() for number in numbers))
    if any(len(numbers) > 1 for numbers in found.values()):
        if any(number in choices for number in every) or not choices and tool.name == "watch":
            actor.narrowed = tuple(every)
            return {key: value for key, value in args.items() if key != field}
        every = every if field == "task_numbers" else every[:1]  # 一张都办不了：照样交过去，让工具说为什么
    if actor.said is not None:
        actor.said = replace(actor.said, meant=tuple(number for spoken, numbers in found.items() if _he_said(actor.said, spoken) for number in numbers))
    return {**args, field: every if field == "task_numbers" else every[0]}


def _exists(actor, number: str) -> bool:
    """给的就是完整的，单子也在：多数时候是这样，不用再往下对。"""
    return not _DIGITS.fullmatch(_normal(number).strip()) and any(rows.filter(**{field: number.strip().upper()}).exists() for rows, field in _seen(actor))


def _watched(actor) -> list[str]:
    from .watches import mine

    return list(mine(actor).values_list("task_number", flat=True))


def _he_said(said, spoken: str) -> bool:
    digits = re.sub(r"^[A-Za-z]+-?", "", spoken)
    return said.has(digits) or said.showed(digits)


# ── 模型漏了，从他这一问里补 ──


def _left_out(actor, tool: str, args: dict, choices: list[str]) -> dict[str, list[str]]:
    said = actor.said
    if said is None or not said.words:
        return {}
    text = _DAY.sub(lambda day: " " * len(day[0]), _normal(said.words[-1]))
    places = [place for place in _SPOKEN.finditer(text) if place[0][0].isalpha() or not _COUNTED.match(text, place.end())]
    places = [place for place in places if place[0][0].isalpha() or not text[place.end():].startswith("把") or matching(actor, place[0], choices)]  # “1200把椅子”
    if len({place[0] for place in places}) != 1:
        return {}
    found = matching(actor, places[0][0], choices)
    if not found:
        return {}
    seen = {number for rows, field in _seen(actor) for number in rows.order_by().values_list(field, flat=True)} | set(choices)
    return {} if means_another(actor, tool, args, text, found, places, seen) else {places[0][0]: found}
