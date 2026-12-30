"""接口返回的样子。"""
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.core.api.concurrency import etag_for_instance

from .. import approvals, review, robot
from ..contracts import contract_outdated, contract_snapshot
from ..deletion import may_delete
from ..files import file_payload
from ..ledger import is_historic, ledger
from ..models import AdjustmentKind, AttachmentUse, BizOrder, OrderStatus, PaymentKind, PaymentStatus
from ..order_checks import contract_problems
from ..order_text import delivery_sentence
from ..orders import CHANGES, EDITABLE
from ..payment_terms import payment_label
from ..payments import cashiers, approval_steps, loaded as loaded_payments, may_decide, may_resend, may_withdraw
from ..permissions import CHANGE_ORDER, FOLLOW_ORDER, ORDER_ROLES, PAY, SUPPLIER_ACCOUNT, can, is_approver, reviewers_for, sees_supplier, visible_orders, visible_samples
from ..pricing import order_totals
from ..progress import steps_of
from ..records import can_record
from ..stages import STAGES, reviewed, stage
from ..settings_services import current_template
from ..suppliers import PLAIN_FIELDS, mask


def _person(employee):
    return {"id": str(employee.pk), "name": employee.display_name} if employee else None


def supplier_payload(request, supplier):
    full = can(request, SUPPLIER_ACCOUNT)
    return {
        "id": str(supplier.pk), **{name: getattr(supplier, name) for name in PLAIN_FIELDS},
        "overall": round(supplier.overall, 2) if getattr(supplier, "overall", None) is not None else None,
        "account": {"holder": supplier.account_holder if full else "", "bank": supplier.account_bank if full else "",
                    "number": supplier.account_number if full else mask(supplier.account_number), "masked": not full,
                    "exists": bool(supplier.account_holder or supplier.account_bank or supplier.account_number)},
        "photos": [file_payload(photo.file) for photo in supplier.photos.all()],
        "recorded_by": supplier.recorded_by_name, "created_at": supplier.created_at,
    }


def buyer_payload(buyer):
    return {"id": str(buyer.pk), "full_name": buyer.full_name, "short_name": buyer.short_name,
            "return_address": buyer.return_address, "is_disabled": buyer.is_disabled, "has_seal": bool(buyer.seal_id)}


def template_payload(version):
    return version and {"id": str(version.pk), "version_number": version.version_number, "content": version.content,
                        "created_at": version.created_at}


def _price_text(lines):
    prices = {line.unit_price for line in lines if line.unit_price}
    return str(prices.pop()) if len(prices) == 1 else ("多个" if prices else "")


def order_row(order):
    lines = [line for product in order.products.all() for line in product.lines.all() if not line.is_sample]
    names = [product.name for product in order.products.all() if product.name]
    totals, book = order_totals(order), ledger(order)
    step = stage(order, book)
    return {
        "stage": step, "stage_label": STAGES[step][0],
        "id": str(order.pk), "order_no": order.order_no, "status": order.status, "status_label": order.get_status_display(),
        "supplier_name": (order.supplier.short_name or order.supplier.full_name) if order.supplier else "",
        "supplier_full_name": order.supplier.full_name if order.supplier else "",
        "buyer_name": (order.buyer.short_name or order.buyer.full_name) if order.buyer else "",
        **{role: getattr(order, role).display_name if getattr(order, role) else "" for role in ORDER_ROLES},
        "product_name": f"{names[0]} 等 {len(names)} 个" if len(names) > 1 else "".join(names),
        "quantity": totals["quantity"], "unit_price": _price_text(lines), "amount": str(totals["amount"]),
        "payment_term": order.payment_term, "payment_label": payment_label(order.payment_term, deposit=order.deposit_amount, total=totals["amount"]),
        "deposit_amount": str(order.deposit_amount) if order.deposit_amount is not None else None,
        "signed_on": order.signed_on, "delivery_on": order.delivery_on, "original_received_on": order.original_received_on,
        "internal_note": order.internal_note, "deposit_paid_on": book.deposit_paid_on, "balance": str(book.balance),
        "balance_paid_on": book.balance_paid_on, "owing": str(book.owing), "invoice": book.invoice,
        "historic": is_historic(order), "shipped_on": book.shipped_on, "shipped": book.shipped, "difference": book.difference,
    }


