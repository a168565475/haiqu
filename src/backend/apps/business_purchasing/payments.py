"""付款：申请、审批、财务登记。钱由人在银行付，这里只记。

样品费不审批，申请了就等付款。定金、尾款照设置里的名单一级一级批，同一级一个人同意就到下一级；第一个批的人定用哪家公司付。
在设置里打开了钉钉审批的去钉钉里批（approvals.py），客户 2026-12-30 说不走钉钉，一直关着。

先锁订单或样品单，再锁付款，两个人同时申请尾款也不会超过欠的数。
"""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from . import approvals, robot
from .files import claim_file
from .idempotency import claim
from .ledger import order_ledger
from .lookup import find_or_404
from .models import BizApprover, BizOrder, BizPayment, BizPaymentDecision, BizSample, BizSupplier, BuyerCompany, OrderStatus, PaymentKind, PaymentStatus, RobotEvent, SampleRefund
from .notices import tell_payment
from .permissions import CHANGE_ORDER, PAY, PAYER_STEP, VIEW_ORDER, can, is_approver, listed_steps, require, sees_supplier, visible_orders, visible_samples
from .stages import reviewed
from .suppliers import set_first_account

OPEN = (PaymentStatus.PENDING, PaymentStatus.APPROVED)


def loaded(queryset):
    return queryset.select_related("order__supplier", "order__buyer", "sample__supplier", "applied_by", "decided_by", "paid_by", "approval", "payer").prefetch_related(
        "receipts", "decisions__employee", "order__products", "robot_messages")


def visible_payments(request, code=VIEW_ORDER):
    """审批人和财务看全部，别人看自己经手的单子上的。"""
    if can(request, PAY) or is_approver(request):
        return BizPayment.objects.all()
    return BizPayment.objects.filter(Q(order__in=visible_orders(request, code).values("pk")) | Q(sample__in=visible_samples(request, code).values("pk")))


def _audit(request, payment, action, **data):
    write_audit_log(object_type="BIZ_PAYMENT", object_id=payment.pk, action=action, actor_employee=request.employee, request=request, after_data={
        "kind": payment.kind, "status": payment.status, "amount": str(payment.amount),
        "order": str(payment.order_id or ""), "sample": str(payment.sample_id or ""), **data})


def order_warnings(kind, order, book):
    """不拦，只告诉审批人。"""
    found = []
    if kind == PaymentKind.BALANCE:
        if not book.shipped:
            found.append("还没登记出货")
        elif book.difference and not book.adjusted:
            found.append(f"出货比数量{'多' if book.difference > 0 else '少'} {abs(book.difference)}，没有登记扣款加款")
    return found


def _create(request, mutation, *, source, supplier_id, account, **values):
    if not sees_supplier(request):  # 审批单上写着打给谁
        raise PermissionDenied("付款由采购或客户经理申请。")
    if not supplier_id:
        raise ValidationError({"supplier": "还没填供应商，不能申请付款。"})
    supplier = BizSupplier.objects.select_for_update().get(pk=supplier_id)
    if account:
        set_first_account(request, supplier, account)
    if not supplier.account_number:
        raise ValidationError({"account": "这家供应商还没有收款账户，请先填上。"})
    payment = BizPayment.objects.create(
        pk=mutation.resource_id, applied_by=request.employee, **source, **values,
        payee={"name": supplier.full_name, "holder": supplier.account_holder, "bank": supplier.account_bank, "number": supplier.account_number})
    _audit(request, payment, "APPLY", warnings=payment.warnings)
    return payment


@transaction.atomic
def apply_for_order(request, pk, data):
    find_or_404(visible_orders(request, CHANGE_ORDER), "张订单", pk=pk)
    order = BizOrder.objects.select_for_update().get(pk=pk)
    mutation, replayed = claim(request, "APPLY_PAYMENT")
    if replayed:
        return
    if order.status != OrderStatus.ACTIVE:
        raise Conflict(f"订单{order.get_status_display()}，不能申请付款。")
    if not reviewed(order):
        raise Conflict("盖章合同审核通过以后，才能申请付款。")
    book = order_ledger(pk)
    if data["amount"] > book.available:
        waiting = f"，另有 {book.in_flight:,.2f} 已经申请" if book.in_flight else ""
        raise ValidationError({"amount": f"最多还能申请 {book.available:,.2f}{waiting}。"})
    form = approvals.ready_form()
    if form:
        approvals.check_applicant(request.employee)
    payment = _create(request, mutation, source={"order": order}, supplier_id=order.supplier_id, account=data["account"], kind=data["kind"], payer=order.buyer,
                      amount=data["amount"], note=data["note"].strip(), warnings=order_warnings(data["kind"], order, book),
                      channel=approvals.CHANNEL if form else "ERP")
    if form:
        approvals.submit(form, payment, order, book, request.employee)
    else:
        payment.step = next(iter(approval_steps()), 1)
        payment.save(update_fields=["step", "updated_at"])
        _tell_next(payment, request.employee)


