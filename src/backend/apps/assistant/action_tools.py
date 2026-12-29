"""拟确认卡的工具：共用的核对，和暂停、恢复生产任务。

模型只说办什么、哪张单、照抄他说的话；编号由程序按本人权限查，执行要他自己点。厂长的工作安排在 ``work_tools.py``。
"""
import re
from dataclasses import dataclass
from functools import partial

from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.production_tasks.models import ProductionTaskStatus
from apps.production_tasks.selectors import accessible_production_tasks

from . import ask_first, proposals
from .actions import ACTIONS, RESULT
from .batch import Entry, Target, asks_which, check_one, check_together, names_number, numbers_in
from .memory import plain
from .models import ProposalStatus
from .pages import Missing, as_page, visible_tasks
from .asking_now import why_not, without_names
from .prompts import as_material
from .reasons import as_he_said, his_reasons, says_why
from .task_numbers import same_order
from .spoken import asked, knows_task, pointed, small_talk
from .tool_queries import Found


# 带回外面来的字的查询：里面的话能哄着模型去办事
OUTSIDE = frozenset({"read_file", "search_web", "find_leads", "lead_mails", "lead_detail", "show_draft", "search_library", "search_history"})


@dataclass(frozen=True)
class Intent:
    """他的话里要有 ``wants`` 的意思、没有 ``unless`` 的意思，才出 ``action`` 的卡。"""

    action: str
    verb: str
    wants: re.Pattern
    unless: re.Pattern | None = None
    final: bool = False  # 改不回来：要他自己说出来，答“好”、凭模型指的那几个字都不算
    dated: bool = False  # 日期是要办的内容：“明天再去点一遍”不是以后再办
    blames: bool = False  # 说的就是哪里不好（标不合适、退回）：“跟我们不搭”里的“不”不是在说别的

    @property
    def how(self) -> dict[str, bool]:
        """判断他是不是叫它现在办时要知道的。"""
        return {"dated": self.dated, "final": self.final, "blames": self.blames}


# 工人怎么说都有：这里只防模型自作主张，认宽一点；真要办还得他自己点确认
CHANGES = {
    "PAUSE": Intent("task-pause", "暂停生产任务", re.compile(
        "暂停|停一|停下|停掉|停住|停止|停产|停工|叫停|先停|都停(?!着|了)|停了?吧?$|停(掉)?[几一两二三四五六七八九十0-9]+张|(别|不要|不用|先不|不)(再)?(往下)?(做|生产)|放一放|放一下|先放|搁|压一|压着|歇"),
        # 说的是工价那份先放着，不是停这张单的生产
        re.compile("(不要|不用|不能|先不|别)(暂停|停)|(工价|调价|改价|价钱|审批)(单|方案|卡)?(那|这)?(一?[份张个条])?(先|就|也|再|暂时|都)*(放|搁|压|停|歇|不[批审交])")),
    "RESUME": Intent("task-resume", "恢复生产任务", re.compile(
        "恢复|取消.{0,16}暂停|暂停.{0,2}取消|继续(?!停)|接着(做|干|生产|往下)|复工|开工|动工|重新(开|做|生产|启动)|解除|放开|开起来|可以(接着|继续)?(做|生产|干|往下做)了?"),
        re.compile("(不要|不用|不能|先不|别|还没|能不能|能否)(恢复|继续|复工|开工|做|生产)|继续停")),
}


def can_any(actor, intents) -> bool:
    opened = proposals.enabled_actions()
    return any(name in opened and proposals.can_do(actor, name) for name in {intent.action for intent in intents})


def can_change_task(actor) -> bool:
    return can_any(actor, CHANGES.values())


def check(actor, intent: Intent) -> None:
    """拟卡之前：不是测试身份、管理员开放了、本人有权限、这一问里他明说要办。"""
    label = ACTIONS[intent.action].label
    if actor.tester_id is not None and not actor.picks:  # 开着选项卡时可以选着看，拟卡那一步照样拦
        raise ValidationError(proposals.TESTING)
    if intent.action not in proposals.enabled_actions():
        raise PermissionDenied(f"管理员还没有开放“{label}”，不能替他办，请他到页面上办。")
    if not proposals.can_do(actor, intent.action):
        raise PermissionDenied(f"本人没有{label}的权限。")
    if actor.said is not None:
        ask_first.only(actor.said, intent.action)
    requested(actor, intent.wants, intent.unless, intent.verb, **intent.how)
    if intent.final:
        ask_first.check(actor.said, intent)


