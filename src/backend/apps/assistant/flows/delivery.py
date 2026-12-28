"""下周交期检查：超期没做完的，加上到下周日要交的，每张单看进度、料、外发，写明赶不赶得上。

判断由程序按查到的事实下，模型只负责讲清楚。交期风险的算法和“交期风险”查询是同一份。
"""
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.production_tasks.dashboard import source_permissions
from apps.production_tasks.models import ProductionTaskStatus

from .. import tool_queries as queries
from ..pages import task_path, visible_tasks
from . import materials, outsourcing
from .base import MOST_ADVICE, Advice, Check, Flow, amount, closed_note, is_open, short

PAUSED, LATE, BEHIND, UNPLANNED, MATERIAL, OUTSIDE, WAITING, PARTLY, FINE = (
    "暂停中", "已超期", "赶不上", "还没排够产", "料没齐", "外发超期没回", "料还在路上", "能查的部分没看出问题", "暂时没看出问题")
ORDER = (LATE, BEHIND, UNPLANNED, MATERIAL, OUTSIDE, PAUSED, WAITING, PARTLY, FINE)
URGENT = {materials.LATE, materials.BUY_NOW, materials.NO_DATE}
MOST_MATERIAL_ADVICE = 2  # 料的事一张单最多提两条，要细看就跑“缺料跟催”
MOST_DAYS = 60  # 交期风险最多往后看这么多天


def _window(args, today: date) -> tuple[date | None, date]:
    """没说日期：超期没做完的都算，到下周日为止。只说了截止哪天，超期的也算。"""
    start = date.fromisoformat(args["due_from"]) if args.get("due_from") else None
    end = date.fromisoformat(args["due_to"]) if args.get("due_to") else (start or today) + timedelta(days=13 - (start or today).weekday())
    return start, min(end, today + timedelta(days=MOST_DAYS))


def _tasks(actor, args, start, end, today) -> list:
    due = Q(delivery_date__lte=end) | Q(delivery_batches__delivery_date__range=(start or today, end))
    if start:
        due = Q(delivery_date__range=(start, end)) | Q(delivery_batches__delivery_date__range=(start, end))
    tasks = visible_tasks(actor).exclude(status__in=queries.CLOSED).filter(due)
    numbers = queries._numbers(args)
    rows = tasks.model.objects.filter(pk__in=tasks.order_by().values("pk")).select_related("planner").prefetch_related("products").order_by("delivery_date", "task_number")
    return [task for task in rows if queries._number_matches(numbers, task.task_number)]


def _risks(actor, days: int) -> tuple[dict[str, dict] | None, tuple[str, ...]]:
    if not is_open(actor, "delivery_risks"):
        return None, (closed_note("delivery_risks"),)
    data, notes = queries._section(actor, "delivery-risks", {"days": max(days, 0)})
    if (data or {}).get("items") is None:
        return None, notes or ("交期风险暂时判断不了。",)
    found: dict[str, dict] = {}
    for row in data["items"]:
        found.setdefault(row["task_number"], row)  # 分批交的，取最早的一批
    return found, notes


def _verdict(task, risk, lines, orders, today: date, *, partly: bool) -> str:
    """``partly``：有一部分他看不了或没开放，没有查。这时不能写成没有问题。"""
    if task.status == ProductionTaskStatus.PAUSED:
        return PAUSED
    if task.delivery_date and task.delivery_date < today:
        return LATE
    if risk is not None:
        return UNPLANNED if any(item["stage"] == "排产" for item in risk.get("bottlenecks") or []) else BEHIND
    if any(line["state"] in URGENT or (task.delivery_date and (line.get("due_date") or "") >= str(task.delivery_date)) for line in lines):
        return MATERIAL
    if orders:
        return OUTSIDE
    if partly:
        return PARTLY
    return WAITING if lines else FINE


def _missing(risk) -> str:
    return "；".join(f"{item['stage']}还差 {amount(item['missing'], item['unit'])}" for item in (risk or {}).get("bottlenecks") or [])


