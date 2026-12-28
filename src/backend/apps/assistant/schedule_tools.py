"""建排产的确认卡。能排哪些任务、能选哪些工艺，都照排产页面自己的接口；这里只核对是不是他说的。"""
import re

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.production_tasks.selectors import accessible_production_tasks
from apps.production_tasks.workflow import schedulable_task_statuses

from .action_tools import Intent, can_any, check, offer
from .actions import MILESTONES
from .memory import plain
from .pages import GoToPage, Missing, as_page
from .spoken import knows_material, knows_task, said_dates, said_numbers
from .tool_queries import Found

CREATE = Intent("schedule-create", "建排产", re.compile(
    "排产|排上|排一|排进|排单|排.{0,4}计划|上计划|安排.{0,16}(生产|车间)|上线|投产|下到?车间|排了?吧?$"), re.compile("(不要|不用|先不|别|不能|暂不)(排|安排|投产|上线)"))
PAGE = "计划排产"


def can_schedule(actor) -> bool:
    return can_any(actor, [CREATE])


def _crafts(actor, names) -> list[str]:
    """他说的工艺，对到页面上能选的那几项。"""
    from apps.production_scheduling.api.views import ProductionScheduleViewSet

    with as_page(actor, ProductionScheduleViewSet, "options", "本人没有查看排产的权限。") as view:
        choices = {row["name"]: row["id"] for row in view.options(actor).data["data"]["crafts"]}
    listed = "、".join(choices)
    if not names:
        raise Missing("crafts", f"还缺走哪些工艺，先问他。能选的有：{listed}")
    found = {}
    for name in names:
        if not knows_material(actor.said, name) and not actor.said.picked(CREATE.action, "crafts", name):
            raise Missing("crafts", f"他没有说过工艺“{name}”，不要替他加。")
        matches = [choice for choice in choices if choice == name.strip()] or [choice for choice in choices if plain(name) in plain(choice)]
        if len(matches) != 1:
            raise Missing("crafts", f"工艺“{name}”" + (f"对得上几项：{'、'.join(matches)}，先问他是哪一项。" if matches else f"没有找到，先问他。能选的有：{listed}"),
                          f"工艺“{name}”{'对得上几项' if matches else '没有找到'}。")
        found[matches[0]] = choices[matches[0]]
    return list(found.values())


def _dates(actor, args) -> dict[str, str]:
    missing = [(field, label) for field, label in MILESTONES if not args.get(field)]
    if missing:
        raise Missing(missing[0][0], f"还缺{'、'.join(label for _, label in missing)}的日期，一次问全。页面上这四个日期都必填，不要替他估。")
    known = {day.isoformat() for day in said_dates([*actor.said.words, actor.said.shown], timezone.localdate())}
    for field, label in MILESTONES:
        if args[field] not in known and not actor.said.picked(CREATE.action, field, args[field]):
            raise Missing(field, f"他没有说过{label}是 {args[field]}，先问他。")
    return {field: args[field] for field, _ in MILESTONES}


def _quantity(actor, lines, wanted) -> int | None:
    if wanted is None:
        return None
    if len(lines) != 1:
        raise GoToPage(f"这张任务有 {len(lines)} 个产品，只排一部分时要在页面上逐个填。", PAGE)
    if wanted not in said_numbers(actor.said.words):
        raise ValidationError(f"他没有说过排 {wanted}，不说就按订单数量全排。")
    return wanted


def create_schedule(actor, args) -> Found:
    from apps.production_scheduling.api.views import ProductionScheduleViewSet

    check(actor, CREATE)
    number = args.get("task_number", "").strip().upper()
    if not number:
        raise Missing("task_number", "还缺是哪张单，先问他。")
    if not knows_task(actor.said, number) and not actor.said.picked(CREATE.action, "task_number", number):
        raise Missing("task_number", f"他没有说过 {number}。请先告诉他是哪张单，等他确认。")
    with as_page(actor, ProductionScheduleViewSet, "create", "本人没有建排产的权限。"):
        task = accessible_production_tasks(actor).filter(archived_at=None, task_number=number).first()
    if task is None:
        raise ValidationError(f"没有查到生产任务 {number}，可能单号不对，或本人不能对它排产。")
    if task.production_schedules.filter(record_status="ACTIVE").exists():
        raise GoToPage(f"{number} 已经排过产了，现在是“{task.get_status_display()}”，不用再排。要改排产，", PAGE)
    if task.status not in schedulable_task_statuses():
        raise ValidationError(f"{number} 现在是“{task.get_status_display()}”，不能排产。")
    lines = list(task.products.order_by("line_number"))
    quantity = _quantity(actor, lines, args.get("quantity"))
    plan = {**_dates(actor, args), "craft_ids": _crafts(actor, args.get("crafts", []))}
    items = [{"product_line_id": str(line.pk), "planned_quantity": quantity or int(line.quantity), **plan} for line in lines]
    try:
        return offer(actor, CREATE, [(task.pk, task.task_number)], {"items": items})
    except ValidationError as exc:
        if isinstance(exc.detail, dict) and "start_waiver_reason" in exc.detail:
            raise GoToPage(f"{number} 的定金还没有登记到账，不能在这里排产。", PAGE, "不要问他放行原因。") from None
        raise
