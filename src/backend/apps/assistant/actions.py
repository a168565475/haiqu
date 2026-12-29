"""能在对话里办的事。每个操作登记一条：影响、能不能改回、去哪改回、受影响的单据、走哪条现有的执行代码。

现有接口的影响说明是按一类操作写的，用在单个操作上会误导，所以卡片一律用这里的说明。没登记的操作，管理员开不了，模型也看不见。
"""
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from importlib import import_module

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.access_control.module_policy import has_permission
from apps.assistant_api.factory_work import perform_work
from apps.assistant_api.write_actions import perform
from apps.assistant_api.write_catalog import OPERATIONS
from apps.production_tasks.models import ProductionTaskProduct, ProductionTaskStatus
from apps.workflow.factory_access import is_manager
from apps.workshop_config.models import Craft

from . import lead_actions
from .pages import as_page, outsourcing_path, schedule_path, task_path, work_path
from .tube_orders import tube_rows

PRODUCTION_TASK, FACTORY_WORK, OUTSOURCING, WAGE_SCHEME, PUNCH_REPORT = "PRODUCTION_TASK", "FACTORY_WORK", "OUTSOURCING", "WAGE_SCHEME", "PUNCH_REPORT"
WORK_STATUS = {"PENDING": "待接单", "IN_PROGRESS": "进行中", "BLOCKED": "遇到阻碍", "SUBMITTED": "待厂长验收", "COMPLETED": "已完成"}
PRIORITY = {"NORMAL": "普通", "HIGH": "高", "URGENT": "紧急"}
MOST = 20  # 一张卡最多几条
RESULT = "他提交的结果"  # 这一行是别人写的话，不再给模型看一遍


@dataclass(frozen=True)
class Wording:
    label: str
    impact: str  # 点了以后会怎样
    change_back: str  # 能不能改回，去哪改回
    final: bool = False  # 改不回来，卡片上醒目


@dataclass(frozen=True)
class Choice:
    key: str  # 交给执行代码的
    label: str  # 按钮上的字
    reason: bool = False  # 要写原因


@dataclass(frozen=True)
class Action:
    name: str
    label: str
    impact: str
    change_back: str
    record: str  # 受影响的单据类型，页面按它刷新
    allowed: Callable[[object], bool]  # 本人在 ERP 里能不能做
    run: Callable[..., dict]  # 预览和执行都走它：（本人，操作，单据编号，表单，防重复的键，凭证）
    rows: Callable[[dict, dict, dict], list[dict]]  # 卡片上“现在 → 之后”的几行
    path: Callable[[object, dict], str]  # 单据页面的地址：（单据编号，执行结果）
    undo: str = ""  # 反向操作；有的才给“撤回”
    choices: tuple[Choice, ...] = ()  # 看过就办的：卡上放单据的内容，点的是这几个按钮，不是“确认”
    told: Callable[[dict], str] = lambda result: ""  # 看过就办的，办完写在卡上的一句：（执行结果）
    picks: tuple[str, str] | None = None  # 确认之前能在卡上勾掉的：（卡上叫什么，参数里放在哪一项）
    vary: Callable[[dict], Wording | None] = lambda parameters: None  # 同一个操作，参数不同说法也不同
    private_rows: frozenset[str] = frozenset()  # 这几行只给页面看，不给模型
    follows: str = ""  # 跟着哪个操作开关，设置里不单独列
    then: Callable[[object, object, list], None] | None = None  # 一张卡办完以后再做的：（本人，那张卡，办成的几条）
    supported: Callable[[], bool] = lambda: True  # 正式站可能没有打开这个模块

    def wording(self, parameters: dict) -> Wording:
        return self.vary(parameters) or Wording(self.label, self.impact, self.change_back)


def row(name: str, after: str, before: str = "") -> dict:
    return {"name": name, "before": before, "after": after}


# ── 生产任务 ──


def _task_view():
    from apps.production_tasks.api.views import ProductionTaskViewSet

    return ProductionTaskViewSet


def _task_path(pk, result: dict) -> str:
    return task_path(pk)


def _on_task_page(page_action: str):
    """权限和范围照页面上做这件事的接口来。"""
    def run(actor, name, target_id, form, key, credential):
        with as_page(actor, _task_view(), page_action, f"本人没有{ACTIONS[name].label}的权限。"):
            return perform(actor, name, target_id, form, key, credential)

    return run


def _may(name: str):
    return lambda actor: has_permission(actor, OPERATIONS[name][0])


def _task_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    status = [ProductionTaskStatus(state["status"]).label for state in (after, before)]
    return [row("状态", *status), row("原因", parameters["reason"])]


# ── 排产 ──

