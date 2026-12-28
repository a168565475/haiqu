"""盯单：他说“布到了告诉我”，程序替他看着，满足了通知一次就结束。

条件固定五种，由程序按现有查询判断，不问模型；只查不改。隔一阵看一遍的后台在 ``watch_runner.py``。
"""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.material_issues.models import OrderMaterialRequirement
from apps.production_tasks.dashboard import source_permissions
from apps.production_tasks.models import ProductionTaskStatus

from . import lead_notices, proposals
from . import tool_queries as queries
from .actions import ACTIONS
from .actor import read_only
from .flows.base import amount
from .models import Watch, WatchKind, WatchStatus
from .pages import Missing, _visible_outsourcing, visible_tasks
from .records import together
from .tool_queries import CLOSED, PAUSED, Found, paused_among

TESTING = "现在是管理员在用这位员工的身份测试，不能替他盯单。"
EVERY = timedelta(minutes=10)
LASTS = timedelta(days=30)
MOST = 20  # 每人同时最多盯几件
MOST_DAYS = 30


class Gone(Exception):
    """单据没了、他看不到了，或者再也等不到了：告诉他原因，不再盯。"""


class NotNow(Exception):
    """这一次查不了，过一会儿再看。"""


@dataclass(frozen=True)
class Kind:
    label: str
    query: str  # 靠哪项查询：他没有权限、管理员关了，都盯不了
    begin: Callable[[object, dict], tuple[str, dict]]  # （盯什么，现在的样子）；没有可盯的抛 ValidationError
    check: Callable[[object, Watch], str]  # 满足了返回怎么跟他说，没满足返回空


def _task(actor, number: str):
    return visible_tasks(actor).filter(task_number=number).first()


def _asked_task(actor, number: str):
    task = _task(actor, number)
    if task is None:
        raise ValidationError(f"没有查到生产任务 {number}，可能单号不对，或本人看不到。")
    return task


def _still_there(actor, watch: Watch):
    task = _task(actor, watch.task_number)
    if task is None:
        raise Gone(f"{watch.task_number} 查不到了，可能归档了，或你现在看不到")
    return task


# ── 采购到货 ──


def _arrival_begin(actor, args):
    found, scope = queries.arrivals(actor, {"task_numbers": [args["task_number"]], "keyword": args.get("material", ""), "status": "OPEN"})
    if not found:
        bought = queries.arrivals(actor, {"task_numbers": [args["task_number"]], "keyword": args.get("material", ""), "status": "ALL"})[0]
        if bought:
            raise ValidationError(f"{args['task_number']} 的{together(row['material'] for _, row in bought)}已经到齐了，不用盯，直接告诉他。")
        known = queries.ProductionTask.objects.filter(pk__in=scope, task_number=args["task_number"]).exists()
        raise ValidationError(f"{args['task_number']} 还没有下过这样的采购单，没有在等的到货。" if known else f"没有查到生产任务 {args['task_number']}，可能单号不对，或本人看不到。")
    return f"{args['task_number']} 的{together(row['material'] for _, row in found)}到齐", {"lines": [raw["purchase_order_line_id"] for raw, _ in found]}


def _arrival_check(actor, watch):
    wanted = set(watch.state["lines"])
    rows = [row for raw, row in queries.arrivals(actor, {"task_numbers": [watch.task_number], "status": "ALL"})[0] if raw["purchase_order_line_id"] in wanted]
    if not rows:
        raise Gone(f"{watch.what.removesuffix('到齐')}这笔采购查不到了，可能作废了，或你现在看不到")
    if any(row["not_received"] is None or row["not_received"] > 0 for row in rows):
        return ""
    totals = {}
    for row in rows:
        totals[row["unit"]] = totals.get(row["unit"], Decimal(0)) + (row["received"] or 0)
    checking = any(Decimal(row["waiting_quality_check"] or 0) for row in rows)
    return (f"{watch.what}了，一共 {'、'.join(amount(total, unit) for unit, total in totals.items())}" + ("，还在等质检" if checking else "")
            + (f"。另有 {len(wanted) - len(rows)} 笔查不到了" if len(rows) < len(wanted) else ""))


# ── 外发回货 ──