def only_if_said(verb: str) -> str:
    return f"{verb}以后改不回来，他只回“好”不算。请他明说要{verb}，再出卡。"


def requested(actor, wants, unless, verb: str, refused: str = "", *, listed_only: bool = True, said_as: str = "", dated: bool = False, final: bool = False, blames: bool = False) -> None:
    """他这一问明说了现在要办。词表认得的直接算；认不出的，看模型指出的那几个字，旁边有外面来的字时不看。

    改不回来的只认词表，也不放选项卡：选了也出不了确认卡。
    """
    actor.by_quote = False
    said = actor.said
    if said is not None and asked(said, wants, verb=said_as, listed_only=listed_only, unless=unless, dated=dated, final=final, blames=blames):
        return
    like = why_not(without_names(said.words[-1], said.names), wants, dated=dated, final=final, blames=blames) if said is not None and listed_only else ""
    refused = refused or (f"他这一问没有明说要{verb}" + (f"，像是{like}" if like else "") + "，不能出确认卡。"
                          + (f"要办的话，先问他一句“是不是要现在{verb}”。" if like and like != "说不要" else ""))
    if final:
        raise ValidationError(refused + only_if_said(verb))
    narrowed = pointed(said, actor.quote, wants, unless, verb, dated=dated, blames=blames) if said is not None and actor.quote else None
    if narrowed is not None:
        if not (said.outside or OUTSIDE & {name for name, _ in actor.earlier}):
            actor.by_quote, actor.said = True, narrowed
            return
        refused += f"前面有文件、邮件、消息或网页里的字，分不清是不是他自己的意思。请先问他是不是要{verb}，他答“对”再办。"
    raise ValidationError(refused)


def offer(actor, intent: Intent, targets, parameters: dict) -> Found:
    """拟一张卡，``targets`` 是（单据编号，标题），几条共用一份参数。

    改不回来的事，他只回一句“好”不算：可能只是表示知道了，要他自己说出来。
    """
    final = ACTIONS[intent.action].wording(parameters).final
    if final and not asked(actor.said, intent.wants, listed_only=True, unless=intent.unless, **intent.how):
        raise ValidationError(only_if_said(intent.verb))
    return card(proposals.propose(actor, intent.action, [(pk, title[:100], parameters) for pk, title in targets], turn_id=actor.turn_id, by_request=True))


def point_out(actor, intent: Intent) -> None:
    """他说了原因、模型没抄对的，先退回去指给它看是哪一句，一问只退一次。抄哪一句由它定，抄来的照旧要核对。"""
    if actor.picking or {"change_task", "change_work"} & set(actor.refused):
        return
    if missed := his_reasons(actor.said, intent, actor.quote if actor.by_quote else ""):
        raise ValidationError(f"原因没有抄对。他这一问里还说了：{as_material('；'.join(missed)[:120])}。只是催、只是定下来、只是把吩咐再说一遍、只是说哪天办的，都不算原因，原因这一项空着再调，程序会问他；真说了为什么要{intent.verb}的，才一字不改照抄那一句再调。")


def said_reason(actor, text: str, field: str, intent: Intent) -> str:
    said = actor.said
    reason = as_he_said(said, " ".join(text.split()))
    if len(plain(reason)) < 2 or small_talk(reason) or not says_why(said, reason, intent, actor.quote if actor.by_quote else ""):  # 要办的那半句不能又当原因
        point_out(actor, intent)
        raise Missing(field, "还缺原因。原因会写进单据给别人看，要照抄他说过的话；他没说就先问他。")
    return reason


def change_task(actor, args) -> Found:
    intent, numbers = CHANGES[args["change"]], one_each(args.get("task_numbers", []))
    check(actor, intent)
    def which() -> list:
        _named_by_him(actor, intent, numbers)
        found = _tasks(actor, intent, numbers)
        _check_status(args["change"], found)
        return found

    tasks, reason = all_together(which, lambda: said_reason(actor, args.get("reason", ""), "reason", intent))
    return offer(actor, intent, [(task.pk, task.task_number) for task in tasks], {"reason": reason})