@transaction.atomic
def apply_for_sample(request, pk, data):
    find_or_404(visible_samples(request, CHANGE_ORDER), "张样品单", pk=pk)
    sample = BizSample.objects.select_for_update().get(pk=pk)
    mutation, replayed = claim(request, "APPLY_SAMPLE_FEE")
    if replayed:
        return
    if not sample.fee:
        raise ValidationError({"fee": "还没填样品费，或者是免费的，不用申请。"})
    if sample.payments.exclude(status__in=[PaymentStatus.REJECTED, PaymentStatus.WITHDRAWN]).exists():
        raise Conflict("这张样品单的样品费已经申请过了。")
    payment = _create(request, mutation, source={"sample": sample}, supplier_id=sample.supplier_id, account=data["account"], kind=PaymentKind.SAMPLE,
                      amount=sample.fee, note=data["note"].strip(), status=PaymentStatus.APPROVED)
    robot.announce(payment, RobotEvent.APPLY, request.employee)
    _tell_next(payment, request.employee)


def _locked(request, pk, *, check_etag=True):
    found = find_or_404(visible_payments(request), "笔付款", pk=pk)
    if found.order_id:
        BizOrder.objects.select_for_update().get(pk=found.order_id)
    else:
        BizSample.objects.select_for_update().get(pk=found.sample_id)
    payment = BizPayment.objects.select_for_update().get(pk=pk)
    if check_etag:
        require_matching_etag(request, payment)
    return payment


def _expect(payment, status, action):
    if payment.status != status:
        raise Conflict(f"这笔付款{payment.get_status_display()}，不能{action}。")


def approval_steps():
    """{第几级: [批的人]}，照先后排好；一个人都没设的时候是空的，只有超级管理员能批。"""
    found = {}
    for row in BizApprover.objects.exclude(step=PAYER_STEP).select_related("employee").order_by("step", "created_at"):
        found.setdefault(row.step, []).append(row.employee)
    return found


def cashiers():
    return [row.employee for row in BizApprover.objects.filter(step=PAYER_STEP).select_related("employee").order_by("created_at")]


def _tell_next(payment, actor):
    """轮到谁办，就告诉谁：等审批的告诉这一级批的人，等付款的告诉付款的人，退回和付了的告诉申请人。"""
    what = f"{(payment.order.order_no if payment.order_id else payment.sample.sample_no)} 的{payment.get_kind_display()} {payment.amount:,.2f}"
    people, title = {
        PaymentStatus.PENDING: (approval_steps().get(payment.step, []), f"{what} 等你审批"),
        PaymentStatus.APPROVED: (cashiers(), f"{what} 可以付款了"),
        PaymentStatus.REJECTED: ([payment.applied_by], f"{what} 被退回了"),
        PaymentStatus.PAID: ([payment.applied_by], f"{what} 已经付了"),
    }[payment.status]
    body = f"{actor.display_name}：{payment.reason}" if payment.status == PaymentStatus.REJECTED else f"{payment.applied_by.display_name} 申请的"
    tell_payment(people, payment, title, body, skip=actor)


def may_decide(request, payment):
    """只有轮到的那一级能批；自己申请的自己不能批，超级管理员除外。"""
    if payment.status != PaymentStatus.PENDING or payment.channel != "ERP":
        return False
    return request.user.is_superuser or (payment.step in listed_steps(request) and payment.applied_by_id != request.employee.pk)


def record_decision(payment, *, approved, employee, reason="", external_id=""):
    """审批结果只从这里进来，不管是在 ERP 里点的还是以后钉钉传回来的。返回这次有没有生效。"""
    if payment.status != PaymentStatus.PENDING:
        return False
    payment.status = PaymentStatus.APPROVED if approved else PaymentStatus.REJECTED
    payment.decided_by, payment.decided_at, payment.reason = employee, timezone.now(), reason
    payment.external_id = external_id or payment.external_id
    payment.save()
    return True


