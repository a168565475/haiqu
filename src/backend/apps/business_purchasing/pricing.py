from decimal import Decimal

from .payment_terms import money


def line_amount(quantity, unit_price):
    return money(Decimal(quantity or 0) * Decimal(unit_price or 0))


def order_totals(order):
    """样品行（产前样、大货样）不算进数量和件数。"""
    lines = [line for product in order.products.all() for line in product.lines.all()]
    goods = [line for line in lines if not line.is_sample]
    return {"quantity": sum(line.quantity or 0 for line in goods),
            "cartons": sum((line.cartons or Decimal(0) for line in goods), Decimal(0)),
            "amount": sum((line.amount for line in lines), Decimal("0.00"))}
