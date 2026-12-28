"""获客的几件事怎么预览、怎么执行：开始搜索、通过标准开发信、标不合适（和恢复）、写标准开发信。

检查和执行都调获客自己的函数，页面上拦的这里一样拦。签名、防重复、审计和别的操作同一套做法；
信在预览以后被改过、放弃了、换了人管，那一条就不办，写明原因。这里没有发信的入口：通过只是排进发送队列。
"""
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from django.core import signing
from django.db import connection, transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.ai_gateway.money import yuan
from apps.assistant_api.models import ActionReceipt
from apps.assistant_api.write_actions import digest, preview_query
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.outreach import generation_queue, guided, search, sequences, super_letters, unfit, visibility
from apps.outreach.models import LeadCompany, LeadStatus, SearchSettings, Sequence, SequenceKind, SequenceStatus, UnfitReason
from apps.outreach.selectors import with_letter_stage

from .leads import clean_name

SALT = "assistant.leads"
SEARCH, APPROVE, UNFIT, RESTORE, WRITE = "lead-search", "letters-approve", "leads-unfit", "leads-restore", "letters-write"
SUPER = "超级开发信要逐封审核，不能整批通过，请到「开发信审核」里看。"


@dataclass(frozen=True)
class Plan:
    before: dict
    after: dict
    version: str  # 预览以后变了没有
    run: Callable[[], dict]


def visible(actor):
    return visibility.companies(LeadCompany.objects.filter(archived_at__isnull=True), actor)


def companies(actor):
    """带上开发信写到哪一步。"""
    return with_letter_stage(visible(actor))


def pending(actor):
    """他能审的、等着审核的；超级开发信也在里面，由调用的人分开。"""
    return visibility.sequences(Sequence.objects.filter(status=SequenceStatus.PENDING_REVIEW), actor)


def _one(query, pk, *, lock: bool):
    found = query.filter(pk=pk).first()
    if found is None:
        raise Http404
    if lock:  # 执行时先锁住再核对，核对完到执行之间别人改不了
        query.model.objects.select_for_update(of=("self",)).get(pk=pk)
        found = query.filter(pk=pk).first()
        if found is None:
            raise Http404
    return found


def _person(contact) -> str:
    """名字是网上或表格里来的，有的里面夹着邮箱、电话。"""
    return clean_name(contact.full_name, 80) or "没有写名字"


# ── 标不合适、恢复 ──


def _unfit(actor, pk, parameters, lock) -> Plan:
    company = _one(companies(actor), pk, lock=lock)
    if company.status == LeadStatus.DISQUALIFIED:
        raise ValidationError(f"已经标过不合适了（{company.get_unfit_reason_display() or '没有写原因'}）。")
    reason, note = parameters["reason"], parameters.get("note", "")
    unfit.check(company, reason, note)
    return Plan({"status": company.get_status_display()}, {"status": "不合适", "reason": UnfitReason(reason).label, "note": note}, etag_for_instance(company),
                lambda: {"reason": unfit.mark(company=company, reason=reason, note=note, employee=actor.employee).unfit_reason})


def _restore(actor, pk, parameters, lock) -> Plan:
    company = _one(companies(actor), pk, lock=lock)
    if company.status != LeadStatus.DISQUALIFIED:
        raise ValidationError(f"没有标不合适，现在是“{company.get_status_display()}”。")
    return Plan({"status": "不合适", "reason": company.get_unfit_reason_display()}, {"status": LeadStatus.NEW.label}, etag_for_instance(company),
                lambda: {"status": unfit.restore(company=company).status})


# ── 写标准开发信 ──


def _write(actor, pk, parameters, lock) -> Plan:
    company = _one(companies(actor), pk, lock=lock)
    batch = generation_queue.plan_batch([company])
    if not batch.contacts:
        raise ValidationError("已经生成过或正在生成开发信。" if batch.done else "没有邮箱，先补联系人邮箱。" if batch.no_email
                              else "邮箱这次不能发（退订、已有进行中的开发信、排除级或不合适）。")
    sequences.pick_mailbox(company.owner_employee or actor.employee)
    contact = batch.contacts[0]

    def run() -> dict:
        done = generation_queue.request_batch(companies=[company], employee=actor.employee)
        return {"contact_id": str(done.contacts[0].pk)}

    return Plan({}, {"to": _person(contact), "title": clean_name(contact.title, 80)}, digest([etag_for_instance(company), str(contact.pk)]), run)


