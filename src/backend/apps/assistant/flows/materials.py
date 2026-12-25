"""缺料跟催：没到的料和还没下单的料放在一起，每张单缺什么、急不急、该催谁。

只看采购这一头。仓库里现有的库存没有扣，够不够要另外查。
"""
from collections import defaultdict
from datetime import date

from django.utils import timezone

from apps.procurement.models import PurchaseOrder
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus

from .. import tool_queries as queries
from ..pages import list_entry
from .base import MOST_ADVICE, Advice, Check, Flow, amount, named, short

SOON = 3  # 几天内该到的算快到了
MOST_LINES = 12  # 一张单最多列几种料，急的在前；其余只报数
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


def gaps(actor, args) -> tuple[dict[str, list[dict]], dict[str, str], list]:
    """每张生产任务单缺的料，急的在前；另给单号的地址、查到的采购单。交期检查也用它。"""
    today = timezone.localdate()
    found, _ = queries.arrivals(actor, {"task_numbers": args.get("task_numbers"), "keyword": args.get("keyword", ""), "status": "OPEN"})
    to_buy, links, _ = queries.needs(actor, args)
    openers = {str(pk): str(person) for pk, person in PurchaseOrder.objects.filter(
        pk__in={row["purchase_order_id"] for row, _ in found}).values_list("pk", "created_by_employee_id")}
    tasks, more = defaultdict(list), list_entry(actor, "采购跟踪")
    for raw, row in found:
        tasks[row["task_number"] or ""].append({
            "state": coming_state(row, today), "material": row["material"], "specification": row["specification"], "quantity": amount(row["not_received"], row["unit"]),
            "supplier": row["supplier"], "due_date": row["due_date"], "days_late": row["overdue_days"], "opener": openers.get(raw["purchase_order_id"], "")})
        links.setdefault(row["task_number"], queries.task_path(raw["production_task_id"]))
    for row in to_buy:
        late = max((today - date.fromisoformat(row["buy_before"])).days, 0) if row["buy_before"] else 0
        tasks[row["task_number"]].append({
            "state": buying_state(row, today), "material": row["material"], "specification": row["specification"], "quantity": amount(row["not_ordered"], row["unit"]),
            "buy_before": row["buy_before"], "days_late": late, "why": row["check_why"], "opener": ""})
    for rows in tasks.values():
        rows.sort(key=lambda row: (ORDER.index(row["state"]), -row["days_late"], row["material"] or ""))
    return dict(sorted(tasks.items(), key=lambda item: (ORDER.index(item[1][0]["state"]), -item[1][0]["days_late"], item[0]))), links, [
        queries.arrival_record(raw, more) for raw, _ in found]


def advise(number: str, row: dict) -> Advice | None:
    what = named(row["material"], row["specification"])
    if row["state"] == LATE:
        return Advice(f"催{row['supplier'] or '供应商'}到货：{number} 的{what}，还差 {row['quantity']}，约定 {short(row['due_date'])}，已晚 {row['days_late']} 天", number, row["opener"])
    if row["state"] == NO_DATE:
        return Advice(f"问{row['supplier'] or '供应商'}哪天到：{number} 的{what}，还差 {row['quantity']}，没写约定日期", number, row["opener"])
    if row["state"] in (BUY_NOW, TO_BUY):
        due = f"，最迟 {short(row['buy_before'])} 要买" if row["buy_before"] else ""
        return Advice(f"给 {number} 买 {what}，{row['quantity']}{due}" + (f"，已晚 {row['days_late']} 天" if row["days_late"] else ""), number, buy=True)
    return Advice(f"核对 {number} 的{what}要买多少：{row['why'] or '数量算不出来'}", number) if row["state"] == UNSURE else None


def tell(rows: list[dict]) -> list[dict]:
    """给模型看的行：不带开单人的编号。"""
    return [{key: value for key, value in row.items() if key != "opener" and value not in (None, "", 0)} for row in rows]


def listed(number: str, rows: list[dict]) -> dict:
    more = len(rows) - MOST_LINES
    return {"task_number": number, "materials": tell(rows[:MOST_LINES]), **({"more": f"还有 {more} 种没列，都不比列出来的急"} if more > 0 else {})}


def _paused(tasks: dict[str, list[dict]]) -> list[str]:
    """暂停的单不能采购，也不用催。"""
    return sorted(ProductionTask.objects.filter(task_number__in=tasks, status=ProductionTaskStatus.PAUSED).values_list("task_number", flat=True))


def counted(tasks: dict[str, list[dict]]) -> str:
    states = [row["state"] for rows in tasks.values() for row in rows]
    return "，".join(f"{state} {states.count(state)} 笔" for state in ORDER if state in states)


def check(actor, args) -> Check:
    tasks, links, records = gaps(actor, args)
    warnings = queries.missing_tasks(actor, args)
    paused = {number: tasks.pop(number) for number in _paused(tasks)}
    if paused:
        warnings.append(f"暂停的单没有算进来：{'、'.join(f'{number}（{len(rows)} 种料）' for number, rows in paused.items())}。")
    if not tasks:
        return Check("没有没到的采购，也没有还没下单的料", [], warnings=warnings)
    advice = [item for number, rows in tasks.items() for row in rows if (item := advise(number, row))]
    rows = [listed(number, rows) for number, rows in tasks.items()]
    return Check(f"一共 {len(tasks)} 张生产任务单还有料没到或没买：{counted(tasks)}", rows, advice[:MOST_ADVICE],
                 [*warnings, "没有扣掉仓库现有库存，够不够要再查库存。"], links, records)


MATERIALS = Flow("缺料跟催", "把缺的料、没到的料、该买的料整批过一遍（“把缺料的跟一遍”“料的事帮我理一理，哪些要催”）",
                 lambda actor, granted: queries.can_read_purchases(actor), check)
