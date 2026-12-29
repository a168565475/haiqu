"""查谁报了多少工：已经提交的，和员工打卡时自己报、还等着主管核实的。

看得到哪些车间，和报工记录页一样。单价、工钱不取，也不给模型。
"""
from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .tool_queries import Found, _page

VIEW = "workshop_reporting.view_workreport"
MOST_DAYS = 62


def _days(args) -> tuple[date, date]:
    today = timezone.localdate()
    given = [date.fromisoformat(args[key]) for key in ("date_from", "date_to") if args.get(key)]
    first, last = (min(given), max(given)) if given else (today, today)
    if args.get("date_from") and not args.get("date_to"):
        last = max(first, today)  # “从 1 号起”就是到今天
    if (last - first).days > MOST_DAYS:
        raise ValidationError(f"一次最多查 {MOST_DAYS} 天，请把日子缩短。")
    return first, last


def find_reports(actor, args) -> Found:
    from apps.workshop_reporting import punch_reports as punch
    from apps.workshop_reporting.models import WorkReportLine
    from apps.workshop_reporting.selectors import accessible_work_reports

    first, last = _days(args)
    who, number = args.get("employee", "").strip(), args.get("task_number", "").strip().upper()
    lines = WorkReportLine.objects.filter(report__in=accessible_work_reports(actor, permission=VIEW), report__production_date__range=(first, last))
    waiting = punch.visible_pending(actor).filter(confirmed_at=None, work_date__range=(first, last))
    if who:
        lines = lines.filter(Q(employee_name_snapshot__icontains=who) | Q(workshop_employee__display_name__icontains=who))
        waiting = waiting.filter(employee__display_name__icontains=who)
    if number:
        lines = lines.filter(report__task_number_snapshot=number)
        waiting = waiting.filter(**{punch.TASK_NUMBER: number})
    found = defaultdict(lambda: {"submitted": 0, "waiting": 0})
    for row in lines.values_list("employee_name_snapshot", "report__production_date", "report__task_number_snapshot", "operation_name_snapshot", "display_name_snapshot", "unit_name_snapshot", "quantity"):
        found[row[:6]]["submitted"] += int(row[6])
    for row in punch.pending_details(waiting):
        entry = found[row.employee.display_name, row.work_date, row.current_task_number, row.operation_name, row.display_name, row.unit]
        entry["waiting"] += row.quantity
        if row.reported_quantity is not None:
            entry["reported_by_worker"] = entry.get("reported_by_worker", 0) + row.reported_quantity
    rows = [{"employee": name, "date": day.isoformat(), "task_number": task, "operation": step, "part": part, "unit": unit, **counts}
            for (name, day, task, step, part, unit), counts in sorted(found.items(), key=lambda item: (item[0][0], -item[0][1].toordinal(), *item[0][2:]))]
    notes = []
    if not rows:
        notes.append(f"{first}{'' if first == last else f' 到 {last}'} 没有查到{f'“{who}”' if who else ''}{f' {number} ' if number else ''}的报工。可能还没报，也可能名字、单号不对，或者不是本人看得到的车间，不能据此说他没干活。")
    if any(row["waiting"] for row in rows):
        notes.append("waiting 是员工打卡时自己报的，主管还没核实，没算进工资；数不对的，主管核实时可以改。")
    if any("reported_by_worker" in row for row in rows):
        notes.append("reported_by_worker 是员工原来报的，waiting 是主管改过的数。")
    if len({row["employee"] for row in rows}) > 1 and who:
        notes.append("名字对上了几个人，分开说，不要加在一起。")
    return _page(rows, warnings=notes, date_from=first.isoformat(), date_to=last.isoformat(), totals=_totals(rows))


MOST_TOTALS = 60


def _totals(rows: list[dict]) -> list[dict]:
    """每个人每道工序一共报了多少。不同的工序、单位不能加在一起。"""
    sums = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        total = sums[row["employee"], row["operation"], row["unit"]]
        total[0], total[1], total[2] = total[0] + row["submitted"], total[1] + row["waiting"], total[2] + 1
    return [{"employee": name, "operation": step, "unit": unit, "submitted": done, "waiting": wait} for (name, step, unit), (done, wait, _) in sums.items()][:MOST_TOTALS] if any(
        count > 1 for *_, count in sums.values()) else []