def _advise(task, verdict: str, risk, lines, orders, today: date) -> list[Advice]:
    if verdict == PAUSED:
        return []
    found, planner = [], str(task.planner_id or "")
    if verdict == UNPLANNED:
        found.append(Advice(f"把 {task.task_number} 的产排上：{short(task.delivery_date)} 交，{_missing(risk)}", task.task_number, planner))
    elif verdict in (LATE, BEHIND):
        late = f"已超期 {(today - task.delivery_date).days} 天" if verdict == LATE else f"{short(task.delivery_date)} 交"
        found.append(Advice(f"核对 {task.task_number} 哪天能交：{late}{'，' + _missing(risk) if _missing(risk) else ''}", task.task_number, planner))
    found += materials.advise({task.task_number: [line for line in lines if line["state"] in URGENT]})[:MOST_MATERIAL_ADVICE]
    return found + [outsourcing.advise(order, row, person) for order, row, person in orders]


def check(actor, args) -> Check:
    today = timezone.localdate()
    start, end = _window(args, today)
    tasks = _tasks(actor, args, start, end, today)
    warnings = queries.missing_tasks(args, [task.task_number for task in tasks], visible_tasks(actor), "不在这次看的日期里。")
    span = f"{start} 到 {end} 要交的" if start else f"到 {end} 要交的，加上超期没做完的"
    if not tasks:
        return Check(f"{span}，一张都没有", [], warnings=warnings)
    granted, _ = source_permissions(actor)
    risks, notes = _risks(actor, (end - today).days)
    numbers = {"task_numbers": [task.task_number for task in tasks]}
    lines, records, orders, partly = {}, [], {}, risks is None
    if queries.can_read_purchases(actor):
        found = materials.gaps(actor, numbers)
        lines, records = found.tasks, found.records
        if found.skipped:
            warnings.append(closed_note(*found.skipped))
            partly = True
    else:
        warnings.append("他看不了采购，料齐不齐没有查。")
        partly = True
    if granted["outsourcing"] and not is_open(actor, "outsourcing_status"):
        warnings.append(closed_note("outsourcing_status"))
        partly = True
    elif granted["outsourcing"]:
        more = queries._outsourcing_list(actor)
        for order, row, person in outsourcing.overdue(actor, numbers):
            orders.setdefault(row["task_number"], []).append((order, row, person))
            records.append(queries.outside_record(order, more))
    else:
        warnings.append("他看不了外发，外发回没回没有查。")
        partly = True
    rows, advice = [], []
    for task in tasks:
        number, risk = task.task_number, (risks or {}).get(task.task_number)
        mine, out = lines.get(number, []), orders.get(number, [])
        verdict = _verdict(task, risk, mine, out, today, partly=partly)
        rows.append({
            "task_number": number, "products": [_product(line) for line in task.products.all()], "delivery_date": task.delivery_date,
            "days_left": (task.delivery_date - today).days if task.delivery_date else None, "verdict": verdict,
            "completed": amount(risk["completed"], risk["unit"]) if risk else None, "why": _missing(risk) or None,
            **{key: value for key, value in materials.listed(number, mine, len(tasks)).items() if key != "task_number"}, "outside_overdue": [f"{row['craft']} {'、'.join(row['factories'])} 还差 {outsourcing.left(row)}，晚 {row['overdue_days']} 天" for _, row, _ in out]})
        advice.append(((ORDER.index(verdict), task.delivery_date or date.max), _advise(task, verdict, risk, mine, out, today)))
    rows.sort(key=lambda row: (ORDER.index(row["verdict"]), row["delivery_date"] or date.max))
    verdicts = [row["verdict"] for row in rows]
    counted = "，".join(f"{verdict} {verdicts.count(verdict)} 张" for verdict in ORDER if verdict in verdicts)
    return Check(f"{span}，一共 {len(rows)} 张：{counted}", rows, [item for _, items in sorted(advice, key=lambda pair: pair[0]) for item in items][:MOST_ADVICE], {}, [*dict.fromkeys([*notes, *warnings])],
                 {task.task_number: task_path(task.pk) for task in tasks}, records)


def _product(line) -> str:
    return " ".join(filter(None, (line.product_name_snapshot, line.color_name_snapshot, amount(line.quantity, ""))))


DELIVERY = Flow("下周交期检查", "把快要交货的单整批过一遍、看有没有赶不上的（“下周要交的单过一遍”“这周交货的盘一下”）",
                "看的是超期没做完的和到下周日要交的单，再往后要交的不算", lambda actor, granted: granted["tasks"], ("find_tasks",), check)
