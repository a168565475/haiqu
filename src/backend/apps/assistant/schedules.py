"""每日简报和定时：到点在 ERP 里报一次。内容全由程序按现有查询写，不问模型，所以不花钱、数也不会错；只查不改。

和上次一样的不逐条重复，只说新的、变了的、没有了的。到点怎么跑在 ``schedule_runner.py``。
"""
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.production_tasks.dashboard import source_permissions

from . import todos
from . import tool_queries as queries
from .actor import read_only
from .flows import FLOWS, open_flows
from .flows.base import Check, closed_note
from .models import Schedule, ScheduleKind
from .pages import Missing
from .records import mentions
from .tool_queries import Found

LABELS = {kind.value: kind.label for kind in ScheduleKind}  # 三个固定检查的名字和 FLOWS 里的一样
DAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
TESTING = "现在是管理员在用这位员工的身份测试，不能替他定时。"
MOST_LISTED = 8  # 一类里最多点名几张单
MOST_ADVICE = 3
BRIEF_SECONDS = 60.0


@dataclass
class Report:
    text: str
    headline: str  # 通知里的一句话
    seen: dict  # 这次说了什么，下次用来比
    links: dict[str, str] = field(default_factory=dict)


# ── 什么时候 ──


def next_time(at: time, weekdays: list[int], now: datetime) -> datetime:
    """下一次是什么时候，中国时间。``weekdays`` 空着是每天，1 是周一。"""
    day = timezone.localdate(now)
    for ahead in range(8):
        moment = timezone.make_aware(datetime.combine(day + timedelta(days=ahead), at))
        if moment > now and (not weekdays or moment.isoweekday() in weekdays):
            return moment
    raise ValueError("星期写得不对")


def when(row: Schedule) -> str:
    return f"每{'、'.join(DAYS[day - 1] for day in row.weekdays) if row.weekdays else '天'} {row.at:%H:%M}"


# ── 写内容 ──


def barred(actor, what: str) -> str:
    """现在跑不了的原因；跑得了就是空的。"""
    from .tools import _can_look

    granted, _ = source_permissions(actor)
    if what == ScheduleKind.BRIEF:
        return "" if _can_look(actor, granted) else "你在 ERP 里没有能查的内容"
    flow = FLOWS[LABELS[what]]
    if not flow.allowed(actor, granted):
        return f"你没有权限看“{flow.name}”要用的内容"
    return "" if flow.is_open(actor) else closed_note(*flow.needs)


def _marks(name: str, check: Check) -> dict[str, str]:
    """每张单现在什么样。天数会天天变，不算进来，不然每天都是“有变化”。"""
    if name == "外发超期处理":
        return {" ".join(filter(None, (order["task_number"], order["craft"]))): f"还差 {order['not_returned']}" for group in check.rows for order in group["orders"]}
    if name == "下周交期检查":
        return {row["task_number"]: "，".join(filter(None, (row["verdict"], row["counts"]))) for row in check.rows}
    return {row["task_number"]: row["counts"] for row in check.rows}


def _listed(marks: dict[str, str], keys) -> str:
    keys = list(keys)
    return "、".join(f"{key}（{marks[key]}）" for key in keys[:MOST_LISTED]) + (f" 等 {len(keys)} 张" if len(keys) > MOST_LISTED else "")


def _told(check: Check, now: dict[str, str], before: dict[str, str] | None, said: set[str]) -> str:
    """一个检查怎么说。``before`` 是上次的样子，第一次是 None；``said`` 是这份简报里已经说过的建议，不说第二遍。"""
    if not now and not before:
        return "\n\n".join([f"{check.summary}。", *check.warnings])
    new = [key for key in now if key not in (before or {})]
    changed = [key for key in now if before and key in before and before[key] != now[key]]
    gone = [key for key in before or {} if key not in now]
    if before is not None and not (new or changed or gone):
        return f"和上次一样，没有新情况。{check.summary}。"
    lines = [f"- 新的：{_listed(now, new)}"] if new else []
    if changed:
        lines.append("- 有变化：" + "、".join(f"{key}（原来{before[key]}，现在{now[key]}）" for key in changed[:MOST_LISTED]) + (f" 等 {len(changed)} 张" if len(changed) > MOST_LISTED else ""))
    if gone:
        lines.append(f"- 上次有、这次没有了：{'、'.join(gone[:MOST_LISTED])}" + (f" 等 {len(gone)} 张" if len(gone) > MOST_LISTED else ""))
    same = len(now) - len(new) - len(changed)
    if same:
        lines.append(f"- 和上次一样的还有 {same} 张")
    if before is None:
        lines = [f"- {key}：{state}" for key, state in list(now.items())[:MOST_LISTED]] + ([f"- 还有 {len(now) - MOST_LISTED} 张没列"] if len(now) > MOST_LISTED else [])
    fresh = {key.split(" ")[0] for key in (*new, *changed)}
    advice = [item.text for item in check.advice if item.text not in said and (not item.task_number or item.task_number in fresh)][:MOST_ADVICE]
    said.update(advice)
    return "\n\n".join(filter(None, [f"{check.summary}。", "\n".join(lines), "建议：\n" + "\n".join(f"- {text}" for text in advice) if advice else "", *check.warnings]))


