"""答完以后给的下一步按钮：看这一问查到了什么，挑最多三个。由程序定，不问模型，也不再查库。

替他问的那一句只放固定的字和生产任务单号：公司名、料名来自单据和网上，放进去会被当成他亲口说的话。
"""
import json
import re
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass

from rest_framework.exceptions import NotFound

from apps.access_control.module_policy import has_permission
from apps.core.api.exceptions import Conflict

from apps.production_tasks.models import ProductionTaskStatus

from . import ask_first, schedules
from .actions import WORK_STATUS
from .asks import made_pick
from .models import Watch, WatchStatus
from .proposals import made_card

MOST = 3
NUMBER = re.compile(r"[A-Za-z]{1,8}-?\d{3,}(?:-\d+)*")  # 整个是单号才算，前后夹着别的字的不用
PAUSED = "task_status"  # 暂停的单，查询结果里才有这一项
STOPPED = ProductionTaskStatus.PAUSED.label
TO_VERIFY = "等我验收的工作"  # 待办里这一类的名字，见 todos.py


@dataclass(frozen=True)
class Seen:
    """这一问查到的：同一种查询做了几次的，合在一起看。"""

    rows: dict[str, list[dict]]
    calls: tuple[tuple[str, dict], ...]  # 做成了的：（工具，参数）
    cards: frozenset[str]  # 出了卡的工具

    def used(self, *tools: str) -> bool:
        return any(name in tools for name, _ in self.calls)

    def tasks(self, tool: str, wanted: Callable[[dict], bool] = lambda row: True) -> list[str]:
        """哪几张生产任务单，暂停的不算，按查到的先后。"""
        return _numbers(row for row in self.rows.get(tool, []) if not _paused(row) and wanted(row))

    def paused(self) -> list[str]:
        return _numbers(row for rows in self.rows.values() for row in rows if _paused(row))

    def everything(self) -> list[str]:
        return _numbers(row for rows in self.rows.values() for row in rows)

    def flow(self) -> str:
        """整批过的是哪一样；名字是程序登记的。"""
        return next((args["flow"] for name, args in self.calls if name == "run_flow" and args.get("flow") in schedules.LABELS.values()), "")

    def kinds(self) -> int:
        """查了几种料。"""
        return len({row.get("name") for row in self.rows.get("find_stock", [])})

    def watching(self, kind: str) -> bool:
        return any(name == "watch" and args.get("action") == "START" and args.get("kind") == kind for name, args in self.calls)


def _paused(row: dict) -> bool:
    return PAUSED in row or row.get("status") == STOPPED


def _numbers(rows: Iterable[dict]) -> list[str]:
    found = (str(row.get("task_number") or "") for row in rows)
    return list(dict.fromkeys(number for number in found if NUMBER.fullmatch(number)))


def _unplanned(row: dict) -> bool:
    products = row.get("products") or []
    return bool(products) and all(isinstance(one, dict) and one.get("scheduled") == "没有排产" for one in products)


def _may_be_outside(row: dict) -> bool:
    """这张单有外发的工序，或者看不出来有没有。没排产的、工序里没有外发的，问了也只得一句“没有”。"""
    steps = [product.get("operations") for product in row.get("products") or [] if isinstance(product, dict)]
    return not steps or any(found is None or any(isinstance(one, dict) and one.get("type") == "EXTERNAL" for one in found) for found in steps)


def _late(row: dict) -> bool:
    return bool(row.get("overdue_days"))


def _to_buy(row: dict) -> bool:
    return bool(row.get("not_ordered"))


def _one(numbers: list[str]) -> str:
    return numbers[0] if len(numbers) == 1 else ""


@dataclass(frozen=True)
class Rule:
    key: str
    title: str
    needs: tuple[str, ...]  # 点了要用到的工具，他都要有
    when: Callable[[Seen], str | bool]  # 不给返回空；说到一张单的返回单号
    ask: str = ""  # 替他问的那一句，{} 是单号
    page: str = ""  # 要打开的页面
    here: bool = False  # 那一句没写是哪一样，只有还是这段对话的最后一问时才说得通
    watch: str = ""  # 盯哪一类；已经在盯这张单的这一类就不给
    last: bool = False  # 一个别的都没有时才给
    buyer: bool | None = None  # 只给能下采购单的人，或只给不能下的
    beside_card: bool = False  # 下面已经有确认卡等他点时，还给不给；多半不给，免得分心