# ── 通过标准开发信 ──


def _approve(actor, pk, parameters, lock) -> Plan:
    sequence = _one(visibility.sequences(Sequence.objects.select_related("contact__company", "mailbox", "template_set", "owner_employee"), actor), pk, lock=lock)
    if sequence.kind == SequenceKind.SUPER:
        raise ValidationError(SUPER)
    try:
        sequences.check_can_approve(sequence)
    except ValidationError as exc:  # 报错里带着收件邮箱；邮箱只在卡上那一行给页面看
        raise ValidationError(str(exc.detail["detail"][0]).replace(sequence.to_email, "收件人")) from None
    if super_letters.is_active_customer(sequence.contact.company, sequence.to_email):
        raise ValidationError("这家在「在合作客户」名单里，没有人逐封看过不能发。要发请到「开发信审核」里单独通过。")
    days = [day for day in sequence.template_set.day_offsets if day]
    after = {"to": _person(sequence.contact), "email": sequence.to_email,
             "set": sequence.template_set.name if sequence.template_set_id else "", "letters": sequence.drafts.count(), "days": days, "owner": sequence.owner_employee.display_name if sequence.owner_employee_id else ""}

    def run() -> dict:
        sequences.approve(sequence=sequence, actor_employee=actor.employee)
        return {"letters": after["letters"]}

    return Plan({"status": sequence.get_status_display()}, after, etag_for_instance(sequence), run)


# ── 开始搜索 ──


def search_request(raw: dict) -> dict:
    """和页面用同一个校验：每国条数、国家个数、词数、自己写一句的长度都在里面。"""
    from apps.outreach.api.search_views import GuidedSearchSerializer

    form = GuidedSearchSerializer(data=raw)
    form.is_valid(raise_exception=True)
    return dict(form.validated_data)


def _search(actor, pk, parameters, lock) -> Plan:
    request = search_request(parameters)
    planned = guided.plan(**request)
    guided.check_queue(len(planned.pieces), guided.waiting(actor.employee))
    limit = planned.channel.daily_limit
    rates, found = guided.cost_rates(), request["count"] * len(planned.request["markets"])
    after = {"text": planned.text, "channel": planned.channel.name, "times": len(planned.pieces), "left": max(limit - search.usage(planned.channel, timezone.now())["today"], 0) if limit else None,
             "cost": f"约 {yuan(rates['per_run'] * len(planned.pieces) + rates['per_company'] * found):.2f} 元"}

    def run() -> dict:
        runs = guided.start(employee=actor.employee, **request)
        return {"batch": str(runs[0].batch), "times": len(runs)}

    # 估的花费、今天还剩几次会变，不算“内容变了”
    return Plan({}, after, digest([planned.text, planned.channel.pk, len(planned.pieces)]), run)


@dataclass(frozen=True)
class Deed:
    permission: str
    plan: Callable[..., Plan]
    kind: str  # 审计里的单据类型


DEEDS = {
    SEARCH: Deed("outreach.add_searchrun", _search, "OUTREACH_SEARCH"),
    APPROVE: Deed("outreach.change_sequence", _approve, "OUTREACH_SEQUENCE"),
    UNFIT: Deed("outreach.change_leadcompany", _unfit, "OUTREACH_COMPANY"),
    RESTORE: Deed("outreach.change_leadcompany", _restore, "OUTREACH_COMPANY"),
    WRITE: Deed("outreach.add_sequence", _write, "OUTREACH_COMPANY"),
}


def allowed(name: str) -> Callable[[object], bool]:
    return lambda actor: has_permission(actor, DEEDS[name].permission)


