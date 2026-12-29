"""办事：AI 拟一张确认卡，本人点了才执行。

拟卡在后台程序里，用现有操作的预览算出改前改后和签名；确认在网页服务里，用同一份参数、同一个签名走现有的执行代码。
这里没有自己的写入口：查权限、对版本、验签名、记审计都在 ``assistant_api``，走哪一条见 ``actions.py`` 的 ``run``。
"""
import logging
from datetime import timedelta

from django.db import DatabaseError, transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.core.api.exceptions import Conflict

from . import ways
from .actions import ACTIONS, MOST, Wording, open_actions
from .actor import quick_locks
from .models import AssistantSettings, Proposal, ProposalItem, ProposalStatus

logger = logging.getLogger(__name__)
KEEP = timedelta(minutes=15)  # 和现有接口签名的有效期一样
TESTING = "现在是管理员在用这位员工的身份测试，不能替他办事。"
GONE = "没有找到这张单，或本人已经没有权限。"
BUSY = "这张单正被别人改着，请稍后重新准备。"
LATE = "这张卡过了 15 分钟，请重新准备。"
OPEN = (ProposalStatus.PRICING, ProposalStatus.WAITING)


class ProposalCredential:
    """站内的凭证：开放名单看智能体的设置，执行前卡本身已经锁住。"""

    source = "erp_assistant"

    def __init__(self, proposal: Proposal):
        self.issued_at = proposal.prepared_at
        self.trace = {"proposal_id": str(proposal.pk)}

    def require_open(self, action: str) -> None:
        if action not in enabled_actions():
            raise PermissionDenied("管理员没有开放这个操作。")

    def lock(self) -> None:
        """整张卡在 ``confirm`` 里锁着，同一时间只有一个人能执行。"""


def made_card(result) -> bool:
    """这次查询的结果里带了一张确认卡。跑流程时有该派的活才有卡，不能只看是哪个工具。"""
    data = (result or {}).get("data")
    return isinstance(data, dict) and "card" in data


def enabled_actions() -> list[str]:
    """管理员现在开放的操作；每次都从库里取，关掉马上生效。"""
    return open_actions(AssistantSettings.objects.values_list("enabled_actions", flat=True).first() or [])


def can_do(actor, name: str) -> bool:
    return ACTIONS[name].allowed(actor)


def reason_of(exc: Exception) -> str:
    if isinstance(exc, Http404):
        return GONE
    if isinstance(exc, DatabaseError):
        return BUSY
    detail = exc.detail
    while isinstance(detail, (dict, list)) and detail:
        detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
    return str(detail)[:300]


def _perform(actor, proposal: Proposal, item: ProposalItem, **form) -> dict:
    return ACTIONS[proposal.action].run(actor, proposal.action, item.target_id, {"parameters": item.parameters, **form},
                                       f"assistant:{proposal.pk}:{item.number}", ProposalCredential(proposal))


def _preview(actor, proposal: Proposal, item: ProposalItem) -> None:
    result = _perform(actor, proposal, item, phase="preview")
    item.before, item.after, item.confirmation = result["before"], result["after"], result["confirmation"]
    item.status, item.error, item.receipt = ProposalStatus.WAITING, "", {}
    item.save()


def _preview_all(actor, proposal: Proposal, items: list[ProposalItem]) -> None:
    """只有一条时，不能办就报错。几条时逐条来：不能办的写明原因留在卡上，不能勾；一条都不能办才报错。"""
    if len(items) == 1:
        return _preview(actor, proposal, items[0])
    for item in items:
        try:
            with transaction.atomic():
                _preview(actor, proposal, item)
        except (APIException, Http404, DatabaseError) as exc:
            item.status, item.error, item.confirmation = ProposalStatus.FAILED, reason_of(exc), ""
            item.save()
    if all(item.status == ProposalStatus.FAILED for item in items):
        raise ValidationError("；".join(f"{item.title}：{item.error}" for item in items))


def propose(actor, name: str, targets, *, turn_id=None, reverses: Proposal | None = None, by_request: bool = False) -> Proposal:
    """``targets`` 是（单据编号，单号，参数）。只算不改；算不出来就不留卡，原因交还给模型。``by_request`` 是本人明说要办的。"""
    if actor.tester_id is not None:
        raise ValidationError(TESTING)
    if len(targets) > MOST:
        raise ValidationError(f"一张卡最多 {MOST} 条，这里有 {len(targets)} 条。请他分几次办。")
    now = timezone.now()
    with quick_locks():
        proposal = Proposal.objects.create(employee=actor.employee, turn_id=turn_id, action=name, prepared_at=now, expires_at=now + KEEP,
                                           reverses=reverses, by_request=by_request)
        _preview_all(actor, proposal, [ProposalItem(proposal=proposal, number=number, target_id=target_id, title=title, parameters=parameters)
                                       for number, (target_id, title, parameters) in enumerate(targets, 1)])
    return proposal