MILESTONES = (("material_inbound_date", "材料入库"), ("metal_return_date", "金工回货"), ("sewing_return_date", "车缝回货"), ("finished_inbound_date", "成品入库"))


def _with_crafts(parameters: dict) -> dict:
    """卡上留着的工艺放进每个产品里。2026-12-29 以前的卡没有单独存这一项，照原来的。"""
    if "crafts" not in parameters:
        return parameters
    chosen = [row["value"] for row in parameters["crafts"] if row["on"]]
    return {"items": [{**item, "craft_ids": chosen} for item in parameters["items"]]}


def _schedule_facts(task_id, parameters: dict) -> dict:
    """卡片上要写给人看的产品、工艺和交期；只给看，不进签名。"""
    lines = {str(line.pk): line for line in ProductionTaskProduct.objects.filter(production_task_id=task_id).select_related("unit", "production_task")}
    items = _with_crafts(parameters)["items"]
    names = {row["value"]: row["label"] for row in parameters.get("crafts", [])} or {str(pk): name for pk, name in Craft.objects.values_list("pk", "name")}
    due = next(iter(lines.values())).production_task.delivery_date
    return {
        "products": [f"{' '.join(filter(None, (line.product_name_snapshot, line.specification_snapshot, line.color_name_snapshot)))}：{item['planned_quantity']}"
                     f"{line.unit_name}" + (f"（订单 {line.quantity}{line.unit_name}）" if item["planned_quantity"] != line.quantity else "")
                     for item in items for line in [lines[item["product_line_id"]]]],
        "crafts": "、".join(names[pk] for pk in items[0]["craft_ids"]), "delivery_date": due.isoformat()}


def _run_schedule(actor, name, target_id, form, key, credential):
    from apps.production_scheduling.api.views import ProductionScheduleViewSet

    with as_page(actor, ProductionScheduleViewSet, "create", f"本人没有{ACTIONS[name].label}的权限。"):
        result = perform(actor, name, target_id, {**form, "parameters": _with_crafts(form["parameters"])}, key, credential)
    if form["phase"] == "preview":
        result = {**result, "before": {**result["before"], **_schedule_facts(target_id, form["parameters"])}}
    return result


def _schedule_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    dates = parameters["items"][0]
    late = (date.fromisoformat(dates["finished_inbound_date"]) - date.fromisoformat(before["delivery_date"])).days
    status = [ProductionTaskStatus(value).label for value in (after["task_status"], before["task_status"])]
    return [row("任务状态", *status), *(row("产品", text) for text in before["products"]), *(row(label, dates[field]) for field, label in MILESTONES),
            row("交期", before["delivery_date"] + (f"，成品入库比交期晚 {late} 天" if late > 0 else "")), row("工艺", before["crafts"])]


# ── 厂长安排的工作 ──


def _run_work(actor, name, target_id, form, key, credential):
    credential.require_open(name)
    actor.action_trace = {"source": credential.source, **credential.trace}
    return perform_work(actor, name, {**form, **({"id": str(target_id)} if target_id else {})}, key, credential)


def _moment(value: str) -> str:
    return timezone.localtime(datetime.fromisoformat(value)).strftime("%Y-%m-%d %H:%M")


def _changed(name: str, before: dict, after: dict, field: str, show=str) -> list[dict]:
    if before.get(field) == after[field]:
        return []
    return [row(name, show(after[field]), show(before[field]) if field in before else "")]


def _create_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    rows = [row("负责人", after["assignee"]), row("截止时间", _moment(after["due_at"])), row("验收标准", after["criteria"])]
    if after["task_number"]:
        rows.append(row("生产任务", after["task_number"]))
    return rows + ([row("优先级", PRIORITY[after["priority"]])] if after["priority"] != "NORMAL" else [])


def _update_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    return [*(_changed("负责人", before, after, "assignee_id", lambda pk: (after if pk == after["assignee_id"] else before)["assignee"])),
            *_changed("截止时间", before, after, "due_at", _moment), *_changed("优先级", before, after, "priority", PRIORITY.get),
            row("原因", parameters["reason"])]


def _remind_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    return [row("负责人", after["assignee"]), row("现在", WORK_STATUS[before["status"]]), row("截止时间", _moment(after["due_at"])),
            row("催什么", parameters["note"])]


def _verify_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    returned = parameters["decision"] == "return"
    return [row("负责人", after["assignee"]), row(RESULT, before["result"]),
            row("状态", "退回给他补充" if returned else WORK_STATUS["COMPLETED"], WORK_STATUS[before["status"]]),
            *(_changed("截止时间", before, after, "due_at", _moment) if returned else []), row("意见", parameters["note"])]


def _update_wording(parameters: dict) -> Wording | None:
    if "assignee_id" not in parameters:
        return None
    return Wording("改安排", "换人后新负责人会收到通知，要重新接单。原负责人不会收到通知，要你另外说一声。", "不能撤回。要换回来就再改一次，他要重新接单。")


