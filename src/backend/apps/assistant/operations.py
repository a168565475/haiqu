"""能用选项卡补全的事：每件事登记一条，写明缺哪几项会问、每一项从哪里查出能选的。没登记的不出选项卡，照旧由模型问。

能选的都按本人权限现查，最急的在前。价格、金额这类字段登记不进来。
"""
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from django.db.models import Count, Exists, OuterRef
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.assistant_api import orders
from apps.assistant_api.write_catalog import OPERATIONS as WRITE_OPERATIONS
from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES, TASK_LABELS
from apps.outreach.countries import country_options
from apps.outreach.models import LetterStage, SearchSettings, UnfitReason
from apps.outreach.search_options import BUYER_TYPE_NAMES
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.tube_selectors import source_factories, visible_products
from apps.production_scheduling.selectors import schedule_items_for_category
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workflow.factory_access import manager_work
from apps.workflow.factory_selectors import list_work, search_assignees

from . import lead_actions, lead_tools, schedules, tube_tools, watches
from . import tool_queries as queries
from .actions import MILESTONES
from .models import DraftForm, Schedule, ScheduleKind, Watch, WatchKind, WatchStatus
from .pages import as_page, visible_tasks
from .tube_orders import tube_parts

CHOICE, TEXT, DATE, TIME = "CHOICE", "TEXT", "DATE", "TIME"
NEEDED, NAMED = "NEEDED", "NAMED"  # 没有就问；工具点名缺它才问
_PRICE = re.compile("单价|价格|金额|成本|工资|应付|price|amount|cost|salary|wage", re.I)
RECENT = 6  # 派工作时，最近派过的几个人排前面
READ = 200  # 能选的最多查这么多
COUNTRIES_SHOWN = 15


@dataclass(frozen=True)
class Option:
    value: str  # 规范值：单号、日期、编号
    label: str  # 他看到的字
    note: str = ""


def _first(rows: list[Option]) -> Any:
    return rows[0].value


def _every(rows: list[Option]) -> Any:
    return [row.value for row in rows]


@dataclass(frozen=True)
class Field:
    name: str  # 工具的哪个参数
    label: str
    kind: str = CHOICE
    options: Callable[[Any, dict], list[Option]] | None = None  # （本人，已经知道的参数）
    nothing: str = ""  # 一个能选的都没有时怎么说
    many: bool = False
    typed: str = ""  # 选项里没有时可以自己打字，这是框里的提示
    after: tuple[str, ...] = ()  # 先要知道哪几项才列得出来
    when: str = NEEDED
    beside: str = ""  # 跟着哪一项一起给，可以不选
    optional: bool = False
    aside: str = ""  # 写在名字旁边的一句，例如不选会怎样
    skip: Callable[[Any], bool] = lambda actor: False  # 他说过“全部”这类话，就不问
    put: Callable[[list[Option]], Any] | None = None  # 选好的怎么放进参数

    def __post_init__(self):
        if _PRICE.search(self.name) or _PRICE.search(self.label):
            raise ValueError(f"{self.label} 是价格，不能放进选项卡")

    def argument(self, rows: list[Option]) -> Any:
        return (self.put or (_every if self.many else _first))(rows)


@dataclass(frozen=True)
class Operation:
    key: str  # 和工具核对“他选的”时用的名字一致
    label: str
    tool: str
    fields: tuple[Field, ...]
    covers: str  # 对应哪个操作、哪张表
    fixed: dict[str, str] = field(default_factory=dict)  # 参数里有这几样才是它
    page: str = ""  # 缺的超过一张卡放得下的，带他去哪一页
    batch: str = ""  # 哪一项是一批：这一批办完，能接着下一批


# ── 生产任务 ──


def _when_due(day: date | None) -> str:
    if day is None:
        return ""
    late = (timezone.localdate() - day).days
    return f"交期 {day:%m-%d}" + (f"，已超期 {late} 天" if late > 0 else "")


def _about(task) -> str:
    customer = task.customer_account
    name = (customer.short_name or customer.account_name) if customer else ""
    return " · ".join(filter(None, (_when_due(task.delivery_date), name, next((line.product_name_snapshot for line in task.products.all()), ""))))


def _task_options(tasks, note=_about) -> list[Option]:
    tasks = ProductionTask.objects.filter(pk__in=tasks.order_by().values("pk")).order_by("delivery_date", "task_number")
    return [Option(task.task_number, task.task_number, note(task)) for task in tasks.select_related("customer_account").prefetch_related("products")[:READ]]


