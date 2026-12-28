"""派给我的活：员工问厂长交代给自己的那几件，做到哪了、交上去看过没有、退回来写了什么。

人人能查，只给负责人是他本人的，和“我的工作”页同一个范围。别人的活、厂长派给了谁，要用 ``work_tools.factory_work``，只有能派活的人有。
"""
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.workflow.factory_access import personal_work
from apps.workflow.factory_selectors import OPEN, present

from .pages import work_path
from .prompts import as_material
from .records import Record
from .tool_queries import Found

MOST = 20
RECENT = timedelta(days=30)  # 没点名要做完的，太久以前验收的不列
WORDS = {"PENDING": "还没接单", "IN_PROGRESS": "进行中", "BLOCKED": "报了阻碍，等厂长处理", "SUBMITTED": "已经交上去，在等验收", "COMPLETED": "验收通过了"}
SENT_BACK = "退回来了，要重新交"
HOW = ("说哪几件、哪天要、现在到哪一步。问“看过没有”的，只照 status 说在等验收、通过了还是退回来了：系统不记厂长有没有打开看过，不要说他看过了，也不要说没看过。"
       "退回来的先说 sent_back 里写了什么、哪天前重交。接单、填进展、交结果要他自己在那件活的页面上办，你没有替他办。")


def can_ask(actor, granted) -> bool:
    return settings.FACTORY_WORK_ENABLED


def _sent_back(events: list[dict]) -> dict | None:
    """最后一次退回，后面还没重新交的。"""
    last = next((event for event in reversed(events) if event["action"] in ("return", "submit")), None)
    return {"at": last["at"], "note": as_material(last["note"])} if last and last["action"] == "return" else None


def _row(work, viewer) -> dict:
    item = present(work, viewer=viewer, detail=True)
    state, events = item["status"], item["events"]
    back = _sent_back(events) if state in OPEN else None
    asked = next((event for event in reversed(events) if event["action"] in ("ask", "progress", "blocked", "submit")), None)
    return {key: value for key, value in {
        "title": as_material(item["title"]), "details": as_material(item["description"]) if item["description"] else None, "from": item["manager"],
        "task_number": item["task_number"], "due_at": item["due_at"], "overdue": item["overdue"], "status": SENT_BACK if back else WORDS[state], "criteria": as_material(item["criteria"]),
        "my_result": as_material(item["result"]) if item["result"] else None, "my_blocker": as_material(item["blocker"]) if item["blocker"] else None,
        "sent_back": back, "asked": as_material(asked["note"]) if asked and asked["action"] == "ask" else None}.items() if value not in (None, "")}


def my_work(actor, args) -> Found:
    status, done, handed = args.get("status", ""), Q(task__status="COMPLETED"), Q(submitted_at__isnull=False)
    rows = personal_work(actor).filter(task__assignee_employee=actor.employee).select_related("task__created_by_employee", "task__assignee_employee", "production_task").order_by("task__due_at", "pk")
    rows = rows.filter({"OPEN": ~done & ~handed, "SUBMITTED": ~done & handed, "COMPLETED": done}.get(status, ~done | Q(task__completed_at__gte=timezone.now() - RECENT)))
    found = list(rows[:MOST])
    total = rows.count() if len(found) == MOST else len(found)
    return Found({"work": [_row(work, actor.employee) for work in found], "how": HOW}, total=total, truncated=total > len(found),
                 records=tuple(Record("工作", work_path(work.pk), what=work.task.title) for work in found))
