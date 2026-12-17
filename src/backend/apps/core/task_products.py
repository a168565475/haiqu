"""只读报表中的分款明细。传入的数量和单位由原业务凭证决定。"""
from decimal import Decimal


def product_detail(product, quantity, unit, *, voucher=""):
    return {
        "name": product.product_name_snapshot or product.customer_product_name_snapshot,
        "specification": product.specification_snapshot,
        "color": product.color_name_snapshot or product.customer_color_snapshot or product.color_code_snapshot,
        "material": product.material_snapshot,
        "quantity": format(quantity, "f") if isinstance(quantity, Decimal) else str(quantity) if quantity is not None else "",
        "unit": unit, "voucher": voucher,
    }


def product_breakdown(entries):
    """同一产品可能有多条来源。只累计同单位数量，原先的未知数不得按零处理。"""
    grouped = {}
    for product, quantity, unit in entries:
        key = product.line_number, product.pk, unit
        previous = grouped.get(key, (product, 0))[1]
        amount = None if quantity is None or previous is None else previous + quantity
        grouped[key] = product, amount
    return [product_detail(product, quantity, key[2]) for key, (product, quantity) in sorted(grouped.items())]