def order_content(order, *, copying=False):
    """录入页要的内容。复制时去掉编号、日期、批次、附件这些每单都不同的。"""
    def own_id(row):
        return None if copying else str(row.pk)

    data = {
        "order_no": "" if copying else order.order_no,
        "buyer": str(order.buyer_id) if order.buyer_id else None, "supplier": str(order.supplier_id) if order.supplier_id else None,
        **{role: str(getattr(order, f"{role}_id")) if getattr(order, f"{role}_id") else None for role in ORDER_ROLES},
        "signed_on": None if copying else order.signed_on,
        "delivery_kind": "DATE" if copying else order.delivery_kind,
        "delivery_on": None if copying else order.delivery_on, "delivery_days": None if copying else order.delivery_days,
        "delivery_ready_on": None if copying else order.delivery_ready_on, "delivery_text": "" if copying else order.delivery_text,
        "payment_term": order.payment_term, "payment_text": order.payment_text, "taxed": order.taxed,
        "deposit_overridden": False if copying else order.deposit_overridden,
        "deposit_amount": None if copying or order.deposit_amount is None else str(order.deposit_amount),
        "internal_note": "" if copying else order.internal_note,
        "template_version": str(order.template_version_id) if order.template_version_id else None, "clauses": order.clauses,
        "products": [{
            "id": own_id(product), "name": product.name, "specs": product.specs, "note": product.note,
            "internal_note": "" if copying else product.internal_note,
            "images": [file_payload(image.file) for image in product.images.all()],
            "lines": [{
                "id": own_id(line), "key": str(line.pk), "color": line.color,
                "color_image": file_payload(line.color_image) if line.color_image else None,
                "quantity": line.quantity, "cartons": str(line.cartons) if line.cartons is not None else None,
                "unit_price": str(line.unit_price) if line.unit_price is not None else None,
                "amount": str(line.amount), "is_sample": line.is_sample,
            } for line in product.lines.all()],
        } for product in order.products.all()],
        "batches": [] if copying else [{
            "id": str(batch.pk), "delivery_on": batch.delivery_on, "note": batch.note,
            "quantities": {str(row.line_id): row.quantity for row in batch.quantities.all()},
        } for batch in order.batches.all()],
        "attachments": [] if copying else [{**file_payload(row.file), "use": row.use} for row in order.attachments.all()
                                           if row.use != AttachmentUse.SIGNED],
    }
    # 名单里已经没有的人（离职、换岗），页面靠这里显示名字
    data["people"] = {role: _person(getattr(order, role)) for role in ORDER_ROLES}
    latest = current_template()
    # 旧单子跟着它那一版条款走，页面要用那一版的付款句子、比对哪条改过
    data["template"] = order.template_version.content if order.template_version else None
    data["template_outdated"] = bool(latest and order.template_version_id and latest.pk != order.template_version_id)
    return data


def changed_clauses(order):
    base = {row["key"]: row for row in (order.template_version.content["clauses"] if order.template_version else [])}
    # 选哪种包装是每单都要填的，不算改条款
    changed = [row["title"] for row in order.clauses
               if (old := base.get(row["key"])) is None or (old["title"], old["body"]) != (row["title"], row["body"])]
    return changed + [row["title"] for key, row in base.items() if key not in {item["key"] for item in order.clauses}]


