"""外发超期处理：超期没回的外发，按加工厂归在一起，差多少、晚几天、该催谁。"""
from collections import Counter, defaultdict

from apps.outsourcing.models import TubeOutsourcingOrder

from .. import tool_queries as queries
from ..pages import task_path, visible_tasks
from .base import MOST_ADVICE, Advice, Check, Flow, amount, left_out, named, numbers_of


def left(row: dict) -> str:
    return "、".join(amount(item["quantity"], item["unit"]) for item in row["not_returned"] if item["quantity"]) or "数量还没登记"


def advise(order: dict, row: dict, person: str) -> Advice:
    return Advice(f"催{'、'.join(row['factories']) or '加工厂'}回货：{named(row['task_number'], row['craft'])}，还差 {left(row)}，已晚 {row['overdue_days']} 天", row["task_number"] or "", person)


def chase(found: list[tuple[dict, dict, str]]) -> list[Advice]:
    """同一家加工厂、同一个人开的合成一条，一个电话问完。"""
    groups = defaultdict(list)
    for order, row, person in found:
        groups["、".join(row["factories"]) or "加工厂", person].append((order, row, person))
    return [advise(*items[0]) if len(items) == 1 else Advice(
        f"催{factory}回货：{numbers_of(row['task_number'] for _, row, _ in items if row['task_number'])}，一共 {len(items)} 笔，最久的已晚 {max(row['overdue_days'] for _, row, _ in items)} 天",
        "", person) for (factory, person), items in groups.items()]


def overdue(actor, args) -> list[tuple[dict, dict, str]]:
    """超期没回的：（原始一行，给模型看的一行，开单人），晚得久的在前。交期检查也用它。"""
    found, _, _ = queries.outside(actor, {"task_numbers": args.get("task_numbers"), "factory": args.get("keyword", ""), "due": "OVERDUE"})
    openers = {str(pk): str(person) for pk, person in TubeOutsourcingOrder.objects.filter(
        pk__in=[order["id"] for order, _ in found]).values_list("pk", "created_by_employee_id")}
    return [(order, row, openers.get(order["id"], "")) for order, row in found]


def check(actor, args) -> Check:
    found = overdue(actor, args)
    warnings = queries.missing_tasks(args, [row["task_number"] for _, row, _ in found], visible_tasks(actor), "没有超期没回的外发。")
    counts = Counter(row["task_number"] for _, row, _ in found)
    paused = {number: f"{counts[number]} 笔" for number in queries.paused_among(counts)}
    if paused:
        warnings.append(left_out(paused))
        found = [item for item in found if item[1]["task_number"] not in paused]
    if not found:
        return Check("除了暂停的单，没有超期没回的外发" if paused else "没有超期没回的外发", [], warnings=warnings)
    groups = defaultdict(list)
    for _, row, _ in found:
        groups["、".join(row["factories"]) or "没有写加工厂"].append(row)
    rows = [{"factory": factory, "orders": [
        {"task_number": row["task_number"], "craft": row["craft"], "color": row["color"], "not_returned": left(row), "due_date": row["due_date"], "overdue_days": row["overdue_days"]}
        for row in orders]} for factory, orders in groups.items()]  # 晚得最久的那家在前
    numbers, more = {row["task_number"] for _, row, _ in found if row["task_number"]}, queries._outsourcing_list(actor)
    return Check(f"超期没回的外发一共 {len(found)} 笔，涉及 {len(numbers)} 张生产任务单、{len(groups)} 家加工厂", rows, chase(found)[:MOST_ADVICE], {}, warnings,
                 {number: task_path(pk) for number, pk in visible_tasks(actor).filter(task_number__in=numbers).values_list("task_number", "pk")},
                 [queries.outside_record(order, more) for order, _, _ in found])


OUTSOURCING = Flow("外发超期处理", "把超期没回的外发整批理一遍、看该催哪几家（“外发超期的理一遍，该催哪家”）",
                   "看的是过了约定日期还没回齐的外发，还没到日子的不算", lambda actor, granted: granted["outsourcing"], ("outsourcing_status",), check)
