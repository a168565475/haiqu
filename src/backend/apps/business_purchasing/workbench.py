"""采购工作台：没办完的订单一行一张，七步各到哪了；付款、样品费几笔；买了多少。只算自己看得到的订单。"""
from django.db.models import Count, F, OuterRef, Subquery, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .ledger import ledger
from .models import BizContractVersion, BizOrderLine, DeliveryKind, OrderStatus, PaymentStatus, SampleRefund
from .orders import loaded
from .payments import visible_payments
from .permissions import view_scope, visible_orders, visible_samples
from .pricing import order_totals
from .progress import progress

SIGNED = (OrderStatus.ACTIVE, OrderStatus.COMPLETED)
MONTHS = 12
CONTRACT_AT = Subquery(BizContractVersion.objects.filter(order=OuterRef("pk")).order_by("-version_number").values("created_at")[:1])


def _brief(order):
    names = [product.name for product in order.products.all() if product.name]
    return {
        "id": str(order.pk), "order_no": order.order_no,
        "supplier_name": (order.supplier.short_name or order.supplier.full_name) if order.supplier else "",
        "product_name": f"{names[0]}等{len(names)}个" if len(names) > 1 else "".join(names),
        "quantity": order_totals(order)["quantity"],
    }


def _delivery(order, book):
    """看哪天的交期：分批的看最早没出完的那一批。返回（交期，第几批，一共几批）。"""
    if order.delivery_kind != DeliveryKind.BATCHES:
        return order.delivery_on, None, 0
    shipped = {}
    for shipment in order.shipments.all():
        shipped[shipment.batch_id] = shipped.get(shipment.batch_id, 0) + shipment.quantity
    batches = list(order.batches.all())
    left = [(batch.delivery_on, index) for index, batch in enumerate(batches, 1) if batch.delivery_on
            and sum(item.quantity for item in batch.quantities.all()) > shipped.get(batch.pk, 0)]
    if not left or book.fully_shipped:
        return order.delivery_on, None, 0
    return *min(left), len(batches)


def _row(order, today):
    book = ledger(order)
    delivery_on, batch, batch_count = _delivery(order, book)
    return {**_brief(order), "delivery_on": delivery_on, "batch": batch, "batch_count": batch_count,
            "steps": progress(order, book, delivery_on, today)}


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
    open_orders = list(loaded(rows.filter(status__in=(OrderStatus.DRAFT, OrderStatus.ACTIVE))).prefetch_related("shipments").annotate(contract_at=CONTRACT_AT))
    active = [order for order in open_orders if order.status == OrderStatus.ACTIVE]
    payments = visible_payments(request)
    refunds = visible_samples(request).filter(refund=SampleRefund.WAITING)
    return {
        "as_of": today, "scope": view_scope(request),
        "active": {"count": len(active), "amount": str(sum((order_totals(order)["amount"] for order in active), 0))},
        "orders": sorted((_row(order, today) for order in open_orders),
                         key=lambda row: (row["delivery_on"] is None, row["delivery_on"] or today, row["order_no"])),
        "payments": {name: {"count": found.count(), "amount": str(found.aggregate(total=Sum("amount"))["total"] or 0)}
                     for name, found in (("pending", payments.filter(status=PaymentStatus.PENDING)), ("approved", payments.filter(status=PaymentStatus.APPROVED)))},
        "refunds": {"count": refunds.count(), "amount": str(refunds.aggregate(total=Sum("fee"))["total"] or 0)},
        **_spend(rows, today),
    }