def _return_begin(actor, args):
    found, counts, notes = queries.outside(actor, {"task_numbers": [args["task_number"]], "factory": args.get("factory", "")})
    if counts is None:
        raise ValidationError((notes or ("外发暂时查不了。",))[0])
    found = [(order, row) for order, row in found if order["record_type"] == "TUBE"]
    if not found:
        waiting = _visible_outsourcing(actor).filter(product_line__production_task__task_number=args["task_number"], status="PENDING_DISPATCH").exists()
        raise ValidationError(f"{args['task_number']} 的外发单还没发出去，现在盯不了；发出去以后再说一次。" if waiting else f"{args['task_number']} 没有还没回齐的外发（车缝外协现在还盯不了）。")
    factories = together(name for _, row in found for name in row["factories"])
    return f"{args['task_number']} 的{together(row['craft'] for _, row in found)}回齐", {"orders": [order["id"] for order, _ in found], "factories": factories}


def _return_check(actor, watch):
    found, counts, _ = queries.outside(actor, {"task_numbers": [watch.task_number]})
    if counts is None:
        raise NotNow
    wanted = set(watch.state["orders"])
    if wanted & {order["id"] for order, _ in found}:
        return ""
    # 不在“没回齐”里，不等于回齐了：可能取消了，也可能他现在看不到了
    seen = dict(_visible_outsourcing(actor).filter(pk__in=wanted).values_list("pk", "status"))
    if not seen:
        raise Gone(f"{watch.what.removesuffix('回齐')}这张外发单查不到了，可能删了，或你现在看不到")
    left = set(seen.values()) - {"CANCELLED"}
    if not left:
        raise Gone(f"{watch.what.removesuffix('回齐')}这张外发单取消了")
    if left != {"COMPLETED"}:  # 发货数被更正，退回“待外发”了，还没有回齐
        return ""
    return f"{watch.what}了" + (f"（{watch.state['factories']}）" if watch.state.get("factories") else "")


# ── 生产任务状态、交期 ──


def _status_begin(actor, args):
    task, target = _asked_task(actor, args["task_number"]), args.get("status", "")
    if target and task.status == target:
        raise ValidationError(f"{task.task_number} 已经是{task.get_status_display()}了，不用盯。")
    if task.status in CLOSED:
        raise ValidationError(f"{task.task_number} 已经完成或取消，不会再变了。")
    what = f"{task.task_number} 变成{ProductionTaskStatus(target).label}" if target else f"{task.task_number} 的状态有变化"
    return what, {"status": task.status, "target": target}


def _status_check(actor, watch):
    task, target = _still_there(actor, watch), watch.state["target"]
    if target:
        if task.status == target:
            return f"{task.task_number} 已经是{task.get_status_display()}了"
        if task.status in CLOSED:
            raise Gone(f"{task.task_number} {task.get_status_display()}，等不到“{ProductionTaskStatus(target).label}”了")
        return ""
    return "" if task.status == watch.state["status"] else f"{task.task_number} 从{ProductionTaskStatus(watch.state['status']).label}变成了{task.get_status_display()}"


def _due_begin(actor, args):
    task, days = _asked_task(actor, args["task_number"]), args.get("days", 3)
    if task.status in CLOSED:
        raise ValidationError(f"{task.task_number} 已经完成或取消。")
    if not task.delivery_date:
        raise ValidationError(f"{task.task_number} 没有写交期，盯不了。")
    left = (task.delivery_date - timezone.localdate()).days
    if left <= days:
        raise ValidationError(f"{task.task_number} 交期是 {task.delivery_date}，{f'还有 {left} 天' if left >= 0 else f'已超期 {-left} 天'}，已经到了要提醒的时候，直接告诉他。")
    return f"{task.task_number} 交期前 {days} 天还没完工", {"days": days}


def _due_check(actor, watch):
    task = _still_there(actor, watch)
    if task.status in CLOSED:
        return f"{task.task_number} {task.get_status_display()}，不用再盯交期了"
    if not task.delivery_date:
        raise Gone(f"{task.task_number} 的交期被清空了，盯不了")
    left = (task.delivery_date - timezone.localdate()).days
    if left > watch.state["days"]:
        return ""
    when = f"{f'还有 {left} 天' if left else '今天'}要交（{task.delivery_date}）" if left >= 0 else f"已经超期 {-left} 天（{task.delivery_date} 交）"
    return f"{task.task_number} {when}，还没完工，现在是{task.get_status_display()}"


