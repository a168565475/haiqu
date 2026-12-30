"""订单列表和上次价。"""
from django.db.models import Case, F, Max, Q, When, Window

from .ledger import HISTORIC, INVOICE_FILTERS, PAY_FILTERS, with_ledger
from .models import BizOrder, BizOrderLine, OrderStatus, PaymentStatus
from .payments import loaded as loaded_payments
from .permissions import ORDER_ROLES, sees_supplier, visible_orders
from .stages import STAGES


def order_list(request, filters):
    rows = visible_orders(request)
    known = sees_supplier(request)  # 看不到供应商的人，也不能靠搜索猜出来
    if q := filters.get("q"):
        found = Q(order_no__icontains=q) | Q(products__name__icontains=q)
        if known:
            found |= Q(supplier__full_name__icontains=q) | Q(supplier__short_name__icontains=q) | Q(supplier__pinyin__contains=q.lower())
        rows = rows.filter(found).distinct()
    for name in (*(["supplier"] if known else []), "status", *ORDER_ROLES):
        if filters.get(name):
            rows = rows.filter(**{name: filters[name]})
    if filters.get("original") == "RECEIVED":
        rows = rows.filter(original_received_on__isnull=False)
    elif filters.get("original") == "MISSING":
        rows = rows.filter(original_received_on__isnull=True).exclude(HISTORIC).exclude(status__in=[OrderStatus.DRAFT, OrderStatus.CANCELLED])
    if filters.get("payment") or filters.get("invoice") or filters.get("stage"):
        rows = with_ledger(rows)
        if filters.get("stage"):
            rows = rows.filter(STAGES[filters["stage"]][1])
        for name, choices in (("payment", PAY_FILTERS), ("invoice", INVOICE_FILTERS)):
            if filters.get(name):
                rows = rows.filter(choices[filters[name]])
    if filters.get("delivery_from"):
        rows = rows.filter(delivery_on__gte=filters["delivery_from"])
    if filters.get("delivery_to"):
        rows = rows.filter(delivery_on__lte=filters["delivery_to"])
    # 同一个订单号的几家供应商挨在一起，最近动过的订单号在前；没填订单号的草稿各算各的
    return (with_ledger(BizOrder.objects.filter(pk__in=rows.order_by().values("pk")))
            .annotate(group_latest=Case(
                When(order_no="", then=F("created_at")),
                default=Window(Max("created_at"), partition_by=[F("order_no")])))
            .select_related("buyer", "supplier", *ORDER_ROLES)
            .prefetch_related("products__lines")
            .order_by("-group_latest", "order_no", "-created_at", "-id"))


def last_prices(request, supplier_id, product_name, exclude_order=None):
    """看不到供应商的人不分哪家，名字在返回时遮掉。同一个品名最近的价：这家的和别家的各五次。自己看不到的单子只给价，不给订单号。"""
    name = " ".join(str(product_name or "").split())
    if not name:
        return {"same_supplier": [], "others": []}
    if not sees_supplier(request):
        supplier_id = None
    lines = (BizOrderLine.objects.filter(product__name__iexact=name, is_sample=False, unit_price__gt=0,
                                         product__order__supplier__isnull=False,
                                         product__order__status__in=[OrderStatus.ACTIVE, OrderStatus.COMPLETED])
             .select_related("product__order__supplier")
             .order_by(F("product__order__signed_on").desc(nulls_last=True), "-product__order__created_at", "position"))
    if exclude_order:
        lines = lines.exclude(product__order_id=exclude_order)

    def rows(queryset):
        found = list(queryset[:5])
        mine = set(visible_orders(request).filter(pk__in=[line.product.order_id for line in found]).values_list("pk", flat=True))
        return [{"unit_price": str(line.unit_price), "color": line.color, "taxed": line.product.order.taxed,
                 "signed_on": line.product.order.signed_on, "supplier_name": line.product.order.supplier.short_name or line.product.order.supplier.full_name,
                 "order_no": line.product.order.order_no if line.product.order_id in mine else None} for line in found]

    same = lines.filter(product__order__supplier_id=supplier_id) if supplier_id else lines.none()
    others = lines.exclude(product__order__supplier_id=supplier_id) if supplier_id else lines
    return {"same_supplier": rows(same), "others": rows(others)}


def payment_list(visible, query, *, by_supplier=True):
    status = query["status"]
    rows = visible.filter(status__in=[PaymentStatus.REJECTED, PaymentStatus.WITHDRAWN] if status == "CLOSED" else [status])
    if q := query.get("q"):
        found = Q(order__order_no__icontains=q) | Q(sample__sample_no__icontains=q)
        if by_supplier:
            found |= (Q(payee__name__icontains=q) | Q(order__supplier__short_name__icontains=q) | Q(order__supplier__pinyin__contains=q.lower())
                      | Q(sample__supplier__short_name__icontains=q) | Q(sample__supplier__pinyin__contains=q.lower()))
        rows = rows.filter(found)
    # 等着办的先来的在前，办完的新的在前
    order = {"PAID": ("-paid_on", "-updated_at"), "CLOSED": ("-updated_at",)}.get(status, ("created_at",))
    return loaded_payments(rows).order_by(*order, "id")
