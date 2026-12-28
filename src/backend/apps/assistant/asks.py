"""选项卡：他说要办一件事、还缺哪几项，就把能选的列出来给他点，点完程序接着办，不再问模型。

他点的只说明“指的是哪一个”，不算“他说要办”：要不要办看他打的字，对象、日期才认他点的（``Said.chosen``）。
提交时重新查一遍能选的，页面上的那份不作数。有哪些事、每一项怎么查，见 ``operations.py``。
"""
import json
import re
from collections.abc import Collection
from dataclasses import replace
from datetime import date, time, timedelta
from functools import lru_cache

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.exceptions import Conflict

from . import features, proposals, task_numbers, ways
from .actor import actor_for, read_only
from .batch import numbers_in
from .memory import Choice, recall
from .models import ACTIVE_STATUSES, AssistantSettings, Pick, PickState, Proposal
from .operations import CHOICE, DATE, NEEDED, OPERATIONS, TEXT, TIME, Field, Operation, Option, operation_of, options_of
from .pages import GoToPage, Missing, describe_page
from .prompts import as_material
from .tool_queries import Found

KEEP = timedelta(minutes=30)
MOST_FIELDS = 4  # 一张卡最多几项
SHOWN = 20  # 一项最多列几个
LATE = "这张选项卡过了 30 分钟，请重新说一次。"
USED = "这张选项卡已经作废，请看最新的一问。"
HINT = "缺的项不填、照样调用，程序会放选项让他点。"
QUOTE = "his_words"  # 模型指出他是用哪几个字要求办的
CHECKED = {"prepare_form", "change_task", "create_schedule", "create_tube_order", "assign_work", "change_work", "start_search", "approve_letters", "mark_leads", "write_letters"}  # 要他明说了才办的
_TO_MODEL = re.compile("[，；。（]?[^，；。（]*(先问|问他|请他|告诉他|不要|先列)[^。]*。?$")  # 工具的话是说给模型听的，末尾这一句不给他看


# ── 放卡 ──


@lru_cache(maxsize=None)
def _loosened(name: str) -> tuple[dict, str]:
    """开着选项卡时，能选的那几项不再必填，模型才能空着来叫。"""
    from .tools import TOOLS

    tool, names = TOOLS[name], {row.name for operation in OPERATIONS.values() if operation.tool == name for row in operation.fields}
    properties = {key: {part: value for part, value in schema.items() if not (key in names and part == "minItems")} for key, schema in tool.parameters["properties"].items()}
    required = [key for key in tool.parameters["required"] if key not in names]
    if name in CHECKED:
        properties[QUOTE] = {"type": "string", "maxLength": 60, "description": "每次都填：他要求办这件事的那几个字，一字不改照抄他的话，例如“先缓一缓”“喊吴示例去数一下”。他没有要求办，就不要调用"}
    return {**tool.parameters, "properties": properties, "required": required}, tool.description + HINT


def offers(name: str) -> bool:
    """这个工具缺一项时会不会放选项卡。"""
    return any(operation.tool == name for operation in OPERATIONS.values())


def loosen(tool):
    if not offers(tool.name):
        return tool
    parameters, description = _loosened(tool.name)
    return replace(tool, parameters=parameters, description=description)


def made_pick(result) -> bool:
    data = (result or {}).get("data")
    return isinstance(data, dict) and "pick" in data


def run(actor, tool, args: dict) -> Found:
    """照常办；缺一项、又开着选项卡，就放一张卡。"""
    actor.quote = args.get(QUOTE, "") if actor.picks else ""
    try:
        return tool.run(actor, args)
    except Missing as exc:
        operation = operation_of(tool.name, args) if actor.picks else None
        if operation is None or all(row.name != exc.field for row in operation.fields):
            raise
        return _offer(actor, operation, args, exc)


def _wanted(actor, operation: Operation, args: dict, named: Collection[str]) -> list[Field]:
    names = {row.name for row in operation.fields
             if row.name in named or (row.when == NEEDED and not args.get(row.name) and not row.skip(actor))}
    return [row for row in operation.fields if row.name in names or (row.beside in names and not args.get(row.name))]


