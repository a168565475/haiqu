"""拟确认卡的工具：共用的核对，和暂停、恢复生产任务。

模型只说办什么、哪张单、照抄他说的话；编号由程序按本人权限查，执行要他自己点。厂长的工作安排在 ``work_tools.py``。
"""
import re
from dataclasses import dataclass
from functools import partial

from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.production_tasks.selectors import accessible_production_tasks

from . import proposals
from .actions import ACTIONS, RESULT
from .batch import Entry, Target, check_one, check_together, names_number, numbers_in
from .memory import plain
from .models import ProposalStatus
from .pages import as_page, visible_tasks
from .spoken import asked, knows_task
from .tool_queries import Found


@dataclass(frozen=True)
class Intent:
    """他的话里要有 ``wants`` 的意思、没有 ``unless`` 的意思，才出 ``action`` 的卡。"""

    action: str
    verb: str
    wants: re.Pattern
    unless: re.Pattern | None = None


CHANGES = {
    "PAUSE": Intent("task-pause", "暂停生产任务", re.compile("暂停|停一下|停一停|停下来|先停|停掉|停产|停工|别做了|先别做"), re.compile("(不要|不用|不能|先不|别)(暂停|停)")),
    "RESUME": Intent("task-resume", "恢复生产任务", re.compile("恢复|继续做|继续生产|接着做|复工|重新开始"), re.compile("(不要|不用|不能|先不|别|还没)(恢复|继续|复工)")),
}


def can_any(actor, intents) -> bool:
    opened = proposals.enabled_actions()
    return any(name in opened and proposals.can_do(actor, name) for name in {intent.action for intent in intents})


def can_change_task(actor) -> bool:
    return can_any(actor, CHANGES.values())


def check(actor, intent: Intent) -> None:
    """拟卡之前：不是测试身份、管理员开放了、本人有权限、这一问里他明说要办。"""
    label = ACTIONS[intent.action].label
    if actor.tester_id is not None:
        raise ValidationError(proposals.TESTING)
    if intent.action not in proposals.enabled_actions():
        raise PermissionDenied(f"管理员还没有开放“{label}”，不能替他办，请他到页面上办。")
    if not proposals.can_do(actor, intent.action):
        raise PermissionDenied(f"本人没有{label}的权限。")
    if actor.said is None or not asked(actor.said, intent.wants, listed_only=True, unless=intent.unless):
        raise ValidationError(f"他这一问没有明说要{intent.verb}，不能出确认卡。")


def offer(actor, intent: Intent, targets, parameters: dict) -> Found:
    """拟一张卡，``targets`` 是（单据编号，标题），几条共用一份参数。

    改不回来的事，他只回一句“好”不算：可能只是表示知道了，要他自己说出来。
    """
    final = ACTIONS[intent.action].wording(parameters).final
    if final and not asked(actor.said, intent.wants, listed_only=True, unless=intent.unless, agreeing=False):
        raise ValidationError(f"{intent.verb}以后改不回来，他只回“好”不算。请他明说要{intent.verb}，再出卡。")
    return card(proposals.propose(actor, intent.action, [(pk, title[:100], parameters) for pk, title in targets], turn_id=actor.turn_id, by_request=True))


def said_reason(actor, text: str) -> str:
    reason = " ".join(text.split())
    if len(plain(reason)) < 2 or not actor.said.has(reason):
        raise ValidationError("还缺原因。原因会写进单据给别人看，要照抄他说过的话；他没说就先问他。")
    return reason


def change_task(actor, args) -> Found:
    intent, numbers = CHANGES[args["change"]], one_each(args["task_numbers"])
    check(actor, intent)
    said = actor.said
    if len(numbers) == 1 and not (knows_task(said, numbers[0]) or names_number(" ".join(said.listed), numbers[0])):
        raise ValidationError(f"他没有说过 {numbers[0]}。请先告诉他是哪张单，等他确认。")
    targets = [Target(Entry(number), partial(names_number, number=number)) for number in numbers]
    known = [Entry(number) for number in _existing(actor, numbers_in(said.shown, *said.listed))]
    if len(targets) == 1:
        check_one(said, targets[0], known)
    else:
        check_together(said, intent.wants, intent.unless, targets, known)
    reason = said_reason(actor, args.get("reason", ""))
    return offer(actor, intent, [(task.pk, task.task_number) for task in _tasks(actor, intent, numbers)], {"reason": reason})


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
    changes = [{"number": item.title, "changes": [row for row in action.rows(item.before, item.after, item.parameters) if row["name"] != RESULT]}
               for item in items]
    pricing = "单价由他在卡片上填，填完" if action.priced else ""
    return Found({"card": f"{wording.label} {'、'.join(item.title for item in items)}", **({"cannot": cannot} if cannot else {}), "state": f"还没有执行。确认卡已经放在回答下面，{pricing}他 15 分钟内点“确认”才会执行",
                  "changes": changes, "impact": wording.impact, "change_back": wording.change_back})