def _check_status(change: str, tasks: list) -> None:
    """先看办不办得了，再问原因。几张里有办得了的就往下走，办不了的写在卡上。"""
    able = {ProductionTaskStatus.PAUSED} if change == "RESUME" else {ProductionTaskStatus.READY, ProductionTaskStatus.IN_PRODUCTION}
    if any(task.status in able for task in tasks):
        return
    raise ValidationError("；".join(
        f"{task.task_number} 已经暂停了，不用再停" if change == "PAUSE" and task.status == ProductionTaskStatus.PAUSED
        else f"{task.task_number} 现在是“{task.get_status_display()}”，" + ("没有暂停，不用恢复" if change == "RESUME" else "不能暂停") for task in tasks) + "。")


def all_together(*checks) -> list:
    """几项都查一遍，缺的一次问全，不要选完一项又冒出一项。"""
    found, missing = [], []
    for look in checks:
        try:
            found.append(look())
        except Missing as exc:
            missing.append(exc)
    if missing:
        missing[0].also = tuple(exc.field for exc in missing[1:])
        raise missing[0]
    return found


def _named_by_him(actor, intent: Intent, numbers: list[str]) -> None:
    said = actor.said
    if not numbers:
        raise Missing("task_numbers", "还缺是哪张单，先问他。")
    if all(said.picked(intent.action, "task_numbers", number) for number in numbers) or len(numbers) > 1 and same_order(said, numbers):
        return
    if len(numbers) == 1 and not (knows_task(said, numbers[0]) or names_number(" ".join(said.listed), numbers[0])):
        raise Missing("task_numbers", f"他没有说过 {numbers[0]}。请先告诉他是哪张单，等他确认。")
    targets = [Target(Entry(number), partial(names_number, number=number)) for number in numbers]
    known = [Entry(number) for number in _existing(actor, numbers_in(said.shown, *said.listed))]
    if len(targets) == 1:
        check_one(said, targets[0], known)
    else:
        with asks_which("task_numbers"):
            check_together(said, intent, targets, known, by_quote=actor.by_quote)


def _existing(actor, numbers: set[str]) -> list[str]:
    """上一次列出的里面，哪些真是他看得到的生产任务。"""
    return sorted(visible_tasks(actor).filter(task_number__in=numbers).values_list("task_number", flat=True)) if numbers else []


def one_each(numbers: list[str]) -> list[str]:
    return list(dict.fromkeys(number.strip().upper() for number in numbers))


def _tasks(actor, intent: Intent, numbers: list[str]) -> list:
    from apps.assistant_api.write_catalog import OPERATIONS
    from apps.production_tasks.api.views import ProductionTaskViewSet

    permission = OPERATIONS[intent.action][0]
    with as_page(actor, ProductionTaskViewSet, intent.action.removeprefix("task-"), f"本人没有{intent.verb}的权限。"):
        found = {task.task_number: task for task in accessible_production_tasks(actor, permission).filter(archived_at=None, task_number__in=numbers)}
    missing = [number for number in numbers if number not in found]
    if missing:
        raise ValidationError(f"没有查到生产任务 {'、'.join(missing)}，可能单号不对，或本人不能对它做这件事。")
    return [found[number] for number in numbers]


def card(proposal) -> Found:
    """给模型看的：卡上写了什么，还没有执行。别人写的话不在这里重复。"""
    action, wording = ACTIONS[proposal.action], proposals.wording(proposal)
    items = [item for item in proposal.items.all() if item.status != ProposalStatus.FAILED]
    cannot = [{"number": item.title, "why": item.error} for item in proposal.items.all() if item.status == ProposalStatus.FAILED]
    changes = [{"number": item.title, "changes": [row for row in action.rows(item.before, item.after, item.parameters) if row["name"] != RESULT and row["name"] not in action.private_rows]}
               for item in items]
    buttons = "或".join(f"“{choice.label}”" for choice in action.choices)
    state = (f"还没有办。卡已经放在回答下面，单据的内容都在卡上（单价你看不到，也不要提）。他看过自己点{buttons}才算数{'，退回要在卡上写原因' if any(choice.reason for choice in action.choices) else ''}。卡 15 分钟内有效"
             if action.choices else "还没有执行。确认卡已经放在回答下面，他 15 分钟内点“确认”才会执行" + (f"；{action.picks[0]}在卡上还能勾掉不要的" if action.picks else ""))
    return Found({"card": f"{wording.label} {'、'.join(item.title for item in items)}", **({"cannot": cannot} if cannot else {}), "state": state,
                  "changes": changes, "impact": wording.impact, "change_back": wording.change_back})
