"""没办完的订单：哪天要出多少货，哪天要付多少钱。工作台的概况照这个算。"""
from datetime import date, timedelta
from decimal import Decimal

from .models import DeliveryKind

ZERO = Decimal("0.00")
MONTHLY_DAYS = 30  # 月结：验货后 30 天内付
# 正月初一；“年前”就是这天以前
NEW_YEARS = (date(2027, 2, 6), date(2028, 1, 26), date(2029, 2, 13), date(2030, 2, 3), date(2031, 1, 23), date(2032, 2, 11), date(2033, 1, 31),
             date(2034, 2, 19), date(2035, 2, 8), date(2036, 1, 28))


def next_new_year(today):
    return next((day for day in NEW_YEARS if day > today), None)


def _cents(value):
    return value.quantize(ZERO)


def goods_left(order, book):
    """还没出的货：[(交期, 第几批, 数量, 货款)]。分批的一批一条，出了一部分的按数量折算货款。"""
    if book.fully_shipped or book.quantity <= 0:
        return []
    if order.delivery_kind != DeliveryKind.BATCHES:
        left = book.quantity - book.shipped
        return [(order.delivery_on, None, left, _cents(book.goods * left / book.quantity))]
    prices = {line.pk: line.unit_price or 0 for product in order.products.all() for line in product.lines.all()}
    shipped, found = {}, []
    for shipment in order.shipments.all():
        shipped[shipment.batch_id] = shipped.get(shipment.batch_id, 0) + shipment.quantity
    for index, batch in enumerate(order.batches.all(), 1):
        rows = list(batch.quantities.all())
        quantity = sum(row.quantity for row in rows)
        left = quantity - shipped.get(batch.pk, 0)
        if left > 0:
            value = sum((row.quantity * prices.get(row.line_id, 0) for row in rows), ZERO)
            found.append((batch.delivery_on, index, left, _cents(value * left / quantity)))
    return found


def bills_left(order, book, goods, today):
    """还没付的钱：[(哪天该付, 是不是定金, 金额)]，加起来就是还欠多少。

    定金没付够的算今天该付；尾款跟着货走，现结是出货那天，月结再加 30 天。付过的先抵早的。
    导进来的旧合同以前付过多少没登记，不催定金，整笔跟着货走。
    """
    owing = book.owing
    if owing <= 0:
        return []
    deposit = ZERO if order.imported_from else min(max(book.planned_deposit - book.paid, ZERO), owing)
    lag = timedelta(days=MONTHLY_DAYS if order.payment_term.endswith("MONTHLY") else 0)
    parts = [(on, amount) for on, _batch, _quantity, amount in goods]
    if book.shipped and book.shipped_on:
        parts.append((book.shipped_on, max(book.goods - sum((amount for _on, amount in parts), ZERO), ZERO)))
    parts = sorted(parts, key=lambda row: (row[0] is None, row[0] or today)) or [(order.delivery_on, owing)]
    rest, found = owing - deposit, []
    for index in range(len(parts) - 1, -1, -1):
        on, amount = parts[index]
        take = rest if index == 0 else min(amount, rest)
        if take > 0:
            found.append((on and on + lag, False, take))
            rest -= take
    return ([(today, True, deposit)] if deposit else []) + found[::-1]
