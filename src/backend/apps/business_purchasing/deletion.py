"""录错了就删，真删。连着的付款、出货、发票、合同一起删，删了什么记在操作记录里。

只有一道坎：财务已经登记付过款的，要能登记付款的人（财务、超级管理员）来删，免得付过的钱没人知道就没了。
"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from . import approvals, robot
from .lookup import find_or_404
from .models import BizAdjustment, BizOrder, BizSample, BizSupplier, BuyerCompany, PaymentStatus, RobotEvent, SampleRefund
from .orders import lock_order
from .permissions import CHANGE_ORDER, PAY, can, visible_samples
from .pricing import order_totals


def may_delete(request, payments):
    return can(request, PAY) or not any(row.status == PaymentStatus.PAID for row in payments)


def _check_paid(request, payments, what):
    if not may_delete(request, payments):
        raise PermissionDenied(f"{what}已经付过款，要财务或超级管理员来删。")


def _payments(rows):
    return [{"kind": row.kind, "status": row.status, "amount": str(row.amount), "paid_on": str(row.paid_on or "")} for row in rows]


def _audit(request, object_type, pk, before):
    write_audit_log(object_type=object_type, object_id=pk, action="DELETE", actor_employee=request.employee, before_data=before, request=request)


@transaction.atomic
def delete_order(request, pk):
    """返回要告诉他的话；没有就是空的。"""
    order = lock_order(request, pk, CHANGE_ORDER)
    require_matching_etag(request, order)
    payments = list(order.payments.all())
    _check_paid(request, payments, "这张订单")
    notice = "".join(filter(None, dict.fromkeys(approvals.revoke_for_delete(payment) for payment in payments)))
    offsets = list(order.adjustments.filter(sample__isnull=False).values_list("sample_id", flat=True))
    _audit(request, "BIZ_ORDER", order.pk, {
        "order_no": order.order_no, "status": order.status, "supplier": order.supplier.full_name if order.supplier else "",
        "amount": str(order_totals(order)["amount"]), "products": [product.name for product in order.products.all()],
        "contracts": order.contracts.count(), "payments": _payments(payments),
        "shipments": [{"shipped_on": str(row.shipped_on), "quantity": row.quantity} for row in order.shipments.all()],
        "invoices": [{"received_on": str(row.received_on), "amount": str(row.amount)} for row in order.invoices.all()],
        "adjustments": [{"kind": row.kind, "amount": str(row.amount), "reason": row.reason} for row in order.adjustments.all()]})
    for rows in (order.payments, order.shipments, order.invoices, order.adjustments, order.contracts):
        rows.all().delete()
    # 抵在这张订单上的样品费没处抵了，回到待退
    BizSample.objects.filter(pk__in=offsets).update(refund=SampleRefund.WAITING, refund_due_on=timezone.localdate(), refunded_on=None, updated_at=timezone.now())
    order.delete()
    return notice


@transaction.atomic
def delete_sample(request, pk):
    find_or_404(visible_samples(request, CHANGE_ORDER), "张样品单", pk=pk)
    sample = BizSample.objects.select_for_update().get(pk=pk)
    require_matching_etag(request, sample)
    payments = list(sample.payments.all())
    _check_paid(request, payments, "这张样品单的样品费")
    offset = BizAdjustment.objects.filter(sample=sample).select_related("order").first()
    if offset:
        BizOrder.objects.select_for_update().get(pk=offset.order_id)
    _audit(request, "BIZ_SAMPLE", sample.pk, {
        "sample_no": sample.sample_no, "name": sample.name, "supplier": sample.supplier.full_name if sample.supplier else "",
        "fee": str(sample.fee or ""), "refund": sample.refund, "offset_order": offset.order.order_no if offset else "", "payments": _payments(payments)})
    if offset:
        offset.delete()
    for payment in payments:
        if payment.status == PaymentStatus.APPROVED:  # 群里已经看到申请了，告诉他们不用付了
            robot.announce(payment, RobotEvent.WITHDRAWN, request.employee)
    sample.payments.all().delete()
    sample.delete()


def _refuse_if_used(found, what):
    used = "、".join(f"{count} 张{label}" for label, count in found if count)
    if used:
        raise Conflict(f"有 {used}用着这家{what}，不能删；先删掉那些单子，或者改成停用。")


@transaction.atomic
def delete_supplier(request, pk):
    supplier = find_or_404(BizSupplier.objects.select_for_update(), "家供应商", pk=pk)
    require_matching_etag(request, supplier)
    _refuse_if_used((("订单", supplier.orders.count()), ("样品单", supplier.samples.count())), "供应商")
    _audit(request, "BIZ_SUPPLIER", supplier.pk, {"full_name": supplier.full_name, "short_name": supplier.short_name,
                                                  "contact": supplier.contact, "phone": supplier.phone})
    supplier.delete()


@transaction.atomic
def delete_buyer(request, pk):
    buyer = find_or_404(BuyerCompany.objects.select_for_update(), "家购货单位", pk=pk)
    require_matching_etag(request, buyer)
    _refuse_if_used((("订单", BizOrder.objects.filter(buyer=buyer).count()),), "购货单位")
    _audit(request, "BIZ_BUYER_COMPANY", buyer.pk, {"full_name": buyer.full_name})
    buyer.delete()