@transaction.atomic
def decide(request, pk, *, approved, reason="", payer=None):
    payment = _locked(request, pk)
    _expect(payment, PaymentStatus.PENDING, "再审批")
    if payment.channel != "ERP":
        raise Conflict("这笔在钉钉里批，这里不能批。")
    if not may_decide(request, payment):
        mine = payment.step in listed_steps(request)
        raise PermissionDenied("自己申请的要由别人批。" if mine else "现在没轮到你批。" if is_approver(request) else "你不在审批人名单里。")
    if not approved and not reason.strip():
        raise ValidationError({"reason": "请填写退回的原因。"})
    if approved:
        payment.payer = BuyerCompany.objects.filter(pk=payer, is_disabled=False).first() if payer else payment.payer
        if payment.payer is None:
            raise ValidationError({"payer": "请选用哪家公司付。"})
    BizPaymentDecision.objects.create(payment=payment, step=payment.step, employee=request.employee, approved=approved, reason=reason.strip())
    later = [step for step in approval_steps() if step > payment.step] if approved else []
    if later:
        payment.step = later[0]
        payment.save()
    else:
        record_decision(payment, approved=approved, employee=request.employee, reason=reason.strip())
    _audit(request, payment, "APPROVE" if approved else "REJECT", reason=reason.strip(), step=payment.step, payer=payment.payer.short_name if payment.payer else "")
    _tell_next(payment, request.employee)


def may_withdraw(request, payment):
    if payment.status not in OPEN:
        return False
    source, pk = (visible_orders, payment.order_id) if payment.order_id else (visible_samples, payment.sample_id)
    return payment.applied_by_id == request.employee.pk or source(request, CHANGE_ORDER).filter(pk=pk).exists()


@transaction.atomic
def withdraw(request, pk):
    payment = _locked(request, pk)
    if payment.status not in OPEN:
        raise Conflict(f"这笔付款{payment.get_status_display()}，不能撤回。")
    if not may_withdraw(request, payment):
        raise PermissionDenied("只有申请人和这张单子的负责人能撤回。")
    if payment.status == PaymentStatus.PENDING and payment.channel == approvals.CHANNEL:
        approvals.revoke(payment, f"{request.employee.display_name} 在 ERP 里撤回了")
    payment.status = PaymentStatus.WITHDRAWN
    payment.save()
    _audit(request, payment, "WITHDRAW")
    robot.announce(payment, RobotEvent.WITHDRAWN, request.employee)


@transaction.atomic
def pay(request, pk, *, paid_on, file_ids):
    require(request, PAY)
    payment = _locked(request, pk)
    _expect(payment, PaymentStatus.APPROVED, "登记付款")
    if paid_on > timezone.localdate():
        raise ValidationError({"paid_on": "付款日期不能晚于今天。"})
    receipts = [claim_file(request, file_id, "回单", image=False) for file_id in file_ids]
    payment.status, payment.paid_on, payment.paid_by = PaymentStatus.PAID, paid_on, request.employee
    payment.save()
    payment.receipts.set(receipts)
    if payment.sample_id:
        BizSample.objects.filter(pk=payment.sample_id, is_ordered=True, refund=SampleRefund.NONE).update(
            refund=SampleRefund.WAITING, refund_due_on=timezone.localdate(), updated_at=timezone.now())
    _audit(request, payment, "PAY", paid_on=str(paid_on))
    robot.announce(payment, RobotEvent.PAID, request.employee)
    _tell_next(payment, request.employee)


def may_resend(request, payment):
    return bool(robot.failure(payment) or approvals.state(payment)[1]) and (can(request, PAY) or may_withdraw(request, payment))


def resend(request, pk):
    payment = find_or_404(loaded(visible_payments(request)), "笔付款", pk=pk)
    allowed = can(request, PAY) or may_withdraw(request, payment)
    if payment.sample_id:
        return robot.resend(request, payment, allowed=allowed)
    if not allowed:
        raise PermissionDenied("当前账号没有执行此操作的权限。")
    with transaction.atomic():
        payment = _locked(request, pk, check_etag=False)
        approvals.resend(payment, payment.order, order_ledger(payment.order_id))
        _audit(request, payment, "RESEND_TO_DINGTALK")


@transaction.atomic
def undo_payment(request, pk):
    """登记错了：回到等付款，重新登记。原来登记的内容在操作记录里。"""
    require(request, PAY)
    payment = _locked(request, pk)
    _expect(payment, PaymentStatus.PAID, "作废付款")
    if payment.order_id and payment.order.status == OrderStatus.COMPLETED:
        raise Conflict("订单已完成，请先重新打开订单。")
    if payment.sample_id:
        if payment.sample.refund in (SampleRefund.REFUNDED, SampleRefund.OFFSET):
            raise Conflict("这笔样品费已经退过或抵过货款，请先在样品单里改回来。")
        BizSample.objects.filter(pk=payment.sample_id, refund=SampleRefund.WAITING).update(
            refund=SampleRefund.NONE, refund_due_on=None, updated_at=timezone.now())
    _audit(request, payment, "UNDO_PAY", paid_on=str(payment.paid_on))
    # 订单取消以后作废的，不能再回到等付款
    cancelled = payment.order_id and payment.order.status == OrderStatus.CANCELLED
    payment.status = PaymentStatus.WITHDRAWN if cancelled else PaymentStatus.APPROVED
    payment.paid_on = payment.paid_by = None
    payment.save()
    payment.receipts.clear()