# 按先后挑，急的在前
RULES = (
    Rule("chase_out", "派人去催外发", ("assign_work",), lambda seen: _one(seen.tasks("outsourcing_status", _late)), "{} 的外发超期没回，派个人去催"),
    Rule("chase_buy", "派人去催采购", ("assign_work",), lambda seen: _one(seen.tasks("purchase_arrivals", _late)), "{} 的采购超期没到，派个人去催"),
    Rule("go_buy", "去下采购单", (), lambda seen: not seen.used("prepare_form") and _one(seen.tasks("purchase_needs", _to_buy)), page="采购单", buyer=True),
    Rule("assign_buy", "派给采购去下单", ("assign_work",), lambda seen: _one(seen.tasks("purchase_needs", _to_buy)), "{} 还有料没下单，派给采购去办", buyer=False),
    Rule("work_verify", "选几项验收通过", ("change_work",), lambda seen: any(row.get("status") == WORK_STATUS["SUBMITTED"] for row in seen.rows.get("factory_work", []))
         or any(row.get("what") == TO_VERIFY for row in seen.rows.get("my_todos", [])), "交上来的工作里，我要选几项验收通过"),
    Rule("work_remind", "催没做完的", ("change_work",), lambda seen: any(
        row.get("status") in (WORK_STATUS["PENDING"], WORK_STATUS["IN_PROGRESS"], WORK_STATUS["BLOCKED"]) for row in seen.rows.get("factory_work", [])), "把没做完的催一下"),
    Rule("go_schedule", "去排产", ("create_schedule",), lambda seen: _one(seen.tasks("production_progress", _unplanned)), "给 {} 排产"),
    Rule("flow_due", "快交的单过一遍", ("run_flow", "delivery_risks"), lambda seen: not seen.used("run_flow") and (
        len(seen.tasks("delivery_risks")) > 1 or seen.used("production_overview")), "快到交期的单整批过一遍"),
    Rule("flow_out", "外发整批过一遍", ("run_flow", "outsourcing_status"), lambda seen: not seen.used("run_flow") and (
        len(seen.tasks("outsourcing_status", _late)) > 1 or seen.used("production_overview")), "超期没回的外发整批过一遍，看该催哪几家"),
    Rule("flow_buy", "缺的料过一遍", ("run_flow", "purchase_arrivals"), lambda seen: not seen.used("run_flow") and (
        len(seen.tasks("purchase_arrivals", _late)) > 1 or len(seen.tasks("purchase_needs")) > 1 or len(seen.tasks("material_shortages")) > 1
        or seen.used("production_overview")), "缺的料整批过一遍，看该催谁"),
    Rule("watch_out", "盯回货", ("watch", "outsourcing_status"), lambda seen: not seen.watching("RETURN") and (
        _one(seen.tasks("outsourcing_status")) or (seen.flow() == schedules.LABELS["OUTSOURCING"] and _one(seen.tasks("run_flow")))), "{} 的外发回来了告诉我", beside_card=True, watch="RETURN"),
    Rule("watch_buy", "盯到货", ("watch", "purchase_arrivals"), lambda seen: not seen.watching("ARRIVAL") and _one(seen.tasks("purchase_arrivals")), "{} 的料到齐了告诉我", beside_card=True, watch="ARRIVAL"),
    Rule("watch_back", "恢复了告诉我", ("watch", "find_tasks"), lambda seen: not seen.watching("STATUS") and len(seen.everything()) == 1 and _one(seen.paused()), "{} 恢复生产了告诉我", watch="STATUS"),
    Rule("ask_progress", "看做到哪了", ("production_progress",), lambda seen: not seen.used("production_progress") and (
        _one(seen.tasks("find_tasks")) or _one(seen.tasks("delivery_risks")) or _one(seen.tasks("run_flow"))), "{} 做到哪了，能不能按时交"),
    Rule("ask_short", "看还缺什么料", ("material_shortages",), lambda seen: not seen.used("material_shortages", "purchase_needs") and _one(seen.tasks("production_progress")), "{} 还缺什么料"),
    Rule("ask_out", "看外发回来没有", ("outsourcing_status",), lambda seen: not seen.used("outsourcing_status") and _one(seen.tasks("production_progress", _may_be_outside)), "{} 的外发回来没有"),
    Rule("ask_buy", "看哪些料没下单", ("purchase_needs",), lambda seen: not seen.used("purchase_needs") and (
        _one(seen.tasks("material_shortages")) or _one(seen.tasks("bom_lines")) or _one(seen.tasks("production_progress"))), "{} 还有哪些料没下单"),
    Rule("ask_arrival", "看料到了没有", ("purchase_arrivals",), lambda seen: not seen.used("purchase_arrivals") and _one(seen.tasks("production_progress")), "{} 的料到了没有"),
    Rule("stock_parts", "看仓库还有多少", ("find_stock",), lambda seen: not seen.used("find_stock") and _one(seen.tasks("bom_lines")), "这些料仓库还有多少", here=True),
    Rule("stock_used", "看哪些单要用", ("bom_lines",), lambda seen: not seen.used("bom_lines") and seen.kinds() == 1, "这种料哪些单要用", here=True),
    Rule("stock_coming", "看还有没有在路上的", ("purchase_arrivals",), lambda seen: not seen.used("purchase_arrivals") and seen.kinds() == 1, "这种料还有没有在路上没到的", here=True),
    Rule("reply", "起草回信", ("use_skill", "show_draft"), lambda seen: not seen.used("show_draft") and any(row.get("handled") is False for row in seen.rows.get("lead_mails", [])), "帮我起草一封回信", here=True),
    Rule("lead_card", "看背调", ("lead_detail",), lambda seen: not seen.used("lead_detail") and (len(seen.rows.get("find_leads", [])) == 1 or seen.used("lead_mails")), "这家客户的背调怎么说", here=True),
    Rule("lead_mails", "看来往邮件", ("lead_mails",), lambda seen: not seen.used("lead_mails") and (
        len(seen.rows.get("find_leads", [])) == 1 or seen.used("lead_detail")), "看看这家客户的来往邮件", here=True),
    Rule("check_file", "和 ERP 对一遍", ("read_file", "find_tasks"), lambda seen: {name for name, _ in seen.calls} == {"read_file"}, "拿这份表和 ERP 里的单对一遍，哪里不一样", here=True),
    Rule("export", "导成表", ("export_excel",), lambda seen: not seen.used("export_excel") and (len(seen.rows.get("find_stock", [])) > 1 or any(
        len(seen.tasks(tool)) > 1 for tool in ("delivery_risks", "outsourcing_status", "purchase_arrivals", "purchase_needs", "material_shortages", "find_tasks", "bom_lines"))), "把刚才查到的导成表", here=True),
    Rule("every_day", "以后定时报", ("schedule", "run_flow"), lambda seen: seen.flow(), "以后每天给我报一次{}"),
    Rule("stock_todo", "看等我办的", ("my_todos",), lambda seen: {name for name, _ in seen.calls} == {"find_stock"}, "我现在有什么事要办", last=True),
)
NEEDS = {rule.key: rule.needs for rule in RULES}
URGENT = {"chase_out", "chase_buy"}  # 超期的，不会被习惯挤到后面
LEADS_TO: dict[str, list[str]] = {}  # 接着查某一样的按钮有哪几个
for _rule in RULES:
    if _rule.ask and not _rule.watch and len(_rule.needs) == 1:
        LEADS_TO.setdefault(_rule.needs[0], []).append(_rule.key)


