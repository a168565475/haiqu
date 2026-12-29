"""一张订单的钱、货、票算到哪了。列表、详情、付款检查、工作台都用这里的，不各算一份。"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db.models import DateField, DecimalField, ExpressionWrapper, F, IntegerField, Max, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce

from .models import (
    AdjustmentKind, BizAdjustment, BizInvoice, BizOrderLine, BizPayment, BizShipment, OrderStatus, PaymentKind, PaymentStatus,
)

ZERO = Decimal("0.00")
IN_FLIGHT = (PaymentStatus.PENDING, PaymentStatus.APPROVED)
MONEY = DecimalField(max_digits=18, decimal_places=2)


def _total(rows, field, output=MONEY, by="order"):
    rows = rows.filter(**{by: OuterRef("pk")}).order_by().values(by).annotate(total=Sum(field)).values("total")
    return Coalesce(Subquery(rows, output_field=output), 0 if isinstance(output, IntegerField) else ZERO, output_field=output)


def _latest(rows, field):
    return Subquery(rows.filter(order=OuterRef("pk")).order_by().values("order").annotate(last=Max(field)).values("last"), output_field=DateField())


def with_ledger(orders):
    """给订单查询挂上各项合计，一次查完。"""
    lines, payments = BizOrderLine.objects, BizPayment.objects
    paid = payments.filter(status=PaymentStatus.PAID)
    adjustments, shipments = BizAdjustment.objects, BizShipment.objects
    return orders.annotate(
        sum_goods=_total(lines, "amount", by="product__order"),
        sum_quantity=_total(lines.filter(is_sample=False), "quantity", IntegerField(), by="product__order"),
        sum_adjusted=_total(adjustments.exclude(kind=AdjustmentKind.REFUND), "amount"),
        sum_refunded=_total(adjustments.filter(kind=AdjustmentKind.REFUND), "amount"),
        sum_deposit=_total(paid.filter(kind=PaymentKind.DEPOSIT), "amount"),
        sum_balance=_total(paid.filter(kind=PaymentKind.BALANCE), "amount"),
        sum_in_flight=_total(payments.filter(status__in=IN_FLIGHT), "amount"),
        sum_shipped=_total(shipments, "quantity", IntegerField()),
        sum_invoiced=_total(BizInvoice.objects, "amount"),
        deposit_paid_on=_latest(paid.filter(kind=PaymentKind.DEPOSIT), "paid_on"),
        balance_paid_on=_latest(paid.filter(kind=PaymentKind.BALANCE), "paid_on"),
        last_shipped_on=_latest(shipments, "shipped_on"),
    ).annotate(
        sum_payable=ExpressionWrapper(F("sum_goods") + F("sum_adjusted"), output_field=MONEY),
        sum_owing=ExpressionWrapper(F("sum_goods") + F("sum_adjusted") + F("sum_refunded") - F("sum_deposit") - F("sum_balance"),
                                    output_field=MONEY),
    )


# 列表筛选用；和下面 Ledger 里的说法一致。草稿和取消的不算
# 导进来的旧合同没有付款和出货记录，也不算；重新打开以后按正常的算
HISTORIC = Q(status=OrderStatus.COMPLETED) & ~Q(imported_from="")
_LIVE = Q(status__in=[OrderStatus.ACTIVE, OrderStatus.COMPLETED]) & ~HISTORIC
PAY_FILTERS = {
    "DEPOSIT_DUE": _LIVE & Q(deposit_amount__gt=0, sum_deposit=0, sum_balance=0),
    "OWING": _LIVE & Q(sum_owing__gt=0),
    "SETTLED": _LIVE & Q(sum_owing__lte=0),
}
INVOICE_FILTERS = {
    "UNTAXED": Q(taxed=False),
    "MISSING": _LIVE & Q(taxed=True, sum_invoiced__lt=F("sum_payable")),
    "RECEIVED": Q(taxed=True, sum_invoiced__gt=0, sum_invoiced__gte=F("sum_payable")),
}


@dataclass(frozen=True)
class Ledger:
    goods: Decimal
    adjusted: Decimal
    refunded: Decimal
    deposit_paid: Decimal
    balance_paid: Decimal
    in_flight: Decimal
    quantity: int
    shipped: int
    invoiced: Decimal
    taxed: bool
    planned_deposit: Decimal
    cancelled: bool
    historic: bool
    deposit_paid_on: date | None
    balance_paid_on: date | None
    shipped_on: date | None

    @property
    def payable(self):
        return ZERO if self.cancelled else self.goods + self.adjusted

    @property
    def paid(self):
        return self.deposit_paid + self.balance_paid

    @property
    def owing(self):
        """还欠多少；付多了是负数。取消的不再欠。"""
        return ZERO if self.cancelled or self.historic else self.payable - self.paid + self.refunded

    @property
    def available(self):
        """还能申请多少：欠的减去已经在路上的。"""
        return max(self.owing - self.in_flight, ZERO)

    @property
    def balance(self):
        """登记表上的“余款金额”：应付减定金。定金付过按付的算，没付按约定的算。"""
        return max(self.payable - (self.deposit_paid or self.planned_deposit), ZERO)

    @property
    def difference(self):
        """登记表上的“发货数据”：出货减数量。还没出货不算。"""
        return self.shipped - self.quantity if self.shipped else None

    @property
    def fully_shipped(self):
        return bool(self.quantity) and self.shipped >= self.quantity

    @property
    def invoice(self):
        if not self.taxed:
            return "UNTAXED"
        if self.invoiced <= 0:
            return "MISSING"
        return "RECEIVED" if self.invoiced >= self.payable else "PART"


def is_historic(order):
    return bool(order.imported_from) and order.status == OrderStatus.COMPLETED


def ledger(order):
    """order 必须是 with_ledger 查出来的。"""
    return Ledger(
        goods=order.sum_goods, adjusted=order.sum_adjusted, refunded=order.sum_refunded, deposit_paid=order.sum_deposit,
        balance_paid=order.sum_balance, in_flight=order.sum_in_flight, quantity=order.sum_quantity, shipped=order.sum_shipped,
        invoiced=order.sum_invoiced, taxed=order.taxed, planned_deposit=order.deposit_amount or ZERO,
        cancelled=order.status == OrderStatus.CANCELLED, historic=is_historic(order), deposit_paid_on=order.deposit_paid_on,
        balance_paid_on=order.balance_paid_on, shipped_on=order.last_shipped_on)


def order_ledger(order_id):
    from .models import BizOrder
    return ledger(with_ledger(BizOrder.objects.filter(pk=order_id)).get())
