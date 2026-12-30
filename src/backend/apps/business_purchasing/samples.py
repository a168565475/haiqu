"""样品单：登记、样品费退没退、抵货款。"""
from django.db import transaction
from django.db.models import Max, OuterRef, Q, Subquery
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from .files import claim_file
from .idempotency import claim
from .lookup import find_or_404
from .models import AdjustmentKind, BizAdjustment, BizOrder, BizPayment, BizSample, OrderStatus, PaymentStatus, SampleRefund
from .orders import order_no_text
from .payments import OPEN
from .permissions import CHANGE_ORDER, sees_supplier, visible_orders, visible_samples
from .records import _check_money

PLAIN = ("supplier", "purchaser", "salesperson", "name", "quantity", "fee", "ordered_on", "due_on", "is_ordered", "refund", "refunded_on",
         "remark", "model_no", "coating", "packing", "specification", "print_note")
NEEDS_PAID = {SampleRefund.WAITING, SampleRefund.REFUNDED, SampleRefund.OFFSET}


def loaded(queryset):
    paid = BizPayment.objects.filter(sample=OuterRef("pk"), status=PaymentStatus.PAID).order_by().values("sample").annotate(day=Max("paid_on"))
    return queryset.annotate(fee_paid_on=Subquery(paid.values("day"))).select_related(
        "supplier", "purchaser", "salesperson", "created_by", "offset__order").prefetch_related("images", "payments__applied_by", "payments__receipts", "payments__robot_messages")


def sample_list(request, filters):
    rows, known = loaded(visible_samples(request)), sees_supplier(request)
    if q := filters.get("q"):
        found = Q(sample_no__icontains=q) | Q(name__icontains=q)
        if known:
            found |= Q(supplier__full_name__icontains=q) | Q(supplier__short_name__icontains=q) | Q(supplier__pinyin__contains=q.lower())
        rows = rows.filter(found)
    for name in (*(["supplier"] if known else []), "purchaser", "salesperson"):
        if filters.get(name):
            rows = rows.filter(**{name: filters[name]})
    if ordered := filters.get("ordered"):
        rows = rows.filter(**{"YES": {"is_ordered": True}, "NO": {"is_ordered": False}, "OPEN": {"is_ordered__isnull": True}}[ordered])
    if filters.get("refund"):
        rows = rows.filter(refund=filters["refund"])
    if fee := filters.get("fee"):
        rows = rows.filter(fee__gt=0, fee_paid_on__isnull=True) if fee == "UNPAID" else rows.filter(fee_paid_on__isnull=False)
    return rows.order_by("-created_at", "-id")


def _audit(request, sample, action):
    write_audit_log(object_type="BIZ_SAMPLE", object_id=sample.pk, action=action, actor_employee=request.employee, request=request, after_data={
        "sample_no": sample.sample_no, "name": sample.name, "fee": str(sample.fee or ""), "is_ordered": sample.is_ordered, "refund": sample.refund})


def _offset(request, sample, order_id):
    """抵货款就是在那张订单上记一笔负的；不抵了就去掉。"""
    current = BizAdjustment.objects.filter(sample=sample).first()
    wanted = order_id if sample.refund == SampleRefund.OFFSET else None
    if current and current.order_id == wanted and current.amount == -sample.fee:
        return
    if sample.refund == SampleRefund.OFFSET and not wanted:
        raise ValidationError({"offset_order": "请选择抵哪张订单的货款。"})
    if wanted:
        find_or_404(visible_orders(request, CHANGE_ORDER), "张订单", pk=wanted)
    locked = {row.pk: row for row in BizOrder.objects.select_for_update().filter(
        pk__in=[pk for pk in (current and current.order_id, wanted) if pk]).order_by("pk")}
    if any(row.status != OrderStatus.ACTIVE for row in locked.values()):
        raise Conflict("只有进行中的订单能抵货款、能改抵的货款。")
    if current:
        current.delete()
    if wanted:
        order = locked[wanted]
        if order.supplier_id != sample.supplier_id:
            raise ValidationError({"offset_order": "这张订单不是同一家供应商。"})
        BizAdjustment.objects.create(order=order, kind=AdjustmentKind.SAMPLE_OFFSET, amount=-sample.fee, sample=sample,
                                     happened_on=sample.refunded_on or timezone.localdate(), reason=f"抵样品费 {sample.sample_no}", created_by=request.employee)
    for order in locked.values():
        _check_money(order)


@transaction.atomic
def save_sample(request, data, pk=None):
    if pk is None:
        mutation, replayed = claim(request, "CREATE_SAMPLE")
        if replayed:
            return loaded(visible_samples(request)).get(pk=mutation.resource_id)
        sample = BizSample(pk=mutation.resource_id, created_by=request.employee)
        payment = None
    else:
        find_or_404(visible_samples(request, CHANGE_ORDER), "张样品单", pk=pk)
        sample = BizSample.objects.select_for_update().get(pk=pk)
        require_matching_etag(request, sample)
        payment = sample.payments.filter(status__in=[*OPEN, PaymentStatus.PAID]).first()
    if not sees_supplier(request):  # 供应商由采购来填，业务员存的时候原样留着
        data["supplier"] = sample.supplier
    if pk is not None:
        if payment and (data["fee"], data["supplier"] and data["supplier"].pk) != (sample.fee, sample.supplier_id):
            raise Conflict("样品费已经申请过，供应商和样品费不能改；要改请先撤回申请。")
    paid = bool(payment and payment.status == PaymentStatus.PAID)
    sample.sample_no = order_no_text(data["sample_no"])
    if not sample.sample_no:
        raise ValidationError({"sample_no": "请填写样品单编号。"})
    for name in PLAIN:
        setattr(sample, name, data[name].strip() if isinstance(data[name], str) else data[name])
    if not sample.is_ordered and sample.refund == SampleRefund.WAITING:
        sample.refund = SampleRefund.NONE
    # 下了单，样品费就该退；条件不满足的由人改成“不用退”
    if paid and sample.is_ordered and sample.refund == SampleRefund.NONE:
        sample.refund = SampleRefund.WAITING
    if sample.refund in NEEDS_PAID and not paid:
        raise ValidationError({"refund": "样品费还没付过，不用退。"})
    if sample.refund != SampleRefund.WAITING:
        sample.refund_due_on = None
    elif sample.refund_due_on is None:
        sample.refund_due_on = timezone.localdate()
    if sample.refund not in (SampleRefund.REFUNDED, SampleRefund.OFFSET):
        sample.refunded_on = None
    elif sample.refunded_on is None:
        sample.refunded_on = timezone.localdate()
    elif sample.refunded_on > timezone.localdate():
        raise ValidationError({"refunded_on": "返还日期不能晚于今天。"})
    sample.save()
    known = set(sample.images.values_list("pk", flat=True))
    sample.images.set([claim_file(request, file_id, "样品图片", known=known) for file_id in dict.fromkeys(data["image_ids"])])
    _offset(request, sample, data["offset_order"])
    _audit(request, sample, "UPDATE" if pk else "CREATE")
    return loaded(BizSample.objects).get(pk=sample.pk)


def offset_choices(request, sample):
    """能抵货款的订单：同一家供应商、进行中的。"""
    return visible_orders(request, CHANGE_ORDER).filter(supplier=sample.supplier_id, status=OrderStatus.ACTIVE).order_by("-created_at")[:50]