def _flow(actor, name: str, before: dict | None, said: set[str]) -> tuple[str, str, dict, dict]:
    """（怎么说，通知里的半句，这次的样子，单号地址）"""
    check = FLOWS[name].check(actor, {})
    now = _marks(name, check)
    new = sum(key not in before for key in now) if before is not None else 0
    return _told(check, now, before, said), f"{name} {len(now)} 张" + (f"（新的 {new} 张）" if new else ""), now, check.links


def _overview(actor) -> str:
    data = queries.production_overview(actor, {}).data or {}
    counts = [f"{label} {data[key]} 张" for key, label in (("in_production", "在产"), ("due_today", "今天到期"), ("overdue_tasks", "已超期"), ("delivery_risk_tasks", "有交期风险"))
              if isinstance(data.get(key), int)]
    return "，".join(counts)


def write(actor, what: str, seen: dict | None) -> Report:
    """``seen`` 是上次说过的，第一次是 None。"""
    with read_only(total_seconds=BRIEF_SECONDS):
        if what != ScheduleKind.BRIEF:
            name = LABELS[what]
            text, headline, now, links = _flow(actor, name, None if seen is None else seen.get(name, {}), set())
            return Report(text, headline, {name: now}, _used(text, links))
        granted, _ = source_permissions(actor)
        parts, headlines, now, links, said = [], [], {}, {}, set()
        if "my_todos" not in actor.disabled:
            groups, _, failed = todos.collect(actor)
            parts.append(f"**等着你办的**\n\n{todos.summary(groups)}。" + (f"这几类没有算出来：{'、'.join(failed)}。" if failed else ""))
            headlines.append(f"等着你办的 {sum(group['count'] for group in groups)} 件")
        if granted["tasks"] and "production_overview" not in actor.disabled and (counts := _overview(actor)):
            parts.append(f"**今天的生产**\n\n{counts}。")
        for name in open_flows(actor, granted):
            text, headline, now[name], found = _flow(actor, name, None if seen is None else seen.get(name), said)
            parts.append(f"**{name}**\n\n{text}")
            headlines.append(headline)
            links |= found
    if not parts:  # 待办和检查都被管理员关了
        parts, headlines = ["现在没有开放能报的内容，请找管理员。"], ["没有开放能报的内容"]
    text = "\n\n".join(parts)
    return Report(text, "；".join(headlines), now, _used(text, links))


def _used(text: str, links: dict[str, str]) -> dict[str, str]:
    return {number: path for number, path in links.items() if mentions(text, number)}


# ── 对话里 ──


def can_schedule(actor, granted) -> bool:
    from .tools import _can_look

    return _can_look(actor, granted)


def schedule(actor, args) -> Found:
    if actor.tester_id is not None and not (actor.picks and args["action"] == "SET"):
        raise ValidationError(TESTING)
    return {"SET": _set, "LIST": _list, "STOP": _stop}[args["action"]](actor, args)


def _set(actor, args) -> Found:
    for field in ("what", "time"):
        if not args.get(field):
            raise Missing(field, "要写明报什么（what）和几点（time）。")
    at = time.fromisoformat(args["time"])
    if at.minute not in (0, 30):
        raise Missing("time", "只能选整点或半点，问他要哪个。", "只能定在整点或半点。")
    with read_only():
        if why := barred(actor, args["what"]):
            raise ValidationError(f"{why}，定不了。")
    weekdays, now = sorted({DAYS.index(day) + 1 for day in args.get("days") or []}), timezone.now()
    weekdays = [] if len(weekdays) == 7 else weekdays
    if actor.tester_id is not None:
        raise ValidationError(TESTING)
    row, _ = Schedule.objects.update_or_create(employee=actor.employee, what=args["what"], active=True, defaults={
        "turn_id": actor.turn_id, "at": at, "weekdays": weekdays, "next_at": next_time(at, weekdays, now), "failing_since": None, "stopped_why": ""})
    flow = FLOWS.get(LABELS[row.what])
    return Found({"what": LABELS[row.what], "when": when(row), "next": timezone.localtime(row.next_at).strftime("%m-%d %H:%M"), **({"covers": flow.covers} if flow else {}),
                  "how": f"告诉他定好了：报什么{'（照 covers 讲明看的是哪些、哪些不算）' if flow else ''}、什么时候、下一次是哪天；到点在 ERP 里通知他。以前定过同一样的，已经改成这个时间"})


def _mine(actor):
    return Schedule.objects.filter(employee=actor.employee, active=True)


def _list(actor, args) -> Found:
    rows = [{"what": LABELS[row.what], "when": when(row)} for row in _mine(actor)]
    return Found(rows, total=len(rows))


def _stop(actor, args) -> Found:
    row = _mine(actor).filter(what=args.get("what", "")).first()
    if row is None or not stop(row):
        raise ValidationError(f"没有定过{LABELS.get(args.get('what', ''), '这个')}。要取消哪一样，填 what。")
    return Found({"stopped": LABELS[row.what]})


def stop(row: Schedule, why: str = "你取消了") -> bool:
    return bool(Schedule.objects.filter(pk=row.pk, active=True).update(active=False, stopped_why=why[:200], updated_at=timezone.now()))
