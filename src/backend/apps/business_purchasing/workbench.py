"""采购工作台：哪些要出货、哪些合同没收回来、买了多少。只算自己看得到的订单。"""
from datetime import timedelta

from django.db.models import Count, F, Max, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .contracts import contract_outdated
from .models import BizOrderLine, DeliveryKind, OrderStatus
from .orders import loaded
from .permissions import VIEW_ORDER, sees_all, visible_orders
from .pricing import order_totals

SIGNED = (OrderStatus.ACTIVE, OrderStatus.COMPLETED)
MONTHS = 12
LISTED = 50


def _brief(order):
    names = [product.name for product in order.products.all() if product.name]
    return {
        "id": str(order.pk), "order_no": order.order_no,
        "supplier_name": (order.supplier.short_name or order.supplier.full_name) if order.supplier else "",
        "product_name": f"{names[0]}等{len(names)}个" if len(names) > 1 else "".join(names),
        "quantity": order_totals(order)["quantity"],
    }


def _delivery(order, today):
    """分批的看下一批；都过了就看最后一批。出货登记做好以前，过没过只能看日期。"""
    row = {**_brief(order), "delivery_on": order.delivery_on, "batch": None, "batch_count": 0}
    if order.delivery_kind != DeliveryKind.BATCHES:
        return row
    dated = [(batch.delivery_on, index, batch) for index, batch in enumerate(order.batches.all(), 1) if batch.delivery_on]
    if not dated:
        return row
    coming = [item for item in dated if item[0] >= today]
    on, index, batch = min(coming, key=lambda item: item[:2]) if coming else max(dated, key=lambda item: item[:2])
    return {**row, "delivery_on": on, "batch": index, "batch_count": len(order.batches.all()),
            "quantity": sum(item.quantity for item in batch.quantities.all())}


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
    active = list(loaded(rows.filter(status=OrderStatus.ACTIVE)).annotate(contract_at=Max("contracts__created_at")))
    deliveries = sorted((_delivery(order, today) for order in active),
                        key=lambda row: (row["delivery_on"] is None, row["delivery_on"] or today, row["order_no"]))
    # 生成合同以后又动过的才去比内容，不逐张比
    changed = [order for order in active if order.contract_at and order.updated_at > order.contract_at + timedelta(seconds=1)
               and contract_outdated(order)]
    waiting = loaded(rows.filter(status__in=SIGNED, original_received_on__isnull=True)).annotate(
        contract_at=Max("contracts__created_at")).order_by("contract_at", "order_no")
    drafts = loaded(rows.filter(status=OrderStatus.DRAFT)).order_by("-updated_at")
    return {
        "as_of": today, "own_only": not sees_all(request, VIEW_ORDER),
        "active": {"count": len(active), "amount": str(sum((order_totals(order)["amount"] for order in active), 0))},
        "deliveries": deliveries,
        "changed": {"count": len(changed), "rows": [_brief(order) for order in changed[:LISTED]]},
        "originals": {"count": waiting.count(), "rows": [{
            **_brief(order), "days": (today - timezone.localdate(order.contract_at)).days if order.contract_at else None,
        } for order in waiting[:LISTED]]},
        "drafts": {"count": drafts.count(), "rows": [{**_brief(order), "updated_at": order.updated_at} for order in drafts[:LISTED]]},
        **_spend(rows, today),
    }