def _steps(order):
    latest = order.contracts.first()
    order.contract_at = latest.created_at if latest else None
    steps, book = steps_of(order, timezone.localdate()), ledger(order)
    chosen = AuditLog.objects.filter(object_type="BIZ_ORDER", object_id=order.pk, action="CHOOSE_SUPPLIER").order_by("-occurred_at").first()
    old = bool(order.imported_from)  # 旧合同只知道签约和收到正本的日子
    when = {
        "supplier": chosen and chosen.occurred_at, "contract": order.signed_on if old else order.contract_at,
        "signed": order.original_received_on if old else order.review_sent_at, "review": order.reviewed_at,
        "pay": max(filter(None, (book.deposit_paid_on, book.balance_paid_on)), default=None), "ship": book.shipped_on,
        "invoice": max((row.received_on for row in order.invoices.all()), default=None),
    }
    # 办完的、办了一部分的才写时间
    return {name: {**step, "on": when[name] if step["state"] == "done" or step["percent"] else None} for name, step in steps.items()}


def order_detail(request, order):
    def allowed(code):
        return visible_orders(request, code).filter(pk=order.pk).exists()

    codes = {code for code in (CHANGE_ORDER, FOLLOW_ORDER) if allowed(code)}
    actions = []
    if CHANGE_ORDER in codes:
        if order.status in EDITABLE:
            actions += ["edit", "generate"] if sees_supplier(request) else ["edit"]  # 合同由看得到供应商的人出
        actions += ["apply"] if order.status == OrderStatus.ACTIVE and reviewed(order) and sees_supplier(request) else []
    actions += [name for name, (sources, *_rest, code) in CHANGES.items() if order.status in sources and code in codes]
    if CHANGE_ORDER in codes and may_delete(request, order.payments.all()):
        actions += ["delete"]
    if FOLLOW_ORDER in codes:
        actions += ["choose_supplier"] if order.status in EDITABLE and CHANGE_ORDER in codes else []
        actions += ["submit_review"] if review.may_submit(order) else []
        actions += ["record"] if can_record(order) else []
    actions += ["download"] if sees_supplier(request) else []
    if can(request, PAY) and order.status in (OrderStatus.ACTIVE, OrderStatus.CANCELLED):
        actions += ["refund"]
    actions += [name for name, approved in (("review_approve", True), ("review_reject", False)) if review.may_review(request, order, approved=approved)]
    duplicates = visible_orders(request).filter(order_no=order.order_no, supplier=order.supplier_id).exclude(pk=order.pk).exclude(
        status=OrderStatus.CANCELLED) if order.order_no and order.supplier_id else BizOrder.objects.none()
    batches = list(order.batches.all())
    totals, paper = order_totals(order), contract_snapshot(order)
    return {
        "paper": {name: paper[name] for name in ("clauses", "footer", "batches")},
        **order_content(order), "id": str(order.pk), "status": order.status, "status_label": order.get_status_display(),
        "status_reason": order.status_reason, "steps": _steps(order), "imported_from": order.imported_from, "row": order_row(order),
        "buyer_name": order.buyer.full_name if order.buyer else "", "supplier_name": order.supplier.full_name if order.supplier else "",
        "delivery_label": delivery_sentence(order, batches),
        "totals": {"quantity": totals["quantity"], "cartons": str(totals["cartons"]), "amount": str(totals["amount"])},
        "changed_clauses": changed_clauses(order), "contract_outdated": contract_outdated(order),
        "contracts": [contract_row(version, order.attachments.all()) for version in order.contracts.select_related("created_by")],
        "review": {"status": order.review, "label": order.get_review_display(), "files": [file_payload(row.file) for row in review.signed_files(order)],
                   "sent_by": order.review_sent_by.display_name if order.review_sent_by else "", "sent_at": order.review_sent_at,
                   "by": order.reviewed_by.display_name if order.reviewed_by else "", "at": order.reviewed_at, "reason": order.review_reason,
                   "reviewers": [person.display_name for person in reviewers_for(order)]},
        "problems": contract_problems(order) if order.status in EDITABLE else [], "duplicate_count": duplicates.count(), "allowed_actions": actions,
        "created_by": order.created_by.display_name if order.created_by else "", "created_at": order.created_at,
        **_money_and_goods(request, order, batches),
    }