def _verify_wording(parameters: dict) -> Wording:
    if parameters["decision"] == "return":
        return Wording("退回工作", "他会收到通知，按新的截止时间补充后重新提交。", "不能撤回。他重新提交后你再验收。")
    return Wording("验收通过", "工作算完成，负责人会收到通知，到期不再催。不改生产任务和库存。", "验收通过后不能改回。", final=True)


def _work_supported() -> bool:
    return settings.FACTORY_WORK_ENABLED


def _work(name, label, impact, change_back, rows, **options) -> Action:
    return Action(name, label, impact, change_back, FACTORY_WORK, lambda actor: is_manager(actor, write=True), _run_work, rows, lambda pk, result: work_path(pk),
                  supported=_work_supported, **options)


LEAD_COMPANY, LETTERS, LEAD_SEARCH = "LEAD_COMPANY", "LEAD_LETTERS", "LEAD_SEARCH"
_SIGN_OFF = Wording("批量通过开发信", "只有标准五封。通过后排进发送队列，按发信设置里的时间和上限发，退订和退信的不发。信的内容不改。",
                    "要停，到「开发信审核」里点“停止”，还没发出去的会取消；已经发出去的收不回。", final=True)


def _sign_off(parameters: dict) -> Wording:
    """没放进这张卡的也写明，免得他以为全办了。"""
    left, supers = parameters.get("left"), parameters.get("supers")
    return replace(_SIGN_OFF, impact=_SIGN_OFF.impact + (f"一张卡最多 {MOST} 组，还有 {left} 组没有放进来，这批办完再说一次。" if left else "")
                   + (f"另有 {supers} 组超级开发信不在这张卡里，要到「开发信审核」逐封看。" if supers else ""))


_company_path = lambda pk, result: f"/outreach/companies?open={pk}"  # noqa: E731


def _later(name: str):
    """跑完来报一声，见 ``lead_notices.py``。"""
    def then(actor, proposal, items):
        from . import lead_notices

        getattr(lead_notices, name)(actor, proposal, items)

    return then


def _in(module: str):
    """这几个文件要用这里的登记，只能用到时再取。"""
    def of(name: str):
        return lambda *args: getattr(import_module(f"{__package__}.{module}"), name)(*args)

    return of


_wage, _punch = _in("wage_tools"), _in("punch_tools")


def _moved(actor, name, target_id, form, key, credential):
    raise ValidationError("喷塑外发单改到「委外加工」页面上填了，请重新说一次，我带你去。")


