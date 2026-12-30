"""订单上的出货、发票、扣款加款、供应商退款。登记错了删掉重来，删之前的内容在操作记录里。"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from .files import claim_file
from .idempotency import claim
from .ledger import order_ledger
from .lookup import find_or_404
from .models import AdjustmentKind, BizAdjustment, BizInvoice, BizShipment, OrderStatus
from .orders import lock_order
from .permissions import FOLLOW_ORDER, PAY

MODELS = {"shipment": BizShipment, "invoice": BizInvoice, "adjustment": BizAdjustment, "refund": BizAdjustment}
LABELS = {"shipment": "出货", "invoice": "发票", "adjustment": "扣款加款", "refund": "供应商退款"}


def _rows(kind):
    rows = MODELS[kind].objects.all()
    if kind == "refund":
        return rows.filter(kind=AdjustmentKind.REFUND)
    return rows.exclude(kind=AdjustmentKind.REFUND) if kind == "adjustment" else rows


def can_record(order, kind="invoice"):
    """旧合同导进来就算完成的，出货和发票照样能补。"""
    return order.status == OrderStatus.ACTIVE or (bool(order.imported_from) and order.status == OrderStatus.COMPLETED and kind in ("shipment", "invoice"))


def _lock(request, pk, kind):
    order = lock_order(request, pk, PAY if kind == "refund" else FOLLOW_ORDER)
    allowed = order.status in (OrderStatus.ACTIVE, OrderStatus.CANCELLED) if kind == "refund" else can_record(order, kind)
    if not allowed:
        raise Conflict(f"订单{order.get_status_display()}，不能改{LABELS[kind]}。")
    return order


def _check_money(order):
    """已经申请、还没付的，不能比欠的还多。"""
    book = order_ledger(order.pk)
    if not book.cancelled and book.in_flight > max(book.owing, 0):
        raise ValidationError(f"还有 {book.in_flight:,.2f} 的付款申请没办完，比改完以后欠的 {book.owing:,.2f} 还多，请先撤回申请。")


def _audit(request, order, kind, action, row):
    values = {name: str(getattr(row, name)) for name in ("quantity", "amount", "shipped_on", "received_on", "happened_on", "reason", "note") if hasattr(row, name)}
    write_audit_log(object_type="BIZ_ORDER", object_id=order.pk, action=f"{action}_{kind.upper()}", actor_employee=request.employee,
                    after_data={"order_no": order.order_no, **values}, request=request)


@transaction.atomic
def add_record(request, pk, kind, data):
    order = _lock(request, pk, kind)
    mutation, replayed = claim(request, f"ADD_{kind.upper()}")
    if replayed:
        return
    data = dict(data)
    day = next(data[name] for name in ("shipped_on", "received_on", "happened_on") if name in data)
    if day > timezone.localdate():
        raise ValidationError("日期不能晚于今天。")
    file_ids = data.pop("file_ids", [])
    if kind == "shipment":
        batches = {row.pk: row for row in order.batches.all()}
        if batches and data["batch"] not in batches:
            raise ValidationError({"batch": "请选择是第几批。"})
        data["batch"] = batches.get(data["batch"])
    elif kind == "invoice" and not order.taxed:
        raise ValidationError("这张订单不含税，不用登记发票。")
    elif kind in ("adjustment", "refund"):
        data["kind"] = AdjustmentKind.REFUND if kind == "refund" else AdjustmentKind.ADJUST
    row = MODELS[kind].objects.create(pk=mutation.resource_id, order=order, created_by=request.employee, **data)
    if file_ids:
        row.files.set([claim_file(request, file_id, "发票", image=False) for file_id in file_ids])
    _check_money(order)
    _audit(request, order, kind, "ADD", row)


@transaction.atomic
def remove_record(request, pk, kind, record_id):
    order = _lock(request, pk, kind)
    row = find_or_404(_rows(kind).filter(order=order), f"条{LABELS[kind]}", pk=record_id)
    if getattr(row, "sample_id", None):
        raise Conflict("这是样品费抵的货款，请到样品单里改。")
    _audit(request, order, kind, "REMOVE", row)
    row.delete()
    _check_money(order)