def _again(actor, proposal: Proposal) -> None:
    """从现在起重新算 15 分钟，按存下的参数再预览一遍。"""
    proposal.prepared_at = timezone.now()
    proposal.expires_at, proposal.finished_at, proposal.status = proposal.prepared_at + KEEP, None, ProposalStatus.WAITING
    proposal.save()
    _preview_all(actor, proposal, list(proposal.items.all()))


# ── 本人在卡片上点 ──


def _locked(actor, pk) -> Proposal:
    return Proposal.objects.select_for_update().get(pk=pk, employee=actor.employee)


def expired(proposal: Proposal) -> bool:
    return proposal.status in OPEN and proposal.expires_at <= timezone.now()


def _carry_out(actor, proposal: Proposal, item: ProposalItem) -> None:
    from .tools import clean

    receipt = _perform(actor, proposal, item, phase="execute", confirmed=True, confirmation=item.confirmation)
    item.status, item.target_id = ProposalStatus.DONE, receipt["target_id"]  # 新建的单据执行后才有编号
    item.receipt = {**clean({key: receipt[key] for key in ("audit_id", "executed_at", "result")}),
                    "path": ACTIONS[proposal.action].path(item.target_id, receipt["result"])}


def _execute(actor, proposal: Proposal, item: ProposalItem) -> None:
    """一条一个保存点：出错时单据和审计一起回退，卡上写明没有执行。"""
    try:
        with transaction.atomic():
            _carry_out(actor, proposal, item)
    except (APIException, Http404, DatabaseError) as exc:
        item.status, item.error = ProposalStatus.FAILED, reason_of(exc)
    item.save()


def _finish(actor, proposal: Proposal, items: list[ProposalItem]) -> None:
    done = [item for item in items if item.status == ProposalStatus.DONE]
    proposal.status, proposal.finished_at = ProposalStatus.DONE if done else ProposalStatus.FAILED, timezone.now()
    proposal.save(update_fields=["status", "finished_at", "updated_at"])
    _afterwards(actor, proposal, done)
    if done:
        ways.carried_out(proposal)


def _choose(items: list[ProposalItem], chosen: list[int] | None) -> set[int]:
    """勾了哪几条。只有一条的卡不用勾；几条的必须带，而且只能是还能办的。"""
    ready = {item.number for item in items if item.status == ProposalStatus.WAITING}
    if chosen is None:
        if len(items) == 1:
            return ready
        raise ValidationError("请先勾选要办的。")
    if not chosen:
        raise ValidationError("一条都没有选。")
    if set(chosen) - ready:
        raise ValidationError("选的里面有不能办的，请刷新后重选。")
    return set(chosen)


def _pick(actor, proposal: Proposal, item: ProposalItem, picks: list[str]) -> None:
    """他在卡上勾掉了几样（排产的工艺）：换成他留下的，重新预览、重新签名。只能从卡上列着的里面留。"""
    name, field = ACTIONS[proposal.action].picks or ("", "")
    rows = item.parameters.get(field, [])
    if not name or set(picks) - {row["value"] for row in rows}:
        raise ValidationError("勾的里面有卡上没有的，请刷新后重选。")
    if not picks:
        raise ValidationError(f"至少留一样{name}。")
    item.parameters = {**item.parameters, field: [{**row, "on": row["value"] in picks} for row in rows]}
    _preview(actor, proposal, item)


def confirm(actor, pk, chosen: list[int] | None = None, picks: list[str] | None = None) -> Proposal:
    """本人点了确认。只认卡的编号、勾选的序号，和卡上留下的那几样，其余参数用拟卡时存下的那份。重复点看到同一个结果。"""
    with quick_locks():
        proposal = _locked(actor, pk)
        if proposal.status == ProposalStatus.DONE:
            return proposal
        if proposal.status not in OPEN:
            raise Conflict("这张卡已经取消或没有执行成，请重新准备。")
        if expired(proposal):
            raise Conflict(LATE)
        if ACTIONS[proposal.action].choices:
            raise Conflict("请点卡上的按钮。")
        items = list(proposal.items.all())
        if picks is not None:
            _pick(actor, proposal, items[0], picks)
        numbers = _choose(items, chosen)
        for item in items:
            if item.number in numbers:
                _execute(actor, proposal, item)
            elif item.status == ProposalStatus.WAITING:
                item.status = ProposalStatus.CANCELLED  # 没选
                item.save(update_fields=["status", "updated_at"])
        _finish(actor, proposal, items)
    return proposal


def decide(actor, pk, decision: dict) -> Proposal:
    """本人看过卡上的内容，点了卡上的一个按钮。``decision`` 里带着他看到的那一版，和现在的对不上就不办。

    办不成的整个退回，卡还在，原因给他看；不像 ``confirm`` 那样记成没有执行成。
    """
    with quick_locks():
        proposal = _locked(actor, pk)
        if proposal.status == ProposalStatus.DONE:
            return proposal
        if proposal.status not in OPEN or decision["decision"] not in {choice.key for choice in ACTIONS[proposal.action].choices}:
            raise Conflict("这张卡已经不能办了，请重新说一次。")
        if expired(proposal):
            raise Conflict(LATE)
        item = proposal.items.get()
        item.parameters = {**item.parameters, **decision}
        _preview(actor, proposal, item)
        _carry_out(actor, proposal, item)
        item.save()
        _finish(actor, proposal, [item])
    return proposal


