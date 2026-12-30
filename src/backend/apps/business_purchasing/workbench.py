"""采购工作台的概况：什么时候要出多少货、要付多少钱，卡在哪一步，买了多少。只算自己看得到的订单。"""
from decimal import Decimal

from django.db.models import OuterRef, Subquery, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .ledger import ledger
from .models import BizContractVersion, BizOrderLine, OrderStatus, PaymentStatus, SampleRefund
from .orders import loaded
from .payments import visible_payments
from .permissions import PAY, VIEW_ORDER, can, sees_supplier, view_scope, visible_orders, visible_samples
from .plan import bills_left, goods_left, next_new_year
from .progress import STEPS, steps_of

SIGNED = (OrderStatus.ACTIVE, OrderStatus.COMPLETED)
MONTHS = 12
CONTRACT_AT = Subquery(BizContractVersion.objects.filter(order=OuterRef("pk")).order_by("-version_number").values("created_at")[:1])


def _supplier(order):
    return (order.supplier.short_name or order.supplier.full_name) if order.supplier else ""


def _plan(order, today):
    """一张进行中的订单：还没出的货、还没付的钱。"""
    book = ledger(order)
    goods = goods_left(order, book)
    who = {"order": str(order.pk), "order_no": order.order_no, "supplier": str(order.supplier_id or ""), "supplier_name": _supplier(order)}
    return book, [{**who, "on": on, "batch": batch, "quantity": quantity, "amount": str(amount)} for on, batch, quantity, amount in goods], [
        {**who, "on": on, "deposit": deposit, "amount": str(amount)} for on, deposit, amount in bills_left(order, book, goods, today)]


def _people(plans):
    """每个业务手上还有几张、多少货没出。"""
    found = {}
    for order, goods in plans:
        person = order.salesperson
        row = found.setdefault(person and person.pk, {"id": str(person.pk) if person else "", "name": person.display_name if person else "没填业务",
                                                      "orders": 0, "quantity": 0, "amount": Decimal("0.00")})
        row["orders"] += 1
        row["quantity"] += sum(item["quantity"] for item in goods)
        row["amount"] += sum(Decimal(item["amount"]) for item in goods)
    return [{**row, "amount": str(row["amount"])} for row in sorted(found.values(), key=lambda row: (-row["amount"], row["name"]))]


def _month_starts(today):
    year, month, starts = today.year, today.month, []
    for _ in range(MONTHS):
        starts.append(today.replace(year=year, month=month, day=1))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return starts[::-1]


def _months(rows, today):
    starts = _month_starts(today)
    lines = BizOrderLine.objects.filter(product__order__in=rows.filter(status__in=SIGNED).values("pk"), product__order__signed_on__gte=starts[0])
    amounts = dict(lines.annotate(month=TruncMonth("product__order__signed_on")).values("month").annotate(amount=Sum("amount")).values_list("month", "amount"))
    return [{"month": start.isoformat()[:7], "amount": str(amounts.get(start) or 0)} for start in starts]


def workbench(request):
    today = timezone.localdate()
    # 财务只有登记付款的权限，也看得到自己的概况：全公司的货款
    rows = visible_orders(request, VIEW_ORDER if can(request, VIEW_ORDER) else PAY)
    scope = view_scope(request) if can(request, VIEW_ORDER) else "ALL"
    open_orders = list(loaded(rows.filter(status__in=(OrderStatus.DRAFT, OrderStatus.ACTIVE))).prefetch_related("shipments").annotate(contract_at=CONTRACT_AT))
    active = [order for order in open_orders if order.status == OrderStatus.ACTIVE]
    plans = [(order, *_plan(order, today)) for order in active]
    books = [book for _order, book, _goods, _bills in plans]
    waiting = dict.fromkeys(STEPS, 0)
    for order in open_orders:
        for name, step in steps_of(order, today).items():
            waiting[name] += step["state"] == "now"
    payments = visible_payments(request)
    refunds = visible_samples(request).filter(refund=SampleRefund.WAITING)
    return {
        "as_of": today, "scope": scope, "sees_supplier": sees_supplier(request), "new_year": next_new_year(today), "active": len(active),
        "goods": [row for _order, _book, goods, _bills in plans for row in goods],
        "bills": [row for _order, _book, _goods, bills in plans for row in bills],
        "money": {**{name: str(sum((getattr(book, name) for book in books), Decimal("0.00"))) for name in ("payable", "paid", "in_flight", "owing")},
                  "unrecorded": sum(bool(order.imported_from) and not book.paid for order, book, *_rest in plans)},
        "waiting": waiting,
        "payments": {name: {"count": found.count(), "amount": str(found.aggregate(total=Sum("amount"))["total"] or 0)}
                     for name, found in (("pending", payments.filter(status=PaymentStatus.PENDING)), ("approved", payments.filter(status=PaymentStatus.APPROVED)))},
        "refunds": {"count": refunds.count(), "amount": str(refunds.aggregate(total=Sum("fee"))["total"] or 0)},
        "people": _people([(order, goods) for order, _book, goods, _bills in plans]) if scope != "OWN" else [],
        "months": _months(rows, today),
    }
