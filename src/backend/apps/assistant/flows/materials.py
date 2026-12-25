"""缺料跟催：没到的料和还没下单的料放在一起，每张单缺什么、急不急、该催谁。

只看采购这一头。仓库里现有的库存没有扣，够不够要另外查。
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from django.utils import timezone

from apps.procurement.models import PurchaseOrder
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus

from .. import tool_queries as queries
from ..pages import list_entry
from ..records import Record
from .base import MOST_ADVICE, Advice, Check, Flow, amount, closed_note, is_open, named, numbers_of, short

SOON = 3  # 几天内该到的算快到了
FEW_TASKS, MOST_LINES, FEW_LINES = 4, 12, 3  # 只有几张单时每张多列几种料；单子多了每张只列最急的，其余报数
MOST_SUPPLIERS = 15
LATE, BUY_NOW, UNSURE, TO_BUY, NO_DATE, NEAR, COMING, CHECKING = (
    "逾期没到", "该买还没买", "待核对", "还没下单", "没写约定日期", "快到了", "在路上", "到了待检")
ORDER = (LATE, BUY_NOW, NO_DATE, UNSURE, TO_BUY, NEAR, COMING, CHECKING)  # 急的在前


def coming_state(row: dict, today: date) -> str:
    if row["not_received"] is not None and not row["not_received"]:
        return CHECKING
    if row["overdue_days"]:
        return LATE
    if not row["due_date"]:
        return NO_DATE
    return NEAR if (date.fromisoformat(row["due_date"]) - today).days <= SOON else COMING


def buying_state(row: dict, today: date) -> str:
    if row["not_ordered"] is None:
        return UNSURE
    return BUY_NOW if row["buy_before"] and date.fromisoformat(row["buy_before"]) < today else TO_BUY


@dataclass
class Gaps:
    """每张生产任务单缺的料，急的在前。"""

    tasks: dict[str, list[dict]]
    links: dict[str, str]
    records: list[Record]
    scope: list  # 看得到采购的生产任务
    skipped: list[str]  # 管理员关掉、没有查的查询


def gaps(actor, args) -> Gaps:
    """没到的和没下单的放在一起；交期检查也用它。管理员单独关掉的那一半不查。"""
    today, tasks, more = timezone.localdate(), defaultdict(list), list_entry(actor, "采购跟踪")
    result = Gaps({}, {}, [], [], [query for query in ("purchase_arrivals", "purchase_needs") if not is_open(actor, query)])
    if is_open(actor, "purchase_arrivals"):
        found, result.scope = queries.arrivals(actor, {"task_numbers": args.get("task_numbers"), "keyword": args.get("keyword", ""), "status": "OPEN"})
        openers = {str(pk): str(person) for pk, person in PurchaseOrder.objects.filter(
            pk__in={row["purchase_order_id"] for row, _ in found}).values_list("pk", "created_by_employee_id")}
        for raw, row in found:
            tasks[row["task_number"] or ""].append({
                "state": coming_state(row, today), "material": row["material"], "specification": row["specification"], "quantity": amount(row["not_received"], row["unit"]),
                "supplier": row["supplier"], "due_date": row["due_date"], "days_late": row["overdue_days"], "opener": openers.get(raw["purchase_order_id"], "")})
            result.links[row["task_number"]] = queries.task_path(raw["production_task_id"])
            result.records.append(queries.arrival_record(raw, more))
    if is_open(actor, "purchase_needs"):
        to_buy, links, result.scope = queries.needs(actor, args)
        result.links |= links
        for row in to_buy:
            late = max((today - date.fromisoformat(row["buy_before"])).days, 0) if row["buy_before"] else 0
            tasks[row["task_number"]].append({
                "state": buying_state(row, today), "material": row["material"], "specification": row["specification"], "quantity": amount(row["not_ordered"], row["unit"]),
                "buy_before": row["buy_before"], "days_late": late, "why": row["check_why"], "opener": ""})
    for rows in tasks.values():
        rows.sort(key=lambda row: (ORDER.index(row["state"]), -row["days_late"], row["material"] or ""))
    result.tasks = dict(sorted(tasks.items(), key=lambda item: (ORDER.index(item[1][0]["state"]), -item[1][0]["days_late"], item[0])))
    return result


def _what(row: dict) -> str:
    return named(row["material"], row["specification"])


def _chase(supplier: str, lines: list[tuple[str, dict]]) -> Advice:
    """催一家供应商：几张单的几笔合成一条，打一个电话就能问完。"""
    numbers, (number, row) = {number for number, _ in lines}, lines[0]
    ask, opener = f"催{supplier or '供应商'}到货" if row["state"] == LATE else f"问{supplier or '供应商'}哪天到", row["opener"]
    if len(lines) == 1:
        when = f"约定 {short(row['due_date'])}，已晚 {row['days_late']} 天" if row["state"] == LATE else "没写约定日期"
        return Advice(f"{ask}：{number} 的{_what(row)}，还差 {row['quantity']}，{when}", number, opener)
    worst = f"，最久的已晚 {max(row['days_late'] for _, row in lines)} 天" if row["state"] == LATE else "，都没写约定日期"
    return Advice(f"{ask}：{numbers_of(number for number, _ in lines)}，一共 {len(lines)} 笔{worst}", number if len(numbers) == 1 else "", opener)


def _buy(number: str, rows: list[dict]) -> Advice:
    row = rows[0]
    due = (f"，最迟 {short(row['buy_before'])} 要买" if row["buy_before"] else "") + (f"，已晚 {row['days_late']} 天" if row["days_late"] else "")
    if len(rows) == 1:
        return Advice(f"给 {number} 买 {_what(row)}，{row['quantity']}{due}", number, buy=True)
    return Advice(f"给 {number} 买 {len(rows)} 种料，最急的是 {_what(row)}{due}", number, buy=True)


def advise(tasks: dict[str, list[dict]]) -> list[Advice]:
    """急的在前：先催逾期的，再买过了日子的。同一家供应商、同一张单的合成一条。"""
    chase, buy = defaultdict(list), defaultdict(list)
    for number, rows in tasks.items():
        for row in rows:
            if row["state"] in (LATE, NO_DATE):
                chase[row["state"], row["supplier"] or "", row["opener"]].append((number, row))
            elif row["state"] in (BUY_NOW, TO_BUY, UNSURE):
                buy[row["state"], number].append(row)

    def chased(state):
        found = [(supplier, sorted(lines, key=lambda line: -line[1]["days_late"])) for (kind, supplier, _), lines in chase.items() if kind == state]
        return [_chase(supplier, lines) for supplier, lines in sorted(found, key=lambda item: -item[1][0][1]["days_late"])]

    def bought(state):
        found = [(number, rows) for (kind, number), rows in buy.items() if kind == state]
        return [_buy(number, rows) for number, rows in sorted(found, key=lambda item: (-item[1][0]["days_late"], item[1][0]["buy_before"] or "9999"))]

    unsure = [Advice(f"核对 {number} 有 {len(rows)} 种料要买多少：{rows[0]['why'] or '数量算不出来'}", number) for (kind, number), rows in buy.items() if kind == UNSURE]
    return [*chased(LATE), *bought(BUY_NOW), *chased(NO_DATE), *unsure, *bought(TO_BUY)]


def by_supplier(tasks: dict[str, list[dict]]) -> list[dict]:
    """逾期没到的，每家供应商几笔、几张单、最久晚几天，晚得久的在前。"""
    found = defaultdict(list)
    for number, rows in tasks.items():
        for row in rows:
            if row["state"] == LATE:
                found[row["supplier"] or "没有写供应商"].append((number, row["days_late"]))
    rows = [{"supplier": supplier, "lines": len(lines), "tasks": numbers_of(number for number, _ in lines), "worst_days_late": max(days for _, days in lines)}
            for supplier, lines in found.items()]
    return sorted(rows, key=lambda row: (-row["worst_days_late"], -row["lines"]))[:MOST_SUPPLIERS]


def tell(rows: list[dict]) -> list[dict]:
    """给模型看的行：不带开单人的编号。"""
    return [{key: value for key, value in row.items() if key != "opener" and value not in (None, "", 0)} for row in rows]


def listed(number: str, rows: list[dict], tasks: int) -> dict:
    most = MOST_LINES if tasks <= FEW_TASKS else FEW_LINES
    return {"task_number": number, "counts": counted({number: rows}), "materials": tell(rows[:most]),
            **({"more": f"还有 {len(rows) - most} 种没列，都不比列出来的急"} if len(rows) > most else {})}


def _paused(tasks: dict[str, list[dict]]) -> list[str]:
    """暂停的单不能采购，也不用催。"""
    return sorted(ProductionTask.objects.filter(task_number__in=tasks, status=ProductionTaskStatus.PAUSED).values_list("task_number", flat=True))


def counted(tasks: dict[str, list[dict]]) -> str:
    states = [row["state"] for rows in tasks.values() for row in rows]
    return "，".join(f"{state} {states.count(state)} 笔" for state in ORDER if state in states)


def check(actor, args) -> Check:
    found = gaps(actor, args)
    tasks, warnings = found.tasks, [closed_note(*found.skipped)] if found.skipped else []
    warnings += queries.missing_tasks(args, tasks, ProductionTask.objects.filter(pk__in=found.scope), "没有没到的采购，也没有还没下单的料。")
    paused = {number: tasks.pop(number) for number in _paused(tasks)}
    if paused:
        warnings.append(f"暂停的单没有算进来：{'、'.join(f'{number}（{len(rows)} 种料）' for number, rows in paused.items())}。")
    if not tasks:
        return Check("查得了的部分里没有缺的料" if found.skipped else "没有没到的采购，也没有还没下单的料", [], warnings=warnings)
    rows, late = [listed(number, rows, len(tasks)) for number, rows in tasks.items()], by_supplier(tasks)
    return Check(f"一共 {len(tasks)} 张生产任务单还有料没到或没买：{counted(tasks)}", rows, advise(tasks)[:MOST_ADVICE], {"late_by_supplier": late} if late else {},
                 [*warnings, "没有扣掉仓库现有库存，够不够要再查库存；买了没录进 ERP 的，也会算成没买。"], found.links, found.records)


MATERIALS = Flow("缺料跟催", "把缺的料、没到的料、该买的料整批过一遍（“把缺料的跟一遍”“料的事帮我理一理，哪些要催”）",
                 lambda actor, granted: queries.can_read_purchases(actor), ("purchase_arrivals", "purchase_needs"), check)
