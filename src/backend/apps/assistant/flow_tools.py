"""跑一个流程：先按本人权限查齐，再把能派的活放进一张默认不勾的确认卡。流程本身只查不改，见 ``flows``。"""
from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.production_tasks.dashboard import source_permissions
from apps.workflow.factory_access import assignees

from . import proposals
from .action_tools import card
from .actor import read_only
from .flows import FLOWS, Check, open_flows
from .flows.base import closed_note
from .forms import ADD
from .models import DraftForm
from .pages import list_entry
from .tool_queries import MAX_ROWS, Found
from .work_tools import ASSIGN, can_assign

LAST_CALL = time(17)  # 过了这个点，今天就来不及办了，截止时间写明天
DAY_END = time(18)
CRITERIA = "问清楚哪天能好，写进结果里提交"
HOW = ("先照 summary 说有几张、几笔，照抄，不要自己数；再从最急的说起，每张单说清楚缺什么、晚了几天、找哪家。advice 是程序给的建议，挑要紧的说，不要说已经办了。"
       "warnings 里写着他看不了、没有查的，要告诉他。")


def can_run(actor, granted) -> bool:
    return bool(open_flows(actor, granted))


def describe() -> str:
    return "；".join(f"{flow.name}：{flow.when}" for flow in FLOWS.values())


def _due(now: datetime) -> datetime:
    day = now.date() + timedelta(days=now.time() >= LAST_CALL)
    return timezone.make_aware(datetime.combine(day, DAY_END))


def _to_assign(actor, check: Check) -> list[tuple]:
    """能派的活：（没有现成单据，标题，参数）。开单的人不在他能派的名单里就不派，留给他自己看着办。"""
    if actor.tester_id is not None or "assign_work" in actor.disabled or not can_assign(actor):  # 后台任务里不给派活的工具，也就不出卡
        return []
    people = {str(pk) for pk in assignees(actor).filter(pk__in={item.assignee_id for item in check.advice if item.assignee_id}).values_list("pk", flat=True)}
    due = _due(timezone.localtime()).isoformat()
    return [(None, item.text[:100], {"title": item.text[:250], "assignee_id": item.assignee_id, "criteria": CRITERIA, "due_at": due,
                                     **({"task_number": item.task_number} if item.task_number else {})})
            for item in check.advice if item.assignee_id in people][:proposals.MOST]


def run_flow(actor, args) -> Found:
    with read_only():
        granted, _ = source_permissions(actor)
        flow = FLOWS[args["flow"]]
        if not flow.allowed(actor, granted):
            raise PermissionDenied(f"他没有查“{flow.name}”要看的内容的权限。")
        if not flow.is_open(actor):
            raise ValidationError(f"“{flow.name}”现在跑不了：{closed_note(*flow.needs)}")
        check = flow.check(actor, args)
        targets = _to_assign(actor, check)
        buys = any(item.buy for item in check.advice) and has_permission(actor, ADD[DraftForm.PURCHASE])  # 自己能开采购单的人才给入口
        entry = list_entry(actor, "采购需求") if buys else None
    data = {"summary": check.summary, **check.extra, "rows": check.rows[:MAX_ROWS], "advice": [item.text for item in check.advice], "how": HOW}
    if targets:
        try:
            offered = card(proposals.propose(actor, ASSIGN.action, targets, turn_id=actor.turn_id)).data
        except APIException:  # 现在派不了也不影响把查到的告诉他
            pass
        else:
            data |= {"card": offered["card"], "state": f"回答下面放了一张派工作的卡，一共 {len(targets)} 条，都没有勾。他勾了要派的，15 分钟内点“确认”才会派出去"}
    action = {"title": entry[0], "path": entry[1], "now": False} if entry else None
    if entry:
        data["button"] = f"回答下面放了“{entry[0]}”的按钮，要买的料他到那里开单"
    return Found(data, total=len(check.rows), truncated=len(check.rows) > MAX_ROWS, warnings=tuple(check.warnings), links=check.links, records=tuple(check.records), action=action)
