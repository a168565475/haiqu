"""拟确认卡的工具。模型只说办什么、哪张单、照抄他说的原因；编号由程序按本人权限查，执行要他自己点。"""
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.production_tasks.selectors import accessible_production_tasks

from . import proposals
from .actions import ACTIONS
from .memory import plain
from .pages import as_page
from .spoken import asked, knows_task
from .tool_queries import Found

CHANGES = {"PAUSE": "task-pause", "RESUME": "task-resume"}


def can_change_task(actor) -> bool:
    opened = proposals.enabled_actions()
    return any(name in opened and proposals.can_do(actor, name) for name in CHANGES.values())


def _check(actor, name: str) -> None:
    """拟卡之前：不是测试身份、管理员开放了、本人有权限、这一问里他明说要办。"""
    action = ACTIONS[name]
    if actor.tester_id is not None:
        raise ValidationError(proposals.TESTING)
    if name not in proposals.enabled_actions():
        raise PermissionDenied(f"管理员还没有开放“{action.label}”，不能替他办，请他到页面上办。")
    if not proposals.can_do(actor, name):
        raise PermissionDenied(f"本人没有{action.label}的权限。")
    if actor.said is None or not asked(actor.said, action.wants, listed_only=True):
        raise ValidationError(f"他这一问没有要{action.label}，不能出确认卡。")


def _reason(actor, text: str) -> str:
    reason = " ".join(text.split())
    if len(plain(reason)) < 2 or not actor.said.has(reason):
        raise ValidationError("还缺原因。原因会写进单据给别人看，要照抄他说过的话；他没说就先问他。")
    return reason


def change_task(actor, args) -> Found:
    name = CHANGES[args["change"]]
    _check(actor, name)
    action, number = ACTIONS[name], args["task_number"].strip().upper()
    if not knows_task(actor.said, number):
        raise ValidationError(f"他没有说过 {number}。请先告诉他是哪张单，等他确认。")
    reason = _reason(actor, args.get("reason", ""))
    with as_page(actor, action.page(), action.page_action, f"本人没有{action.label}的权限。"):
        task = accessible_production_tasks(actor, action.permission).filter(archived_at=None, task_number=number).first()
    if task is None:
        raise ValidationError(f"没有查到生产任务 {number}，可能单号不对，或本人不能对它做这件事。")
    return card(proposals.propose(actor, name, [(task.pk, task.task_number, {"reason": reason})], turn_id=actor.turn_id))


def card(proposal) -> Found:
    """给模型看的：卡上写了什么，还没有执行。"""
    action, items = ACTIONS[proposal.action], list(proposal.items.all())
    return Found({
        "card": f"{action.label} {'、'.join(item.title for item in items)}", "state": "还没有执行。确认卡已经放在回答下面，他 15 分钟内点“确认”才会执行",
        "changes": [{"number": item.title, "changes": action.rows(item.before, item.after, item.parameters)} for item in items],
        "impact": action.impact, "change_back": action.change_back})
