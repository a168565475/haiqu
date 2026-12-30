"""订单整单保存、复制和状态变化。"""
from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from .files import claim_file, order_file_ids
from .idempotency import claim
from .ledger import order_ledger, with_ledger
from .lookup import find_or_404
from .models import (
    AttachmentUse, BizBatchQuantity, BizOrder, BizOrderAttachment, BizOrderBatch, BizOrderLine, BizOrderProduct,
    BizOrderProductImage, DeliveryKind, OrderStatus, PaymentTerm, ReviewStatus,
)
from .notices import tell
from .order_text import delivery_date
from .payment_terms import default_deposit
from .permissions import CHANGE_ORDER, FOLLOW_ORDER, ORDER_ROLES, can, visible_orders
from .phrases import order_phrases, remember
from .pricing import line_amount, order_totals
from .settings_services import clean_clauses, current_template

EDITABLE = {OrderStatus.DRAFT, OrderStatus.ACTIVE}
PLAIN_FIELDS = ("signed_on", "delivery_kind", "delivery_on", "delivery_days", "delivery_ready_on", "delivery_text",
                "payment_term", "payment_text", "taxed", "internal_note", "deposit_overridden")
REFERENCES = ("buyer", "supplier", *ORDER_ROLES)


def loaded(queryset):
    return with_ledger(queryset).select_related("buyer", "supplier", "created_by", "template_version", *ORDER_ROLES).prefetch_related(
        "products__images__file", "products__lines__color_image", "batches__quantities", "attachments__file")


def lock_order(request, pk, code=CHANGE_ORDER):
    """先按本人能不能改来找，找不到就当没有，不透露别人的单子。"""
    find_or_404(visible_orders(request, code), "张订单", pk=pk)
    return BizOrder.objects.select_for_update().get(pk=pk)


def order_no_text(value):
    return "".join(str(value or "").split()).upper()


def _audit(request, order, action, **data):
    write_audit_log(object_type="BIZ_ORDER", object_id=order.pk, action=action, actor_employee=request.employee,
                    after_data={"order_no": order.order_no, "status": order.status, **data}, request=request)


def _sync(existing, rows, build, label):
    """按 id 对上已有的，没 id 的新增，没列出来的删掉。返回按顺序排好的对象。"""
    current = {row.pk: row for row in existing}
    kept, result = set(), []
    for position, data in enumerate(rows):
        pk = data.get("id")
        if pk is not None and (pk not in current or pk in kept):
            raise ValidationError(f"{label}已经变了，请刷新后重试。")
        instance = current.get(pk)
        if instance is not None:
            kept.add(pk)
        result.append(build(instance, position, data))
    for pk, row in current.items():
        if pk not in kept:
            row.delete()
    return result


def _save_images(request, product, file_ids, known):
    files = [claim_file(request, pk, "产品图片", known=known) for pk in dict.fromkeys(file_ids)]
    current = {row.file_id: row for row in product.images.all()}
    for file_id, row in current.items():
        if file_id not in {file.pk for file in files}:
            row.delete()
    for position, file in enumerate(files):
        BizOrderProductImage.objects.update_or_create(product=product, file=file, defaults={"position": position})


def _save_products(request, order, products, known):
    lines_by_key = {}

    def build_product(instance, position, data):
        product = instance or BizOrderProduct(order=order)
        product.position, product.name = position, " ".join(data["name"].split())
        product.specs = [{"label": row["label"].strip(), "value": row["value"].strip()} for row in data["specs"]
                         if row["label"].strip() or row["value"].strip()]
        product.note, product.internal_note = data["note"].strip(), data["internal_note"].strip()
        product.save()
        _save_images(request, product, data["image_ids"], known)

        def build_line(line, line_position, row):
            line = line or BizOrderLine(product=product)
            line.position, line.color, line.is_sample = line_position, row["color"].strip(), row["is_sample"]
            line.quantity, line.cartons = row["quantity"], row["cartons"]
            line.unit_price = Decimal(0) if row["is_sample"] else row["unit_price"]
            line.amount = line_amount(line.quantity, line.unit_price)
            line.color_image = claim_file(request, row["color_image_id"], "色卡图", known=known) if row["color_image_id"] else None
            line.save()
            lines_by_key[row["key"]] = line
            return line

        _sync(product.lines.all(), data["lines"], build_line, "颜色行")
        return product

    _sync(order.products.all(), products, build_product, "产品")
    return lines_by_key