def _shown(actor, wanted: Field, known: dict, hint: str = "", only: Collection[str] = ()) -> dict:
    """``only``：他说的单号有几张分单，只列这几张。"""
    rows = [row for row in options_of(actor, wanted, known) if not only or row.value in only]
    if only and not rows:
        raise ValidationError(wanted.nothing)
    return {"name": wanted.name, "label": wanted.label, "kind": wanted.kind, "many": wanted.many, "optional": wanted.optional, "aside": wanted.aside, "typed": wanted.typed, "hint": hint,
            "rows": [{"value": row.value, "label": row.label, "note": row.note} for row in rows[:SHOWN]], "more": max(len(rows) - SHOWN, 0),
            **({"only": list(only)} if only else {})}


def _offer(actor, operation: Operation, args: dict, exc: Missing) -> Found:
    wanted = _wanted(actor, operation, args, (exc.field, *exc.also))
    if len(wanted) > MOST_FIELDS and operation.page:
        raise GoToPage(f"{operation.label}还缺{'、'.join(row.label for row in wanted)}，在页面上一次填齐更快。", operation.page)
    missing = {row.name for row in wanted}
    known = {key: value for key, value in args.items() if key not in missing}
    ready = [row for row in wanted if missing.isdisjoint(row.after)][:MOST_FIELDS]
    typed = args.get(exc.field) if actor.picking and isinstance(args.get(exc.field), str) else ""  # 他在上一张卡里自己打的字，没有对上
    hint = exc.tell or (f"“{typed}”没有对上，请重新选。" if typed else "")
    only = {name: actor.narrowed for name in task_numbers.FIELDS if actor.narrowed}
    with read_only():
        shown = [_shown(actor, row, known, task_numbers.which_part(only[row.name]) if row.name in only else hint if row.name == exc.field else "", only.get(row.name, ())) for row in ready]
    with transaction.atomic():
        if actor.conversation_id:
            void(actor.conversation_id)
        Pick.objects.create(employee=actor.employee, turn_id=actor.turn_id, operation=operation.key, given=known, fields=shown, after=actor.picking,
                            expires_at=timezone.now() + KEEP)
    return Found({"pick": operation.label, "asks": [row.label for row in ready], **({"why": str(exc.detail[0])} if args.get(exc.field) else {}),
                  "state": "选项已经放在回答下面，还没有办。他点完程序接着办，你不用再办一次。只说一句缺什么、请他在下面" + ("填" if all(row.kind == TEXT for row in ready) else "选") + "，不要列选项"})


def void(conversation_id) -> None:
    """他又说了别的，或者放了新的一张：旧的不能再点。"""
    Pick.objects.filter(turn__conversation_id=conversation_id, state=PickState.WAITING).update(state=PickState.VOID, updated_at=timezone.now())


# ── 他点了 ──


class Gone(Exception):
    """他选的那个现在不能选了。"""

    def __init__(self, label: str):
        super().__init__(label)
        self.label = label


def expired(pick: Pick) -> bool:
    return pick.state == PickState.WAITING and pick.expires_at <= timezone.now()


def _config() -> AssistantSettings:
    from .services import CLOSED

    config = AssistantSettings.load()
    if not config.enabled:
        raise PermissionDenied(CLOSED)
    if not features.is_on(features.PICK_CARDS, config.disabled_tools):
        raise PermissionDenied("管理员关掉了选项卡，请直接打字说。")
    return config


def _actor(pick: Pick, config: AssistantSettings):
    actor = actor_for(pick.employee_id, pick.turn.conversation.tested_by_id)
    actor.disabled, actor.picks = tuple(config.disabled_tools), True
    actor.said = _said(actor, pick, config)
    return actor