def _arguments(step) -> dict:
    try:
        found = json.loads(step.arguments or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _flat(found, data) -> list[dict]:
    """每行都一样的内容（多半是单号）写在外面，补回每一行；按加工厂归在一起的，拆成一张单一行。"""
    shared = data.get("same_in_every_row") or {} if isinstance(data, dict) else {}
    rows = [{**shared, **row} for row in found if isinstance(row, dict)] if isinstance(found, list) else []
    return [one for row in rows for one in (row["orders"] if isinstance(row.get("orders"), list) and "task_number" not in row else [row]) if isinstance(one, dict)]


def _read(steps: Iterable) -> Seen:
    done = [step for step in steps if "error" not in step.result]
    rows = {}
    for step in done:
        data = step.result.get("data")
        found = next((data[key] for key in ("rows", "work", "todos", "mails") if data.get(key)), None) if isinstance(data, dict) else data
        rows.setdefault(step.tool, []).extend(_flat(found, data))
    return Seen(rows, tuple((step.tool, _arguments(step)) for step in done), frozenset(step.tool for step in done if made_card(step.result)))


def watched(employee_id) -> set[tuple[str, str]]:
    """他现在盯着哪几张单的哪一类。"""
    return set(Watch.objects.filter(employee_id=employee_id, status=WatchStatus.ACTIVE).values_list("kind", "task_number"))


def can_buy(actor) -> bool:
    from .forms import ADD, DraftForm

    return has_permission(actor, ADD[DraftForm.PURCHASE])


def pick(steps, tools: Collection[str], *, text: str, stop_reason: str = "answered", can_buy: Callable[[], bool] = lambda: False,
         watched: Callable[[], Collection[tuple[str, str]]] = lambda: (), first: Callable[[], tuple[list[str], list[str]]] = lambda: ([], [])) -> list[dict]:
    """``tools`` 是他这一问手上有的工具，权限和开关都已经算在里面。反问、没答完、什么都没查成的，不给。

    ``first`` 是哪些按钮排前面：他自己点得多的，这个岗位常接着做的，见 ``ways.py``。
    """
    if stop_reason != "answered" or not text:
        return []
    if asked := ask_first.buttons(steps):
        return asked  # 正等他答“是现在就……吗”，不放别的
    if text.rstrip().endswith(("？", "?")):
        return []
    if any(made_pick(step.result) for step in steps):
        return []  # 等他在选项卡上选，不再放别的按钮
    seen, found = _read(steps), []
    for rule in RULES:
        if not set(rule.needs) <= set(tools) or (seen.cards and not rule.beside_card):
            continue
        about = rule.when(seen) if not (rule.last and found) else ""
        if not about or (rule.buyer is not None and can_buy() != rule.buyer):
            continue
        number = about if isinstance(about, str) else ""
        if rule.watch and (rule.watch, number) in watched():
            continue
        found.append({"key": rule.key, "title": rule.title, "ask": rule.ask.format(number), "page": rule.page, "number": number, "guide": "", "here": rule.here, "used_at": None})
    return _in_order(found, first)[:MOST]


def _in_order(found: list[dict], first) -> list[dict]:
    if len(found) < 2:
        return found
    own, role = first()
    place = {key: at for at, key in enumerate([*own, *(key for key in role if key not in own)])}
    return sorted(found, key=lambda button: -1 if button["key"] in URGENT else place.get(button["key"], len(place)))


def find(turn, key: str) -> dict:
    button = next((row for row in turn.followups or [] if row["key"] == key), None)
    if button is None:
        raise NotFound("这个按钮不在了，请重新问一次。")
    if button.get("here") and turn.conversation.turns.filter(number__gt=turn.number).exists():
        raise Conflict("后面又问了别的，这个按钮说不清指哪一次了，请重新问一次。")
    if button.get("until") and not ask_first.in_time(button["until"]):
        raise Conflict("过了 15 分钟，这个按钮不算了。要办的话，请重新说一次是哪几件。")
    return button


def opened(actor, button: dict) -> dict:
    """打开页面的按钮，点的时候按现在的权限重新算地址，不用以前存的。"""
    from .tool_queries import open_page

    return open_page(actor, {"page": button["page"], "number": button["number"], "now": True, **({"guide": button["guide"]} if button["guide"] else {})}).action