def _to_change(action: str, *statuses: str, note=_about):
    """和页面上做这件事的接口同一个范围。"""
    def options(actor, known):
        from apps.production_tasks.api.views import ProductionTaskViewSet

        with as_page(actor, ProductionTaskViewSet, action.removeprefix("task-"), "本人没有这个权限。"):
            return _task_options(accessible_production_tasks(actor, WRITE_OPERATIONS[action][0]).filter(archived_at=None, status__in=statuses), note)

    return options


def _why_paused(task) -> str:
    return " · ".join(filter(None, (f"停的原因：{task.status_reason[:30]}" if task.status_reason else "", _about(task))))


def _to_schedule(actor, known) -> list[Option]:
    from apps.boms.models import Bom
    from apps.production_scheduling.api.views import ProductionScheduleViewSet
    from apps.production_tasks.workflow import schedulable_task_statuses

    verified = Bom.objects.filter(production_task_id=OuterRef("pk"), archived_at=None, status="VERIFIED")
    with as_page(actor, ProductionScheduleViewSet, "create", "本人没有建排产的权限。"):
        return _task_options(accessible_production_tasks(actor).filter(Exists(verified), status__in=schedulable_task_statuses(), archived_at=None).exclude(
            production_schedules__record_status="ACTIVE"))


def _crafts(actor, known) -> list[Option]:
    from apps.production_scheduling.api.views import ProductionScheduleViewSet

    with as_page(actor, ProductionScheduleViewSet, "options", "本人没有查看排产的权限。") as view:
        return [Option(row["name"], row["name"], row["workshop_name"] or row["craft_type_display"]) for row in view.options(actor).data["data"]["crafts"]]


# ── 从查询里取：查得到什么，就能选什么 ──


def _rows(found) -> list[dict]:
    data = found.data
    return (data.get("rows") or [] if isinstance(data, dict) else data or [])


def _by_task(rows: Iterable[dict], note: Callable[[list[dict]], str]) -> list[Option]:
    """一张单几行的并成一个；暂停的单不列，现在不该催也不该买。"""
    tasks: dict[str, list[dict]] = {}
    for row in rows:
        if row.get("task_number") and "task_status" not in row:
            tasks.setdefault(row["task_number"], []).append(row)
    return [Option(number, number, note(lines)) for number, lines in tasks.items()]


def _overdue_note(what: str):
    def note(rows):
        late = max((row.get("overdue_days") or 0 for row in rows), default=0)
        names = "、".join(dict.fromkeys(str(row.get(what) or "") for row in rows if row.get(what)))[:40]
        return " · ".join(filter(None, (f"已超期 {late} 天" if late else "", names)))

    return note


def _to_buy(actor, known) -> list[Option]:
    with queries.full_rows(READ):
        rows = _rows(queries.purchase_needs(actor, {}))
    return _by_task(rows, lambda lines: " · ".join(filter(None, (
        f"{lines[0]['materials']} 种料没下单" if lines[0]["materials"] else "有料要核对",
        f"最晚该 {str(lines[0]['buy_before'])[5:]} 前下单" if lines[0]["buy_before"] and lines[0]["buy_overdue_days"] <= 0 else
        f"该下单的日子过了 {lines[0]['buy_overdue_days']} 天" if lines[0]["buy_overdue_days"] else ""))))


def _planned(actor, categories) -> dict[str, set]:
    from apps.production_scheduling.api.views import ProductionScheduleItemViewSet

    with as_page(actor, ProductionScheduleItemViewSet, "list", "本人看不到作业计划，不能从计划领料。"):
        return {category: set(schedule_items_for_category(actor, category).filter(schedule__production_task__status__in=["READY", "IN_PRODUCTION"]).values_list(
            "schedule__production_task_id", flat=True)) for category in categories}


def _to_issue(actor, known) -> list[Option]:
    wanted = [known["workshop"]] if known.get("workshop") else list(PLAN_WORKSHOP_NAMES)
    return _task_options(visible_tasks(actor).filter(pk__in=set().union(*_planned(actor, wanted).values())))


def _workshops(actor, known) -> list[Option]:
    task = visible_tasks(actor).filter(task_number=known["task_number"].strip().upper()).first()
    return [Option(category, TASK_LABELS[category], PLAN_WORKSHOP_NAMES[category]) for category, tasks in _planned(actor, PLAN_WORKSHOP_NAMES).items()
            if task and task.pk in tasks]


# ── 喷塑外发 ──