# ── 缺料 ──


def _shortages(actor, number: str, material: str) -> tuple[list[dict] | None, bool]:
    """（还缺的，有没有一部分算不出来）。BOM 改了还没确认时，那几行会从缺料里消失，不等于领齐了。"""
    data, notes = queries._section(actor, "material-shortages", {"task_numbers": [number]})
    gaps = data["shortages"]
    if gaps is None:
        return None, True
    words = queries._words(material)
    return [row for row in gaps["items"] if row["task_number"] == number and queries._has_words(words, row["material"])], any(note.startswith(f"{number}：") for note in notes)


def _issued(needs) -> dict[str, Decimal]:
    return {str(pk): inside + outside for pk, inside, outside in OrderMaterialRequirement.objects.filter(pk__in=list(needs)).values_list(
        "pk", "internal_issued_quantity", "outsourcing_issued_quantity")}


def _material_begin(actor, args):
    _asked_task(actor, args["task_number"])
    short, _ = _shortages(actor, args["task_number"], args.get("material", ""))
    if not short:
        raise ValidationError("缺料暂时查不了。" if short is None else f"{args['task_number']} 没有查到能核算的缺料，没有可盯的。")
    names, issued = together(row["material"] for row in short), _issued(row["requirement_id"] for row in short)
    # 每种料一共要领到多少：算不出缺口的时候，靠实际领了多少来认
    needs = {row["requirement_id"]: str(issued.get(row["requirement_id"], 0) + row["quantity"]) for row in short}
    return f"{args['task_number']} 缺的{names if args.get('material') else '料'}领齐", {"materials": names, "material": args.get("material", ""), "needs": needs}


def _material_check(actor, watch):
    task = _still_there(actor, watch)
    if task.status in CLOSED:
        raise Gone(f"{task.task_number} {task.get_status_display()}，不用再盯缺料了")
    short, partly = _shortages(actor, watch.task_number, watch.state["material"])
    if short is None:
        raise NotNow
    if not short:
        issued = _issued(watch.state["needs"])
        if any(issued.get(pk, 0) < Decimal(need) for pk, need in watch.state["needs"].items()):
            if partly:
                raise NotNow  # 没领够，只是现在算不出来
            return f"{watch.task_number} 原来缺的{watch.state['materials']}现在不缺了：不是领齐了，是用量改了，或这种料不用了"
    return "" if short else f"{watch.what}了" + ("" if watch.state["material"] else f"：{watch.state['materials']}")


KINDS: dict[str, Kind] = {
    WatchKind.ARRIVAL: Kind("采购到货", "purchase_arrivals", _arrival_begin, _arrival_check),
    WatchKind.RETURN: Kind("外发回货", "outsourcing_status", _return_begin, _return_check),
    WatchKind.STATUS: Kind("生产任务状态变化", "find_tasks", _status_begin, _status_check),
    WatchKind.DUE: Kind("交期前还没完工", "find_tasks", _due_begin, _due_check),
    WatchKind.MATERIAL: Kind("缺料解除", "material_shortages", _material_begin, _material_check),
}


def barred(actor, kind: Kind) -> str:
    """他现在盯不了这一类的原因；盯得了就是空的。"""
    from .tools import TOOLS

    tool = TOOLS[kind.query]
    if kind.query in actor.disabled:
        return f"管理员没有开放“{kind.label}”要用的查询"
    return "" if tool.allowed(actor, source_permissions(actor)[0]) else f"本人没有权限看“{kind.label}”要用的内容"


def look(actor, watch: Watch) -> str:
    """看一遍。满足了返回怎么跟他说，没满足返回空；再也等不到了抛 Gone。"""
    if report := lead_notices.REPORTS.get(watch.kind):
        with read_only():
            if not proposals.can_do(actor, report.action):
                raise Gone(f"你现在没有{ACTIONS[report.action].label}的权限，不再报了")
            return report.check(actor, watch)
    kind = KINDS[watch.kind]
    with read_only():
        if why := barred(actor, kind):
            raise Gone(f"{why}，盯不了了")
        text = kind.check(actor, watch)
        return text + f"。这张单现在{PAUSED}" if text and watch.kind not in (WatchKind.STATUS, WatchKind.DUE) and paused_among([watch.task_number]) else text