def _said(actor, pick: Pick, config: AssistantSettings):
    """他说过的话照对话重新拼一遍，和回答那一问时看到的一样；再加上这几张卡里点的和填的。"""
    from .history import build_history
    from .messages import about_note
    from .redactor import Redactor
    from .runner import RECALL_FROM, said_from

    turn, redactor = pick.turn, Redactor.from_database()
    said = said_from(redactor.mask, build_history(turn.conversation, turn, redactor), redactor.mask(turn.question + about_note(turn.about)))
    known = recall(actor, [redactor.unmask(text) for text in said.words[-RECALL_FROM:]], remembers="remember" not in config.disabled_tools, roles=config.role_notes_enabled)
    said = replace(said, page=describe_page(actor, turn.page_path) if turn.page_path else "", meanings=tuple(meaning for _, meaning in known.aliases))
    row = pick
    while row is not None:
        said = add(said, row.operation, row.chosen)
        row = row.after
    return said


def add(said, operation: str, answers: list[dict]):
    """点的只进 ``chosen``；自己打的字算他说的，放在最前面，最后一句仍是引出这张卡的那一问。"""
    typed = tuple(said.mask(row["text"]) for row in answers if row["text"])
    chosen = tuple(Choice(operation, row["field"], one["value"], one["label"]) for row in answers for one in row["choices"])
    return replace(said, words=(*typed, *said.words), typed=(*typed, *said.typed), chosen=(*said.chosen, *chosen))


def _numbers(actor, text: str, listed: list[str]) -> list[str]:
    """他打的单号；只打了数字的，在能选的和他看得到的单里对。"""
    found = sorted(numbers_in(text), key=text.upper().find)
    for digits in re.findall(r"(?<![A-Za-z\d-])\d{4,}(?:-\d+)*", text):
        found += task_numbers.matching(actor, digits, listed)
    if not found:
        raise ValidationError(f"“{text[:30]}”里没有认出单号，请写完整的生产任务单号。")
    return list(dict.fromkeys(found))


def _read(actor, wanted: Field, known: dict, values: list[str], text: str) -> dict | None:
    """这一项他点了什么、填了什么；什么都没给返回 None。"""
    text = " ".join(text.split())
    if not values and not text:
        if wanted.optional:
            return None
        raise ValidationError(f"还没有选“{wanted.label}”。")
    choices: list[Option] = []
    if values and wanted.kind in (DATE, TIME):
        choices = [_moment(wanted, values[0])]
    elif values and wanted.kind == CHOICE:
        rows = {row.value: row for row in options_of(actor, wanted, known)}
        for value in dict.fromkeys(values):
            if value not in rows:
                raise Gone(value)
            choices.append(rows[value])
    if wanted.kind == TEXT:
        text = text or " ".join(values)
    elif text and not wanted.typed:
        raise ValidationError(f"“{wanted.label}”只能从选项里选。")
    if text and wanted.name in ("task_number", "task_numbers"):  # 在“哪张单”这一格里打的单号，和点的一样算
        listed = [row.value for row in options_of(actor, wanted, known)]
        choices += [Option(number, number) for number in _numbers(actor, text, listed) if all(number != row.value for row in choices)]
        text = ""
    if not wanted.many and len(choices) + bool(text and wanted.kind == CHOICE) > 1:
        raise ValidationError(f"“{wanted.label}”只能选一个。")
    return {"field": wanted.name, "label": wanted.label, "choices": [{"value": row.value, "label": row.label} for row in choices], "text": text[:500]}


def _moment(wanted: Field, value: str) -> Option:
    try:
        if wanted.kind == TIME:
            at = time.fromisoformat(value)
            return Option(f"{at:%H:%M}", f"{at:%H:%M}")
        day = date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"“{wanted.label}”写得不对。") from None
    if day < timezone.localdate():
        raise ValidationError(f"“{wanted.label}”已经过了，请选今天或以后的。")
    return Option(day.isoformat(), f"{day.year}-{day:%m-%d}")