def _to_spray(actor, known) -> list[Option]:
    permission = orders.create_permission(actor)
    made = TubeOutsourcingOrder.objects.filter(is_plan=True, product_line_id=OuterRef("product_line_id")).exclude(status="CANCELLED")
    products = visible_products(actor, permission).filter(~Exists(made), schedule__production_task__status__in=["READY", "IN_PRODUCTION"])
    return _task_options(ProductionTask.objects.filter(pk__in=products.order_by().values("schedule__production_task_id")))


def _parts(actor, known) -> list[Option]:
    product, _ = tube_tools._product(actor, known["task_number"].strip().upper())
    return [Option(row["name"], row["name"], f"订单要 {row['needed']} 支") for row in tube_parts(actor, product.pk) if row["needed"] > 0 and not row["blockers"]]


def _factories(actor, known) -> list[Option]:
    _, craft = tube_tools._product(actor, known["task_number"].strip().upper())
    return [Option(row.name, row.name) for row in source_factories(actor, craft, orders.create_permission(actor))]


# ── 厂长安排的工作 ──


def _works(*, submitted: bool):
    def options(actor, known):
        found, page = [], 1
        while len(found) < READ:
            listed = list_work(actor, status="SUBMITTED" if submitted else "OPEN", page=page)
            found += [item for item in listed["items"] if submitted or item["status"] != "SUBMITTED"]
            if page * listed["page_size"] >= listed["count"]:
                break
            page += 1
        return [Option(item["number"], item["title"], " · ".join(filter(None, (
            item["assignee"], f"{timezone.localtime(datetime.fromisoformat(item['due_at'])):%m-%d %H:%M}", "已超期" if item["overdue"] else "")))) for item in found]

    return options


def _people(actor, known) -> list[Option]:
    """最近派过的在前，其余按名字。同名的各是一个，看部门分。"""
    recent = list(dict.fromkeys(manager_work(actor).order_by("-task__created_at").values_list("task__assignee_employee__display_name", flat=True)[:30]))[:RECENT]
    rows = [row for name in recent for row in search_assignees(actor, name)["items"] if row["name"] == name] + search_assignees(actor, "")["items"]
    return list({row["id"]: Option(row["id"], row["name"], row["department"]) for row in rows}.values())


# ── 日期、钟点 ──


def _days(*ahead: int):
    names = {0: "今天", 1: "明天", 2: "后天"}

    def options(actor, known):
        days = [timezone.localdate() + timedelta(days=count) for count in ahead]
        return [Option(day.isoformat(), names.get(count) or f"{count} 天后", f"{day:%m-%d} {schedules.DAYS[day.weekday()]}") for count, day in zip(ahead, days)]

    return options


def _clock(actor, known) -> list[Option]:
    return [Option(text, text) for text in ("08:00", "08:30", "12:00", "17:00", "17:30")]


# ── 盯单、定时报 ──

_WATCHED = {
    WatchKind.ARRIVAL: (queries.purchase_arrivals, {}, _overdue_note("material")), WatchKind.RETURN: (queries.outsourcing_status, {}, _overdue_note("craft")),
    WatchKind.MATERIAL: (queries.material_shortages, {}, _overdue_note("material")),
}


def _watch_kinds(actor, known) -> list[Option]:
    return [Option(str(kind), watch.label) for kind, watch in watches.KINDS.items() if not watches.barred(actor, watch)]


def _to_watch(actor, known) -> list[Option]:
    kind = known["kind"]
    if kind in _WATCHED:
        query, args, note = _WATCHED[kind]
        with queries.full_rows(READ):
            found = _by_task(_rows(query(actor, args)), note)
    else:
        found = _task_options(visible_tasks(actor).exclude(status__in=[ProductionTaskStatus.COMPLETED, ProductionTaskStatus.CANCELLED]))
    already = set(Watch.objects.filter(employee=actor.employee, kind=kind, status=WatchStatus.ACTIVE).values_list("task_number", flat=True))
    return [row for row in found if row.value not in already]


def _reports(actor, known) -> list[Option]:
    mine = {row.what: schedules.when(row) for row in Schedule.objects.filter(employee=actor.employee, active=True)}
    return [Option(str(kind), schedules.LABELS[kind], f"现在是{mine[kind]}" if kind in mine else "") for kind in ScheduleKind.values if not schedules.barred(actor, kind)]


def _weekdays(actor, known) -> list[Option]:
    return [Option(day, day) for day in schedules.DAYS]


# ── 获客 ──


def _leads(pick: Callable[[Any], dict]):
    def options(actor, known):
        return [Option(name, name, " · ".join(filter(None, (f"{row.grade} 级" if row.grade else "", row.get_status_display())))) for name, row in pick(actor).items()]

    return options