# ── 对话里 ──


def can_watch(actor, granted) -> bool:
    from .tools import TOOLS

    return any(kind.query not in actor.disabled and TOOLS[kind.query].allowed(actor, granted) for kind in KINDS.values())


def watch(actor, args) -> Found:
    if actor.tester_id is not None and not (actor.picks and args["action"] == "START"):
        raise ValidationError(TESTING)
    return {"START": _start, "LIST": _list, "STOP": _stop}[args["action"]](actor, args)


def _start(actor, args) -> Found:
    for field in ("kind", "task_number"):
        if not args.get(field, "").strip():
            raise Missing(field, "要写明盯哪一种（kind）和哪张生产任务单（task_number）。")
    args = {**args, "task_number": args["task_number"].strip().upper()}
    kind = KINDS[args["kind"]]
    with read_only():
        if why := barred(actor, kind):
            raise ValidationError(f"{why}，盯不了。")
        what, state = kind.begin(actor, args)
    if mine(actor).count() >= MOST:
        raise ValidationError(f"他已经盯满了，最多同时盯 {MOST} 件，要先取消几件。")
    if actor.tester_id is not None:
        raise ValidationError(TESTING)
    now = timezone.now()
    try:
        with transaction.atomic():
            made = Watch.objects.create(employee=actor.employee, turn_id=actor.turn_id, kind=args["kind"], task_number=args["task_number"], what=what[:200], state=state,
                                        next_at=now + EVERY, expires_at=now + LASTS)
    except IntegrityError:
        raise ValidationError(f"已经在盯“{what}”了，不用再盯一次。") from None
    return Found({"watching": what, "until": timezone.localdate(made.expires_at),
                  "how": "告诉他在盯什么、盯到哪天，等到了会在 ERP 里通知他一次，回答下面能取消。现在还没有等到，不要说已经到了"
                         + ("。还要说明：盯的是现在这几笔，以后新下的采购单不算" if args["kind"] == WatchKind.ARRIVAL else "")})


def his_own(query):
    """他自己要盯的；程序替他等搜索、写信跑完的不算。"""
    return query.filter(kind__in=list(KINDS))


def mine(actor):
    return his_own(Watch.objects.filter(employee=actor.employee, status=WatchStatus.ACTIVE))


def _list(actor, args) -> Found:
    rows = [{"task_number": row.task_number, "watching": row.what, "since": timezone.localdate(row.created_at), "until": timezone.localdate(row.expires_at)} for row in mine(actor)]
    return Found(rows, total=len(rows))


def _stop(actor, args) -> Found:
    number = args.get("task_number", "").strip().upper()
    if not number:
        raise ValidationError("要写明取消哪张生产任务单的（task_number）。")
    rows = mine(actor).filter(task_number=number, **({"kind": args["kind"]} if args.get("kind") else {}))
    stopped = [row.what for row in rows if stop(row)]
    if not stopped:
        raise ValidationError(f"没有在盯 {number}。")
    return Found({"stopped": stopped})


def stop(row: Watch) -> bool:
    now = timezone.now()
    return bool(Watch.objects.filter(pk=row.pk, status=WatchStatus.ACTIVE).update(status=WatchStatus.CANCELLED, finished_at=now, updated_at=now))


def renew(row: Watch) -> bool:
    now = timezone.now()
    return bool(Watch.objects.filter(pk=row.pk, status=WatchStatus.ACTIVE).update(expires_at=now + LASTS, reminded_at=None, updated_at=now))


def told_later(row: Watch) -> str:
    """下一问告诉模型后来怎样了。"""
    if row.status == WatchStatus.ACTIVE:
        return "还在盯，还没等到"
    return f"{timezone.localtime(row.finished_at):%m-%d %H:%M} {row.get_status_display()}" + (f"：{row.result}" if row.result else "")