@transaction.atomic
def perform(actor, name, target_id, form, key, credential) -> dict:
    """签名、对版本、防重复、记审计，和 ``assistant_api`` 里别的操作同一套规矩。"""
    credential.require_open(name)
    deed, parameters, executing = DEEDS[name], form["parameters"], form["phase"] == "execute"
    if not has_permission(actor, deed.permission):
        raise PermissionDenied("本人没有该 ERP 操作权限。")
    if executing:
        credential.lock()
    identity = digest([str(actor.employee.pk), credential.issued_at.isoformat(), key, name, str(target_id or ""), parameters])
    claims = _claims(form, identity) if executing else None
    if executing and (saved := ActionReceipt.objects.filter(actor=actor.employee, key=key).first()):
        if saved.confirmation_hash != digest(claims):
            raise Conflict("该幂等键已用于其他操作。")
        return {**saved.receipt, "replayed": True}
    SearchSettings.load()  # 第一次用时会建一行；预览里不许写，先建好
    with connection.execute_wrapper(preview_query):
        plan = deed.plan(actor, target_id, parameters, executing)
    proof = {"request": identity, "version": plan.version}
    if not executing:
        return {"before": plan.before, "after": plan.after, "confirmation": signing.dumps(proof, salt=SALT)}
    if claims != proof:
        raise Conflict("准备好以后这一条又有了变化，没有办。请重新准备一次。")
    result = plan.run()
    target = target_id or UUID(result["batch"])
    log = write_audit_log(object_type=deed.kind, object_id=target, action=name, actor_employee=actor.employee, before_data=plan.before,
                          after_data={"source": credential.source, "parameters": parameters, "result": result, **credential.trace}, request=actor)
    receipt = {"operation": name, "target_id": str(target), "applied": True, "replayed": False, "audit_id": str(log.pk),
               "executed_at": log.occurred_at.isoformat() if hasattr(log, "occurred_at") else timezone.now().isoformat(), "result": result}
    ActionReceipt.objects.create(actor=actor.employee, key=key, confirmation_hash=digest(proof), receipt=receipt)
    return receipt


def _claims(form, identity: str) -> dict:
    try:
        claims = signing.loads(form["confirmation"], salt=SALT, max_age=900)
    except signing.SignatureExpired as error:
        raise Conflict("确认已过期，请重新准备。") from error
    except signing.BadSignature as error:
        raise Conflict("确认凭据无效，请重新准备。") from error
    if claims["request"] != identity:
        raise Conflict("人员、参数、目标或幂等键发生变化。")
    return claims


# ── 卡片上的几行 ──

EMAIL, COST = "收件邮箱", "估计花费"  # 这两行只给页面，不给模型


def _row(name: str, after: str, before: str = "") -> dict:
    return {"name": name, "before": before, "after": after}


def unfit_rows(before, after, parameters) -> list[dict]:
    return [_row("状态", after["status"], before["status"]), _row("原因", after["reason"] + (f"：{after['note']}" if after["note"] else ""))]


def restore_rows(before, after, parameters) -> list[dict]:
    return [_row("状态", after["status"], f"{before['status']}（{before['reason']}）" if before["reason"] else before["status"])]


def write_rows(before, after, parameters) -> list[dict]:
    return [_row("写给", " · ".join(filter(None, (after["to"], after["title"])))), _row("写什么", "标准五封，写好了进「开发信审核」")]


def approve_rows(before, after, parameters) -> list[dict]:
    later = f"第 {'、'.join(map(str, after['days']))} 天" if after["days"] else ""
    return [_row("联系人", after["to"]), _row(EMAIL, after["email"]), *([_row("哪套信", after["set"])] if after["set"] else []), _row("第 1 封", "通过后马上排队，在对方的工作时间发"),
            *([_row("后面几封", later)] if later else []), *([_row("业务员", after["owner"])] if after["owner"] else [])]


def search_rows(before, after, parameters) -> list[dict]:
    return [_row("搜什么", after["text"]), _row("渠道", after["channel"]), _row("分几次搜", f"{after['times']} 次"),
            *([_row("今天的额度", f"还能查 {after['left']} 次网页，搜一次要查好几次")] if after["left"] is not None else []), _row(COST, after["cost"])]