def _save_batches(order, batches, lines_by_key):
    def build_batch(instance, position, data):
        batch = instance or BizOrderBatch(order=order)
        batch.position, batch.delivery_on, batch.note = position, data["delivery_on"], data["note"].strip()
        batch.save()
        batch.quantities.all().delete()
        quantities = {key: value for key, value in data["quantities"].items() if value}
        if unknown := set(quantities) - set(lines_by_key):
            raise ValidationError(f"第{position + 1}批里有不存在的颜色行：{sorted(unknown)[0]}")
        BizBatchQuantity.objects.bulk_create(
            BizBatchQuantity(batch=batch, line=lines_by_key[key], quantity=value) for key, value in quantities.items())
        return batch

    return _sync(order.batches.all(), batches, build_batch, "批次")


def _save_attachments(request, order, rows, known):
    wanted = {row["file_id"]: row["use"] for row in rows}
    signed = order.attachments.filter(use=AttachmentUse.SIGNED)
    order.attachments.exclude(use=AttachmentUse.SIGNED).exclude(file_id__in=wanted).delete()
    for position, (file_id, use) in enumerate(wanted.items()):
        if use == AttachmentUse.SIGNED or signed.filter(file_id=file_id).exists():
            raise ValidationError("盖章合同请在订单详情里传。")
        # 印在合同后面的只能是图片，PDF 只能存档
        file = claim_file(request, file_id, "印在合同后面的附件" if use == AttachmentUse.APPENDIX else "附件",
                          image=use == AttachmentUse.APPENDIX, known=known)
        BizOrderAttachment.objects.update_or_create(order=order, file=file, defaults={"use": use, "position": position})


def _check_payments(order, supplier_before):
    """申请过付款的单子，供应商不能换；改完总价，在途的申请不能比欠的还多。"""
    if order.supplier_id != supplier_before and order.payments.exclude(status__in=["REJECTED", "WITHDRAWN"]).exists():
        raise Conflict("这张订单已经申请过付款，供应商不能换。")
    book = order_ledger(order.pk)
    if book.in_flight and book.in_flight > book.owing:
        raise Conflict(f"还有 {book.in_flight:,.2f} 的付款申请没办完，比改完以后欠的 {book.owing:,.2f} 还多，请先撤回申请。")


def _keep_supplier(request, order, data):
    """供应商由采购来选；业务员存单子时，原来是谁还是谁。"""
    if can(request, FOLLOW_ORDER):
        return
    if data["supplier"] and data["supplier"].pk != order.supplier_id:
        raise ValidationError({"supplier": "供应商由采购来选。"})
    data["supplier"] = order.supplier


def _restart_review(request, order):
    """合同内容改了，原来盖的章、审的都不算了。"""
    from .contracts import contract_outdated
    if order.review != ReviewStatus.NONE and contract_outdated(order):
        order.review, order.review_reason, order.reviewed_by, order.reviewed_at = ReviewStatus.NONE, "", None, None
        order.save()
        _audit(request, order, "REVIEW_RESET")


def _check_not_blank(data):
    """合同编号、供货单位、品名一样都没有的，存了在列表里就是一条空的，认不出来。"""
    if not (order_no_text(data["order_no"]) or data["supplier"] or any(row["name"].strip() for row in data["products"])):
        raise ValidationError({"order_no": "还没填内容。先填合同编号、供货单位或品名，再保存。"})