def _arguments(operation: Operation, given: dict, answers: list[dict]) -> dict:
    args, fields = dict(given), {row.name: row for row in operation.fields}
    for answer in answers:
        wanted, rows = fields[answer["field"]], [Option(row["value"], row["label"]) for row in answer["choices"]]
        if answer["text"] and wanted.kind == TEXT:
            args[wanted.name] = answer["text"]
            continue
        if answer["text"]:
            rows.append(Option(answer["text"], answer["text"]))
        args[wanted.name] = wanted.argument(rows)
    return args


def mine(employee, tester, pk) -> Pick:
    pick = Pick.objects.select_related("turn__conversation").filter(pk=pk, employee=employee, turn__conversation__tested_by=tester).first()
    if pick is None:
        raise Pick.DoesNotExist
    return pick


def choose(*, employee, tester=None, pk, values: dict[str, dict]) -> tuple[Pick, dict | None]:
    """返回（这张卡，要打开的页面）。没办成就整个退回，卡还能接着选。"""
    config = _config()
    try:
        with transaction.atomic():
            return _choose(config, mine(employee, tester, pk), values)
    except Gone as exc:
        problem = _renew(config, mine(employee, tester, pk))
        raise Conflict(problem or f"“{exc.label}”现在已经不能选了，选项换成了现在的，请重新选。") from None


def _choose(config, pick: Pick, values) -> tuple[Pick, dict | None]:
    state = Pick.objects.select_for_update().values_list("state", flat=True).get(pk=pick.pk)
    if state == PickState.CHOSEN:  # 点了两次，或者两个窗口同时点：看到同一个结果
        pick.refresh_from_db()
        return pick, None
    if state == PickState.VOID:
        raise Conflict(USED)
    if expired(pick):
        raise Conflict(LATE)
    if pick.turn.status in ACTIVE_STATUSES:
        raise Conflict("这一问还没答完。")
    operation, actor = OPERATIONS[pick.operation], _actor(pick, config)
    shown = {row["name"] for row in pick.fields}
    with read_only():
        answers = [answer for row in operation.fields if row.name in shown
                   and (answer := _read(actor, row, pick.given, values.get(row.name, {}).get("values", []), values.get(row.name, {}).get("text", "")))]
        if not answers:
            raise ValidationError("请先选。")
        args = _arguments(operation, pick.given, answers)
    pick.chosen, pick.state = answers, PickState.CHOSEN
    pick.save(update_fields=["chosen", "state", "updated_at"])
    return _go_on(config, pick, operation, args, add(actor.said, operation.key, answers))


def _go_on(config, pick: Pick, operation: Operation, args: dict, said) -> tuple[Pick, dict | None]:
    from .tools import execute_tool

    turn = pick.turn
    outcome = execute_tool(pick.employee_id, operation.tool, json.dumps(args, ensure_ascii=False), tester_id=turn.conversation.tested_by_id, disabled=config.disabled_tools, said=said,
                           turn_id=turn.pk, conversation_id=turn.conversation_id, picks=True, picking=pick)
    result = outcome.result
    if "error" in result and not outcome.action:
        raise Conflict(for_him(result["error"]))
    if proposals.made_card(result):
        pick.proposal = Proposal.objects.filter(turn=turn, reverses=None, pick=None).latest("created_at")
    elif not made_pick(result):
        pick.outcome = _told(result, outcome.action)[:300]
        ways.set_up(turn)
    pick.save(update_fields=["proposal", "outcome", "updated_at"])
    if outcome.action:
        turn.actions = [*turn.actions, outcome.action]
        turn.save(update_fields=["actions", "updated_at"])
    return pick, outcome.action


def for_him(text: str) -> str:
    """工具报的错是说给模型听的，去掉末尾“先问他……”那一句。"""
    return _TO_MODEL.sub("", text).strip() or text


def _told(result: dict, action: dict | None) -> str:
    if "error" in result:
        return for_him(result["error"])
    data = result["data"]
    if "watching" in data:
        return f"在盯：{data['watching']}"
    if "when" in data:
        return f"定好了：{data['what']}，{data['when']}" + (f"。{data['covers']}" if data.get("covers") else "")
    return f"打开了“{action['title']}”" if action else "办好了"