def _letters(actor, known) -> list[Option]:
    return [Option(name, name, " · ".join(filter(None, (row.contact.title[:30], f"{timezone.localtime(row.created_at):%m-%d} 写的"))))
            for name, row in lead_tools.letters_by_name(actor).items()]


def _unfit_reasons(actor, known) -> list[Option]:
    return [Option(str(code), label) for code, label in UnfitReason.choices]


def _search_countries(actor, known) -> list[Option]:
    """搜索设置里的重点市场在前，再是他名单里客户最多的国家；一百多个国家不全列，别的打字。"""
    names = {row["value"]: row["zh"] for row in country_options()}
    his = lead_actions.visible(actor).exclude(country_code="").order_by().values("country_code").annotate(count=Count("pk", distinct=True)).order_by("-count", "country_code")
    known = dict.fromkeys([*SearchSettings.load().markets, *(row["country_code"] for row in his[:COUNTRIES_SHOWN]), *names])
    return [Option(names[code], names[code]) for code in known if code in names][:COUNTRIES_SHOWN]


def _search_kinds(actor, known) -> list[Option]:
    return [Option(row["name"], row["name"], "、".join(BUYER_TYPE_NAMES.get(word.lower(), word) for word in row["buyer_types"][:3])) for row in SearchSettings.load().guided_presets]


# ── 登记 ──

TASK_TYPED = "别的单，打单号"
NO_TASK = "没有能{}的生产任务，或你看不到。"
_REASON = {"kind": TEXT, "typed": "会写进单据给别人看"}


def _change(key: str, label: str, change: str, verb: str, options) -> Operation:
    return Operation(key, label, "change_task", (
        Field("task_numbers", "哪几张", options=options, many=True, typed=TASK_TYPED, nothing=NO_TASK.format(verb)), Field("reason", "原因", **_REASON),
    ), key, {"change": change}, batch="task_numbers")


def _work(key: str, label: str, change: str, covers: str, *fields: Field, submitted: bool = False, many: bool = False) -> Operation:
    which = Field("numbers", "哪几项" if many else "哪一项", options=_works(submitted=submitted), many=many, put=_every,
                  nothing="没有等你验收的工作。" if submitted else "没有还没做完的工作。")
    return Operation(key, label, "change_work", (which, *fields), covers, {"change": change}, batch="numbers" if many else "")


def _in_order(rows: list[Option]) -> list[dict]:
    return [{"name": row.value} for row in rows]


def _name(rows: list[Option]) -> str:
    return rows[0].label


_WHO = {"options": _people, "typed": "别的人，打名字", "put": _name, "nothing": "没有能派给的员工。"}

