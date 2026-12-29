"""接口返回的样子。"""
from ..contracts import contract_outdated
from ..files import file_payload
from ..models import AttachmentUse, BizOrder, OrderStatus
from ..order_checks import contract_problems
from ..order_text import delivery_sentence
from ..orders import CHANGES, EDITABLE
from ..payment_terms import payment_label
from ..permissions import CHANGE_ORDER, FOLLOW_ORDER, ORDER_ROLES, SUPPLIER_ACCOUNT, can, visible_orders
from ..pricing import order_totals
from ..settings_services import current_template
from ..suppliers import PLAIN_FIELDS, mask


def _person(employee):
    return {"id": str(employee.pk), "name": employee.display_name} if employee else None


def supplier_payload(request, supplier):
    full = can(request, SUPPLIER_ACCOUNT)
    return {
        "id": str(supplier.pk), **{name: getattr(supplier, name) for name in PLAIN_FIELDS},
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
    totals = order_totals(order)
    return {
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
        "internal_note": order.internal_note,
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


def order_detail(request, order):
    def allowed(code):
        return visible_orders(request, code).filter(pk=order.pk).exists()

    codes = {code for code in (CHANGE_ORDER, FOLLOW_ORDER) if allowed(code)}
    actions = []
    if CHANGE_ORDER in codes:
        actions += ["edit", "generate"] if order.status in EDITABLE else []
        actions += ["delete"] if order.status == OrderStatus.DRAFT else []
    actions += [name for name, (sources, *_rest, code) in CHANGES.items() if order.status in sources and code in codes]
    if FOLLOW_ORDER in codes:
        actions += ["original"] if order.status in (OrderStatus.ACTIVE, OrderStatus.COMPLETED) else []
    duplicates = visible_orders(request).filter(order_no=order.order_no, supplier=order.supplier_id).exclude(pk=order.pk).exclude(
        status=OrderStatus.CANCELLED) if order.order_no and order.supplier_id else BizOrder.objects.none()
    batches = list(order.batches.all())
    totals = order_totals(order)
    return {
        **order_content(order), "id": str(order.pk), "status": order.status, "status_label": order.get_status_display(),
        "status_reason": order.status_reason, "row": order_row(order),
        "buyer_name": order.buyer.full_name if order.buyer else "", "supplier_name": order.supplier.full_name if order.supplier else "",
        "delivery_label": delivery_sentence(order, batches),
        "totals": {"quantity": totals["quantity"], "cartons": str(totals["cartons"]), "amount": str(totals["amount"])},
        "changed_clauses": changed_clauses(order), "contract_outdated": contract_outdated(order),
        "contracts": [contract_row(version) for version in order.contracts.select_related("created_by")],
        "original": {"received_on": order.original_received_on, "version_number": order.original_version_number,
                     "files": [file_payload(row.file) for row in order.attachments.all() if row.use == AttachmentUse.SIGNED]},
        "problems": contract_problems(order) if order.status in EDITABLE else [], "duplicate_count": duplicates.count(), "allowed_actions": actions,
        "created_by": order.created_by.display_name if order.created_by else "", "created_at": order.created_at,
    }


def contract_row(version):
    return {"version_number": version.version_number, "created_at": version.created_at,
            "created_by": version.created_by.display_name if version.created_by else ""}