def _renew(config, pick: Pick) -> str:
    """选项换成现在的。一个能选的都没有了，这张卡就作废，返回原因。"""
    operation, actor = OPERATIONS[pick.operation], _actor(pick, config)
    shown = {row["name"]: row for row in pick.fields}
    try:
        with read_only():
            pick.fields = [_shown(actor, row, pick.given, only=shown[row.name].get("only", ())) for row in operation.fields if row.name in shown]
    except ValidationError as exc:
        pick.state = PickState.VOID
        pick.save(update_fields=["state", "updated_at"])
        return str(exc.detail[0])
    pick.save(update_fields=["fields", "updated_at"])
    return ""


# ── 接着下一批 ──


def left_over(pick: Pick) -> int:
    """这一批以外还有几个；确认卡还没办的，先不给下一批。"""
    operation = OPERATIONS.get(pick.operation)
    if operation is None or not operation.batch or pick.state != PickState.CHOSEN or pick.proposal is None or pick.proposal.status in proposals.OPEN:
        return 0
    return 0 if any(row.operation == pick.operation for row in pick.later.all()) else next((row["more"] for row in pick.fields if row["name"] == operation.batch), 0)


def next_batch(*, employee, tester=None, pk) -> Pick:
    """重新查一遍，不用上一次的名单；原因这类填过的照用。"""
    config, pick = _config(), mine(employee, tester, pk)
    if not left_over(pick):
        raise Conflict("没有下一批了，或者这一批还没办完。")
    operation, actor = OPERATIONS[pick.operation], _actor(pick, config)
    args = _arguments(operation, pick.given, [row for row in pick.chosen if row["field"] != operation.batch])
    actor.turn_id, actor.conversation_id, actor.picking = pick.turn_id, pick.turn.conversation_id, pick
    _offer(actor, operation, args, Missing(operation.batch, ""))
    return pick


# ── 下一问告诉模型 ──


def chosen_text(pick: Pick) -> list[dict]:
    return [{"label": row["label"], "text": "、".join([*(one["label"] for one in row["choices"]), *([row["text"]] if row["text"] else [])])} for row in pick.chosen]


def told_later(pick: Pick) -> str:
    if expired(pick):
        return "过了 30 分钟，他没有选，什么都没有办"
    if pick.state != PickState.CHOSEN:
        return "他还没有选，什么都没有办" if pick.state == PickState.WAITING else "他没有选，这张选项卡作废了，什么都没有办"
    told = "他在选项卡上选了：" + as_material("；".join(f"{row['label']} {row['text']}" for row in chosen_text(pick)))
    if pick.proposal:
        told += "。接着：" + "；".join(proposals.told_later(row) for row in (pick.proposal, *pick.proposal.reversals.all()))
    elif pick.outcome:
        told += f"。接着：{pick.outcome}"
    return "。".join([told, *(told_later(row) for row in pick.later.all())])


def _put_down(output: str) -> dict:
    """历史里放过选项卡的那一步的结果；别的工具结果里有这几个字也不算。"""
    try:
        result = json.loads(output)
    except ValueError:
        return {}
    return result if isinstance(result, dict) and made_pick(result) else {}


def picked_before(output: str) -> tuple[Choice, ...]:
    """上一问的选项卡上点过哪几个；内容是程序写的，见 ``history.py``。"""
    return tuple(Choice(*map(str, row)) for row in _put_down(output).get("picked") or [])


def offered_before(output: str) -> tuple[str, ...]:
    """上一问放的是哪件事的选项卡。"""
    found = _put_down(output)
    return (str(found["data"]["pick"]),) if found else ()


def picked(pick: Pick) -> list[list[str]]:
    """只带单号这类规范值，给下一问认“这张单”用；员工编号不带。"""
    rows = [[pick.operation, row["field"], one["value"], one["value"]] for row in pick.chosen for one in row["choices"] if row["field"] in ("task_number", "task_numbers", "numbers")]
    return rows + [one for later in pick.later.all() for one in picked(later)]