def _money_and_goods(request, order, batches):
    book = ledger(order)
    shipments = list(order.shipments.select_related("created_by"))
    numbers = {batch.pk: index for index, batch in enumerate(batches, 1)}
    return {
        "money": {name: str(getattr(book, name)) for name in ("goods", "adjusted", "payable", "paid", "refunded", "owing", "in_flight", "available", "invoiced")},
        "has_account": bool(order.supplier and order.supplier.account_number),
        "payments": [payment_payload(request, row) for row in loaded_payments(order.payments.all())],
        "shipments": [{"id": str(row.pk), "shipped_on": row.shipped_on, "quantity": row.quantity, "batch": numbers.get(row.batch_id), "note": row.note,
                       "by": row.created_by.display_name if row.created_by else ""}
                      for row in shipments],
        "batch_progress": [{"id": str(batch.pk), "delivery_on": batch.delivery_on, "quantity": sum(row.quantity for row in batch.quantities.all()),
                            "shipped": sum(row.quantity for row in shipments if row.batch_id == batch.pk)} for batch in batches],
        "invoices": [{"id": str(row.pk), "received_on": row.received_on, "amount": str(row.amount), "files": [file_payload(file) for file in row.files.all()]}
                     for row in order.invoices.prefetch_related("files")],
        "adjustments": [{"id": str(row.pk), "kind": row.kind, "kind_label": row.get_kind_display(), "amount": str(row.amount), "happened_on": row.happened_on,
                         "reason": row.reason, "fixed": row.kind == AdjustmentKind.SAMPLE_OFFSET} for row in order.adjustments.all()],
        # 点“完成”时告诉他还有什么没办，照样可以完成
        "unfinished": _unfinished(order, book),
    }


def _unfinished(order, book):
    if order.status != OrderStatus.ACTIVE:
        return []
    return [text for text, missing in (
        ("还没登记出货", not book.shipped), (f"出货比数量少 {-(book.difference or 0)}", bool(book.shipped) and book.difference < 0),
        (f"还欠供应商 {book.owing:,.2f}", book.owing > 0), (f"多付了供应商 {-book.owing:,.2f}", book.owing < 0),
        ("发票还没收齐", book.invoice in ("MISSING", "PART")), ("盖章合同还没审核", not reviewed(order))) if missing]


def _approval_line(request, payment):
    """批到哪了：批过的写谁、什么时候，没批的写等谁。钉钉里批的、不用批的没有。"""
    if payment.kind == PaymentKind.SAMPLE or payment.channel != "ERP":
        return []
    line = [{"state": "done" if row.approved else "rejected", "who": [row.employee.display_name] if row.employee else [], "at": row.created_at, "reason": row.reason}
            for row in payment.decisions.all()]
    if payment.status == PaymentStatus.PENDING:
        if not hasattr(request, "_biz_approval_steps"):
            request._biz_approval_steps = approval_steps()
        line += [{"state": "now" if step == payment.step else "later", "who": [person.display_name for person in people], "at": None, "reason": ""}
                 for step, people in request._biz_approval_steps.items() if step >= payment.step]
    return line


def _cashiers(request):
    """批完谁付款；一页几十笔，只查一次。"""
    if not hasattr(request, "_biz_cashiers"):
        request._biz_cashiers = [person.display_name for person in cashiers()]
    return request._biz_cashiers