OPERATIONS = {operation.key: operation for operation in (
    Operation("form-purchase", "开采购单", "prepare_form", (
        Field("task_number", "哪张单", options=_to_buy, typed=TASK_TYPED, nothing=NO_TASK.format("下采购")),), DraftForm.PURCHASE, {"form": DraftForm.PURCHASE}),
    Operation("form-issue", "开领料单", "prepare_form", (
        Field("task_number", "哪张单", options=_to_issue, typed=TASK_TYPED, nothing=NO_TASK.format("领料")),
        Field("workshop", "领哪一道的料", options=_workshops, after=("task_number",), when=NAMED, nothing="这张单没有能领料的作业计划。")), DraftForm.ISSUE, {"form": DraftForm.ISSUE}),
    _change("task-pause", "暂停生产任务", "PAUSE", "暂停", _to_change("task-pause", ProductionTaskStatus.READY, ProductionTaskStatus.IN_PRODUCTION)),
    _change("task-resume", "恢复生产任务", "RESUME", "恢复", _to_change("task-resume", ProductionTaskStatus.PAUSED, note=_why_paused)),
    Operation("schedule-create", "建排产", "create_schedule", (
        Field("task_number", "哪张单", options=_to_schedule, typed=TASK_TYPED, nothing=NO_TASK.format("排产")),
        Field("crafts", "走哪几道工艺", options=_crafts, many=True, nothing="没有能选的工艺。"),
        *(Field(name, label, DATE, _days(3, 7, 14)) for name, label in MILESTONES)), "schedule-create", page="计划排产"),
    Operation("tube-create", "建喷塑外发单", "create_tube_order", (
        Field("task_number", "哪张单", options=_to_spray, typed=TASK_TYPED, nothing=NO_TASK.format("建喷塑外发单")),
        Field("parts", "哪几个部位", options=_parts, many=True, after=("task_number",), put=_in_order, nothing="这张单没有能发喷塑的部位。",
              skip=lambda actor: bool(tube_tools.ALL.search(" ".join(actor.said.words[-2:])))),
        Field("factory", "发去哪家", options=_factories, after=("task_number",), nothing="没有能做这道工艺的加工厂。"),
        Field("dispatch_date", "哪天发出", DATE, _days(0, 1, 2)), Field("return_date", "哪天回来", DATE, _days(3, 5, 7))), "tube-create"),
    Operation("work-create", "派工作", "assign_work", (
        Field("title", "做什么", TEXT, typed="一句话写清楚要他做什么"), Field("assignee", "派给谁", **_WHO), Field("due_date", "哪天要", DATE, _days(0, 1, 2, 3, 7))), "work-create"),
    _work("work-update", "改安排", "UPDATE", "work-update", Field("due_date", "改到哪天", DATE, _days(1, 2, 3, 7), when=NAMED, optional=True, aside="不改时间就不选"),
          Field("assignee", "换给谁", when=NAMED, beside="due_date", optional=True, aside="不换人就不选", **_WHO), Field("words", "原因", **_REASON)),
    _work("work-remind", "催办", "REMIND", "work-remind", many=True),
    _work("work-approve", "验收通过", "APPROVE", "work-verify", submitted=True, many=True),
    _work("work-return", "退回工作", "RETURN", "work-verify", Field("due_date", "改到哪天", DATE, _days(1, 2, 3, 7)), Field("words", "原因", **_REASON), submitted=True),
    Operation(lead_actions.SEARCH, "搜索客户", "start_search", (
        Field("countries", "找哪个国家的", options=_search_countries, many=True, typed="别的国家，打名字", nothing="没有能选的国家。"),
        Field("kind", "找哪一类客户", options=_search_kinds, typed="自己写一句，例如 做露营椅的批发商", nothing="没有能选的客户种类。")), lead_actions.SEARCH, page="全球猎手"),
    Operation(lead_actions.APPROVE, "批量通过开发信", "approve_letters", (
        Field("companies", "通过哪几家的", options=_letters, many=True, nothing="没有等你审核的标准开发信。"),), lead_actions.APPROVE, batch="companies"),
    Operation(lead_actions.UNFIT, "标不合适", "mark_leads", (
        Field("companies", "哪几家", options=_leads(lambda actor: lead_tools.companies_to_pick(actor, "", LetterStage.NO_EMAIL, LetterStage.FAILED, LetterStage.UNDELIVERED)), many=True, typed="别的公司，打全名", nothing="没有能标的客户。"),
        Field("reason", "为什么不合适", options=_unfit_reasons, nothing="没有能选的原因。"),
        Field("note", "写一句原因", TEXT, when=NAMED, typed="选“其他”要写")), lead_actions.UNFIT, {"change": "UNFIT"}, batch="companies"),
    Operation(lead_actions.RESTORE, "恢复客户", "mark_leads", (
        Field("companies", "哪几家", options=_leads(lambda actor: lead_tools.companies_to_pick(actor, unfit=True)), many=True, nothing="没有标过不合适的客户。"),), lead_actions.RESTORE, {"change": "RESTORE"}, batch="companies"),
    Operation(lead_actions.WRITE, "写开发信", "write_letters", (
        Field("companies", "给哪几家写", options=_leads(lead_tools.not_written), many=True, typed="别的公司，打全名", nothing="没有还没写过开发信的客户。"),), lead_actions.WRITE, batch="companies"),
    Operation("watch", "盯单", "watch", (
        Field("kind", "盯什么", options=_watch_kinds, nothing="没有你能盯的内容。"),
        Field("task_number", "哪张单", options=_to_watch, after=("kind",), typed=TASK_TYPED, nothing="没有能盯的：都到齐了，或者已经在盯了。")), "watch", {"action": "START"}),
    Operation("schedule", "定时报", "schedule", (
        Field("what", "报什么", options=_reports, nothing="没有你能定的内容。"), Field("time", "几点", TIME, _clock),
        Field("days", "哪几天", options=_weekdays, many=True, when=NAMED, beside="time", optional=True, aside="不选就是每天")), "schedule", {"action": "SET"}),
)}


def operation_of(tool: str, args: dict) -> Operation | None:
    return next((row for row in OPERATIONS.values() if row.tool == tool and row.fixed.items() <= args.items()), None)


def options_of(actor, wanted: Field, known: dict) -> list[Option]:
    rows = wanted.options(actor, known) if wanted.options else []
    if wanted.kind == CHOICE and not rows and not wanted.optional:
        raise ValidationError(wanted.nothing)
    return rows