def _afterwards(actor, proposal: Proposal, done: list[ProposalItem]) -> None:
    """办完以后再做的（跑完来报一声）。它做不成不影响已经办成的。"""
    then = ACTIONS[proposal.action].then
    if not then or not done:
        return
    try:
        with transaction.atomic():
            then(actor, proposal, done)
    except Exception:  # noqa: BLE001
        logger.exception("办完以后的事没有做成 proposal=%s", proposal.pk)


def cancel(actor, pk) -> Proposal:
    with quick_locks():
        proposal = _locked(actor, pk)
        if proposal.status == ProposalStatus.DONE:
            raise Conflict("已经执行了，不能取消。")
        proposal.status, proposal.finished_at = ProposalStatus.CANCELLED, timezone.now()
        proposal.save(update_fields=["status", "finished_at", "updated_at"])
    return proposal


def refresh(actor, pk) -> Proposal:
    """过期了，或没有执行成：按原来的参数重算一遍，再等他确认。他取消了的不能再拿出来用。"""
    with quick_locks():
        proposal = _locked(actor, pk)
        if proposal.status != ProposalStatus.FAILED and not expired(proposal):
            raise Conflict({ProposalStatus.DONE: "已经执行了，不用重新准备。", ProposalStatus.CANCELLED: "这张卡已经取消，要办请重新说一遍。"}.get(
                proposal.status, "这张卡还有效，直接点就行。"))
        _again(actor, proposal)
    return proposal


def undo(actor, pk) -> Proposal:
    """撤回是拟一张反向的卡，仍要本人确认。已经有一张等着的就用那张。"""
    with quick_locks():
        proposal = _locked(actor, pk)
        reverse = ACTIONS[proposal.action].undo
        if proposal.status != ProposalStatus.DONE or not reverse:
            raise Conflict("这件事不能在这里撤回。")
        waiting = [row for row in proposal.reversals.all() if row.status == ProposalStatus.WAITING and not expired(row)]
        if waiting:
            return waiting[0]
        if proposal.reversals.filter(status=ProposalStatus.DONE).exists():
            raise Conflict("已经撤回过了。")
        targets = [(item.target_id, item.title, {"reason": f"撤回：{item.parameters['reason']}"[:500]})
                   for item in proposal.items.filter(status=ProposalStatus.DONE)]
        return propose(actor, reverse, targets, turn_id=proposal.turn_id, reverses=proposal, by_request=True)


# ── 下一问告诉模型 ──


def wording(proposal: Proposal) -> Wording:
    """卡上的说法。同一张卡都是同一种操作、同一种决定，看第一条就行。"""
    item = next(iter(proposal.items.all()), None)
    return ACTIONS[proposal.action].wording(item.parameters if item else {})


def heading(proposal: Proposal) -> str:
    if proposal.action not in ACTIONS:
        return "这件事"
    items = list(proposal.items.all())
    able = [item for item in items if item.status != ProposalStatus.FAILED] if proposal.status in OPEN else items
    return f"{wording(proposal).label} {'、'.join(item.title for item in able)}"


def outcome_of(proposal: Proposal) -> str:
    """办成以后接着到谁了、哪天生效。只有审核类的有。"""
    action = ACTIONS.get(proposal.action)
    item = next(iter(proposal.items.all()), None)
    return action.told(item.receipt["result"]) if action and item and item.status == ProposalStatus.DONE and item.receipt else ""


def _told_each(proposal: Proposal) -> str:
    """几条的卡办完以后，逐条说成没成。"""
    told = {ProposalStatus.DONE: "执行了", ProposalStatus.CANCELLED: "他没有选，没有执行"}
    return "；".join(f"{item.title} {told.get(item.status) or f'没有执行成：{item.error}'}" for item in proposal.items.all())


def told_later(proposal: Proposal) -> str:
    label = heading(proposal)
    if expired(proposal):
        return f"{label}：过了 15 分钟，他没有确认，没有执行"
    if len(proposal.items.all()) > 1 and proposal.status in (ProposalStatus.DONE, ProposalStatus.FAILED):
        return f"{wording(proposal).label}，他点了确认：{_told_each(proposal)}"
    if proposal.status == ProposalStatus.DONE and (outcome := outcome_of(proposal)):
        return f"{label}：他在卡上点了。{outcome}"
    errors = "；".join(item.error for item in proposal.items.all() if item.error)
    return f"{label}：" + {
        ProposalStatus.PRICING: "他没有办，没有执行",  # 以前要填单价的卡
        ProposalStatus.WAITING: "他还没有确认，没有执行", ProposalStatus.DONE: "他已经确认，执行了",
        ProposalStatus.FAILED: f"他点了确认，但没有执行成：{errors}", ProposalStatus.CANCELLED: "他取消了，没有执行"}[proposal.status]