def payment_payload(request, payment):
    order, sample = payment.order, payment.sample
    source = order or sample
    # 审批的人要看得到打给谁；其他没有权限的人只看后四位
    full = can(request, PAY) or can(request, SUPPLIER_ACCOUNT) or (payment.status == PaymentStatus.PENDING and is_approver(request))
    payee = payment.payee
    approval_label, approval_error = approvals.state(payment)
    actions = ["approve", "reject"] if may_decide(request, payment) else []
    if can(request, PAY):
        actions += {PaymentStatus.APPROVED: ["pay"], PaymentStatus.PAID: ["undo"]}.get(payment.status, [])
    actions += ["withdraw"] if may_withdraw(request, payment) else []
    actions += ["resend"] if may_resend(request, payment) else []
    return {
        "id": str(payment.pk), "etag": etag_for_instance(payment), "kind": payment.kind, "kind_label": payment.get_kind_display(),
        "status": payment.status, "status_label": approval_label or payment.get_status_display(), "amount": str(payment.amount), "note": payment.note,
        "warnings": payment.warnings, "order_id": str(order.pk) if order else None, "sample_id": str(sample.pk) if sample else None,
        "source_no": order.order_no if order else sample.sample_no,
        "product_name": "、".join(product.name for product in order.products.all()) if order else sample.name,
        "payer": {"id": str(payment.payer_id), "name": payment.payer.short_name or payment.payer.full_name} if payment.payer else None,
        "steps": _approval_line(request, payment),
        "cashiers": _cashiers(request),
        "supplier_name": payee.get("name") or (source.supplier.full_name if source.supplier else ""),
        "payee": {"holder": payee.get("holder", "") if full else "", "bank": payee.get("bank", "") if full else "",
                  "number": payee.get("number", "") if full else mask(payee.get("number", ""))},
        "applied_by": payment.applied_by.display_name, "applied_at": payment.created_at,
        "decided_by": payment.decided_by.display_name if payment.decided_by else "", "decided_at": payment.decided_at, "reason": payment.reason,
        "robot_error": robot.failure(payment), "approval_error": approval_error, "in_dingtalk": payment.channel == approvals.CHANNEL,
        "paid_on": payment.paid_on, "paid_by": payment.paid_by.display_name if payment.paid_by else "",
        "receipts": [file_payload(file) for file in payment.receipts.all()], "allowed_actions": actions,
    }


def sample_payload(request, sample):
    offset = getattr(sample, "offset", None)
    editable = visible_samples(request, CHANGE_ORDER).filter(pk=sample.pk).exists()
    payments = list(sample.payments.all())
    current = next((row for row in payments if row.status not in (PaymentStatus.REJECTED, PaymentStatus.WITHDRAWN)), None)
    actions = []
    if editable:
        actions = ["edit"] + (["delete"] if may_delete(request, payments) else []) + (["apply"] if sample.fee and not current and sees_supplier(request) else [])
    return {
        "id": str(sample.pk), "etag": etag_for_instance(sample), "sample_no": sample.sample_no, "name": sample.name, "quantity": sample.quantity,
        "supplier": str(sample.supplier_id) if sample.supplier_id else None,
        "supplier_name": (sample.supplier.short_name or sample.supplier.full_name) if sample.supplier else "",
        "has_account": bool(sample.supplier and sample.supplier.account_number),
        **{role: person.display_name if (person := getattr(sample, role)) else "" for role in ("purchaser", "salesperson")},
        "people": {role: _person(getattr(sample, role)) for role in ("purchaser", "salesperson")},
        "fee": str(sample.fee) if sample.fee is not None else None, "fee_paid_on": sample.fee_paid_on,
        "ordered_on": sample.ordered_on, "due_on": sample.due_on, "is_ordered": sample.is_ordered,
        "refund": sample.refund, "refund_label": sample.get_refund_display(), "refunded_on": sample.refunded_on,
        "offset_order": {"id": str(offset.order_id), "order_no": offset.order.order_no} if offset else None,
        **{name: getattr(sample, name) for name in ("remark", "model_no", "coating", "packing", "specification", "print_note")},
        "images": [file_payload(file) for file in sample.images.all()],
        "payment_status": current.status if current else "", "payment_label": current.get_status_display() if current else "",
        "robot_error": robot.failure(current) if current else "",
        "allowed_actions": actions,
    }


def contract_row(version, attachments):
    return {"signed": [file_payload(row.file) for row in attachments if row.use == AttachmentUse.SIGNED and row.contract_version == version.version_number],
            "version_number": version.version_number, "created_at": version.created_at,
            "created_by": version.created_by.display_name if version.created_by else ""}
