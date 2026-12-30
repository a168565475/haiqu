"""采购工作台：哪些要出货、哪些合同没收回来、买了多少。只算自己看得到的订单。"""
from datetime import timedelta

from django.db.models import Count, F, OuterRef, Subquery, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .contracts import contract_outdated
from .ledger import ledger
from .models import BizContractVersion, BizOrderLine, DeliveryKind, OrderStatus, PaymentStatus, ReviewStatus, SampleRefund
from .orders import loaded
from .payments import visible_payments
from .permissions import VIEW_ORDER, sees_all, visible_orders, visible_samples
from .pricing import order_totals
from .stages import STAGES

SIGNED = (OrderStatus.ACTIVE, OrderStatus.COMPLETED)
MONTHS = 12
LISTED = 50
CONTRACT_AT = Subquery(BizContractVersion.objects.filter(order=OuterRef("pk")).order_by("-version_number").values("created_at")[:1])


def _brief(order):
    names = [product.name for product in order.products.all() if product.name]
    return {
        "id": str(order.pk), "order_no": order.order_no,
        "supplier_name": (order.supplier.short_name or order.supplier.full_name) if order.supplier else "",
        "product_name": f"{names[0]}等{len(names)}个" if len(names) > 1 else "".join(names),
        "quantity": order_totals(order)["quantity"],
    }


def _delivery(order, today):
    """还没出完货的排出来，数量是还差多少；分批的看最早没出完的那一批。出完了返回 None。"""
    book = ledger(order)
    row = {**_brief(order), "quantity": book.quantity - book.shipped, "delivery_on": order.delivery_on, "batch": None, "batch_count": 0}
    if book.fully_shipped:
        return None
    if order.delivery_kind != DeliveryKind.BATCHES:
        return row
    shipped = {}
    for shipment in order.shipments.all():
        shipped[shipment.batch_id] = shipped.get(shipment.batch_id, 0) + shipment.quantity
    batches = list(order.batches.all())
    left = [(batch.delivery_on, index, rest) for index, batch in enumerate(batches, 1) if batch.delivery_on
            and (rest := sum(item.quantity for item in batch.quantities.all()) - shipped.get(batch.pk, 0)) > 0]
    if not left:
        return row
    on, index, rest = min(left)
    return {**row, "delivery_on": on, "batch": index, "batch_count": len(batches), "quantity": rest}


def _month_starts(today):
    year, month, starts = today.year, today.month, []
    for _ in range(MONTHS):
        starts.append(today.replace(year=year, month=month, day=1))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return starts[::-1]


def _spend(rows, today):
    starts = _month_starts(today)
    lines = BizOrderLine.objects.filter(product__order__in=rows.filter(status__in=SIGNED).values("pk"), product__order__signed_on__isnull=False)
    amounts = dict(lines.filter(product__order__signed_on__gte=starts[0]).annotate(month=TruncMonth("product__order__signed_on"))
                   .values("month").annotate(amount=Sum("amount")).values_list("month", "amount"))
    suppliers = (lines.filter(product__order__signed_on__year=today.year, product__order__supplier__isnull=False)
                 .values(supplier=F("product__order__supplier"), name=F("product__order__supplier__full_name"))
                 .annotate(amount=Sum("amount"), orders=Count("product__order", distinct=True)).order_by("-amount", "name")[:5])
    return {
        "months": [{"month": start.isoformat()[:7], "amount": str(amounts.get(start) or 0)} for start in starts],
        "suppliers": [{**row, "supplier": str(row["supplier"]), "amount": str(row["amount"])} for row in suppliers],
    }


def workbench(request):
    today = timezone.localdate()
    rows = visible_orders(request)
    active = list(loaded(rows.filter(status=OrderStatus.ACTIVE)).prefetch_related("shipments").annotate(contract_at=CONTRACT_AT))
    deliveries = sorted(filter(None, (_delivery(order, today) for order in active)),
                        key=lambda row: (row["delivery_on"] is None, row["delivery_on"] or today, row["order_no"]))
    # 生成合同以后又动过的才去比内容，不逐张比
    changed = [order for order in active if order.contract_at and order.updated_at > order.contract_at + timedelta(seconds=1)
               and contract_outdated(order)]
    unsigned = loaded(rows.filter(STAGES["TO_SIGN"][1] | STAGES["REJECTED"][1])).annotate(contract_at=CONTRACT_AT).order_by("contract_at", "order_no")
    reviewing = loaded(rows.filter(STAGES["TO_REVIEW"][1])).order_by("review_sent_at", "order_no")
    no_supplier = loaded(rows.filter(STAGES["NO_SUPPLIER"][1])).order_by("created_at")
    # 出了货、票还没收齐的，等得久的在前
    uninvoiced = sorted((order for order in active if order.sum_shipped and ledger(order).invoice in ("MISSING", "PART")),
                        key=lambda order: order.last_shipped_on)
    payments = visible_payments(request)
    refunds = visible_samples(request).filter(refund=SampleRefund.WAITING).select_related("supplier").order_by("created_at")
    drafts = loaded(rows.filter(STAGES["DRAFT"][1] | STAGES["NO_CONTRACT"][1])).order_by("-updated_at")
    outdated = {order.pk for order in changed}
    return {
        "as_of": today, "own_only": not sees_all(request, VIEW_ORDER),
        "active": {"count": len(active), "amount": str(sum((order_totals(order)["amount"] for order in active), 0))},
        "deliveries": deliveries,
        "no_supplier": {"count": no_supplier.count(), "rows": [
            {**_brief(order), "days": (today - timezone.localdate(order.created_at)).days} for order in no_supplier[:LISTED]]},
        "unsigned": {"count": unsigned.count(), "rows": [{
            **_brief(order), "days": (today - timezone.localdate(order.contract_at)).days if order.contract_at else None,
            "note": "合同改过，要重出" if order.pk in outdated else "审核退回" if order.review == ReviewStatus.REJECTED else "",
        } for order in unsigned[:LISTED]]},
        "reviewing": {"count": reviewing.count(), "rows": [
            {**_brief(order), "days": (today - timezone.localdate(order.review_sent_at)).days} for order in reviewing[:LISTED]]},
        "drafts": {"count": drafts.count(), "rows": [{**_brief(order), "updated_at": order.updated_at} for order in drafts[:LISTED]]},
        "payments": {name: {"count": found.count(), "amount": str(found.aggregate(total=Sum("amount"))["total"] or 0)}
                     for name, found in (("pending", payments.filter(status=PaymentStatus.PENDING)), ("approved", payments.filter(status=PaymentStatus.APPROVED)))},
        "uninvoiced": {"count": len(uninvoiced), "rows": [{**_brief(order), "days": (today - order.last_shipped_on).days} for order in uninvoiced[:LISTED]]},
        "refunds": {"count": refunds.count(), "rows": [{
            "id": str(row.pk), "order_no": row.sample_no, "supplier_name": (row.supplier.short_name or row.supplier.full_name) if row.supplier else "",
            "product_name": row.name, "quantity": row.quantity, "amount": str(row.fee or 0)} for row in refunds[:LISTED]]},
        **_spend(rows, today),
    }