ACTIONS = {action.name: action for action in (
    Action("task-pause", "暂停生产任务", "暂停期间不能领料、下采购、外发和成品入库；报工照常可以录。", "可以撤回，或到生产任务页面点“恢复任务”。",
           PRODUCTION_TASK, _may("task-pause"), _on_task_page("pause"), _task_rows, _task_path, undo="task-resume"),
    Action("task-resume", "恢复生产任务", "任务回到暂停前的状态，领料、下采购、外发和入库都恢复。", "可以撤回，或到生产任务页面点“暂停任务”。",
           PRODUCTION_TASK, _may("task-resume"), _on_task_page("resume"), _task_rows, _task_path, undo="task-pause"),
    Action("schedule-create", "建排产", "生成一张排产单，任务变成“生产中”，车间的作业计划里会出现；按通知设置提醒车间主任。不代表已经开工或入库。",
           "不能在这里撤回。要改回，到这张排产单的页面点“整单作废”，任务回到原来的状态。作废要有作废排产的权限，自己没有就找有权限的人。",
           PRODUCTION_TASK, _may("schedule-create"), _run_schedule, _schedule_rows,
           lambda pk, result: schedule_path(result["schedule_id"]) if result else task_path(pk), picks=("工艺", "crafts")),
    Action("wage-decide", "审核工价", "看过卡上的工序和单价，点“批准”或“退回”。规则和工价方案页一样：厂长批完转总经理，总经理批完当天生效；退回要写原因。",
           "批准以后要改，到「工价方案」点“变更”，重新审批；退回的，车间改完会重新提交。",
           WAGE_SCHEME, _wage("may_decide"), _wage("run_wage"), _wage("wage_rows"), _wage("wage_path"), told=_wage("wage_told"),
           choices=(Choice("RETURN", "退回", reason=True), Choice("APPROVE", "批准"))),
    Action("wage-hand-in", "工价交审批", "看过卡上的工序和单价，点“交审批”，厂长会收到通知。", "批完之前可以撤回。",
           WAGE_SCHEME, _wage("may_hand_in"), _wage("run_wage"), _wage("wage_rows"), _wage("wage_path"), told=_wage("wage_told"),
           choices=(Choice("SUBMIT", "交审批"),), private_rows=frozenset({"退回原因"})),
    Action("wage-withdraw", "撤回工价", "还没批完的，谁交的谁能撤回；撤回以后是草稿，改完再交。", "改完重新交审批就行。",
           WAGE_SCHEME, _wage("may_hand_in"), _wage("run_wage"), _wage("wage_rows"), _wage("wage_path"), told=_wage("wage_told"),
           choices=(Choice("WITHDRAW", "撤回"),), follows="wage-hand-in"),
    Action("punch-submit", "核实打卡报工", "卡上列出这张单这一天每个人报了多少，数不对的在卡上改，看过点“整单提交”，就算进报工记录和工资。",
           "报错了，用「报工记录」里的改报工、删报工。", PUNCH_REPORT, _punch("may_submit"), _punch("run_punch"), _punch("punch_rows"), _punch("punch_path"),
           told=_punch("punch_told"), choices=(Choice("CONFIRM", "整单提交"),)),
    Action("tube-create", "建喷塑外发单", "", "", OUTSOURCING, lambda actor: False, _moved, tube_rows, lambda pk, result: outsourcing_path(pk),
           supported=lambda: False),  # 2026-12-29 改成带去页面填，不再出新卡；留着是为了以前的卡还看得见
    _work("work-create", "派工作", "他会收到通知，要先接单，做完提交结果由你验收；到期没提交会提醒你们两个。不改生产任务和排产。",
          "派出去以后不能撤掉，只能改时间、换人，或等他提交后验收。", _create_rows),
    _work("work-update", "改安排", "负责人会收到通知，到期提醒按新的来。", "不能撤回。要改回来就再改一次，负责人会再收到一次通知。", _update_rows, vary=_update_wording),
    _work("work-remind", "催办", "给负责人发一次催办，截止时间不变。", "发出去就收不回。", _remind_rows),
    _work("work-verify", "验收工作", "通过后这项工作算完成，不能改回；也可以退回让他补充。", "验收通过后不能改回。", _verify_rows, vary=_verify_wording),
    Action(lead_actions.SEARCH, "搜索客户", "在后台上网找客户，一般要几分钟到半小时，搜到的进客户列表。搜好了在 ERP 里告诉你。", "搜了就花钱、花次数，撤不了。",
           LEAD_SEARCH, lead_actions.allowed(lead_actions.SEARCH), lead_actions.perform, lead_actions.search_rows, lambda pk, result: "/outreach/search",
           private_rows=frozenset({lead_actions.COST}), then=_later("tell_when_found")),
    Action(lead_actions.APPROVE, _SIGN_OFF.label, _SIGN_OFF.impact, _SIGN_OFF.change_back,
           LETTERS, lead_actions.allowed(lead_actions.APPROVE), lead_actions.perform, lead_actions.approve_rows, lambda pk, result: f"/outreach/sequences/{pk}",
           private_rows=frozenset({lead_actions.EMAIL}), vary=_sign_off),
    Action(lead_actions.UNFIT, "标不合适", "不再给他写开发信，指令搜索下次避开同类。", "可以撤回，或到客户页面点“恢复”。",
           LEAD_COMPANY, lead_actions.allowed(lead_actions.UNFIT), lead_actions.perform, lead_actions.unfit_rows, _company_path, undo=lead_actions.RESTORE),
    Action(lead_actions.RESTORE, "恢复客户", "去掉“不合适”，又可以给他写开发信。", "要改回，再标一次不合适。",
           LEAD_COMPANY, lead_actions.allowed(lead_actions.RESTORE), lead_actions.perform, lead_actions.restore_rows, _company_path, follows=lead_actions.UNFIT),
    Action(lead_actions.WRITE, "写开发信", "每家挑一个最合适的人，在后台写标准五封，写好了等你审核，不会自己发出去。写好了在 ERP 里告诉你。",
           "写好以后不想发，到「开发信审核」里点“放弃”。",
           LEAD_COMPANY, lead_actions.allowed(lead_actions.WRITE), lead_actions.perform, lead_actions.write_rows, _company_path, then=_later("tell_when_written")),
)}


# 办事题库里写着“要有什么才考得了”，除了操作名，还有这些；做到哪一段就加到哪一段。
FEATURES: frozenset[str] = frozenset({"batch", "todo"})


def supported_actions() -> dict[str, Action]:
    return {name: action for name, action in ACTIONS.items() if action.supported()}


def open_actions(names) -> list[str]:
    """管理员开放的，而且现在的程序还支持。跟着别的操作走的，那个开了它就开。"""
    return [name for name, action in supported_actions().items() if (action.follows or name) in set(names)]