@transaction.atomic
def save_order(request, data, pk=None):
    _check_not_blank(data)
    if pk is None:
        mutation, replayed = claim(request, "CREATE_ORDER")
        if replayed:
            return loaded(visible_orders(request)).get(pk=mutation.resource_id)
        order = BizOrder(pk=mutation.resource_id, created_by=request.employee)
    else:
        order = lock_order(request, pk)
        require_matching_etag(request, order)
        if order.status not in EDITABLE:
            raise Conflict(f"订单{order.get_status_display()}，不能再改。")
    creating = pk is None
    supplier_before, purchaser_before = order.supplier_id, order.purchaser_id
    _keep_supplier(request, order, data)
    known = set() if creating else order_file_ids(order)
    written = set() if creating else order_phrases(order)
    order.order_no = order_no_text(data["order_no"])
    for name in PLAIN_FIELDS:
        setattr(order, name, data[name])
    for name in REFERENCES:
        setattr(order, name, data[name])
    if order.status == OrderStatus.ACTIVE:
        missing = [label for name, label in (("order_no", "订单号"), ("buyer", "购货单位"), ("supplier", "供应商"),
                                             ("salesperson", "业务")) if not getattr(order, name)]
        if missing:
            raise ValidationError(f"合同已经生成过，{'、'.join(missing)}不能空。")
    # 没指定就用当前的条款；复制来的单子带着原来那一版，付款方式的句子也跟着那一版走
    order.template_version = data["template_version"] or current_template()
    order.clauses = clean_clauses(data["clauses"], draft=True) if data["clauses"] else (
        order.template_version.content["clauses"] if order.template_version else [])
    order.save()
    lines_by_key = _save_products(request, order, data["products"], known)
    is_batched = order.delivery_kind == DeliveryKind.BATCHES
    if shipped := order.batches.filter(shipments__isnull=False).exclude(
            pk__in=[row.get("id") for row in data["batches"] if row.get("id")] if is_batched else []).first():
        raise Conflict(f"第{shipped.position + 1}批已经登记过出货，不能去掉。")
    batches = _save_batches(order, data["batches"] if is_batched else [], lines_by_key)
    _save_attachments(request, order, data["attachments"], known)

    order = loaded(BizOrder.objects).get(pk=order.pk)
    if order.payment_term == PaymentTerm.OTHER:
        order.deposit_overridden, order.deposit_amount = False, data["deposit_amount"]
    elif order.deposit_overridden and data["deposit_amount"] is not None:
        order.deposit_amount = data["deposit_amount"]
    else:
        order.deposit_overridden = False
        order.deposit_amount = default_deposit(order.payment_term, order_totals(order)["amount"])
    if order.delivery_kind in (DeliveryKind.AFTER_READY, DeliveryKind.BATCHES):
        order.delivery_on = delivery_date(order, batches)
    order.save()
    if order.supplier_id and order.supplier_id != supplier_before:
        _audit(request, order, "CHOOSE_SUPPLIER")  # 进度线上“选供应商”是哪天，看这一条
    if not creating:
        _check_payments(order, supplier_before)
        _restart_review(request, order)
    remember(order_phrases(order) - written)
    _audit(request, order, "CREATE" if creating else "UPDATE", amount=str(order_totals(order)["amount"]))
    if order.supplier is None and order.purchaser_id != purchaser_before:
        tell([order.purchaser], order, "ASSIGN", f"{order.order_no or '新订单'} 等你选供应商", f"{request.employee.display_name} 建的", skip=request.employee, once=True)
    return loaded(BizOrder.objects).get(pk=order.pk)


CHANGES = {
    "complete": ({OrderStatus.ACTIVE}, OrderStatus.COMPLETED, False, "完成", FOLLOW_ORDER),
    "cancel": ({OrderStatus.ACTIVE}, OrderStatus.CANCELLED, True, "取消", CHANGE_ORDER),
    "reopen": ({OrderStatus.COMPLETED}, OrderStatus.ACTIVE, True, "重新打开", FOLLOW_ORDER),
}


@transaction.atomic
def change_status(request, pk, change, reason=""):
    sources, target, needs_reason, label, code = CHANGES[change]
    order = lock_order(request, pk, code)
    require_matching_etag(request, order)
    if order.status not in sources:
        raise Conflict(f"订单{order.get_status_display()}，不能{label}。")
    if change != "reopen" and order_ledger(pk).in_flight:
        raise Conflict(f"还有付款申请没办完，请先撤回，再{label}。")
    reason = reason.strip()
    if needs_reason and not reason:
        raise ValidationError({"reason": f"请填写{label}的原因。"})
    order.status, order.status_reason = target, reason
    order.save()
    _audit(request, order, change.upper(), reason=reason)
    return loaded(BizOrder.objects).get(pk=order.pk)
