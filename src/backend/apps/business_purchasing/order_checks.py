"""生成合同前的检查。草稿不查，填一半也能存。"""
from .models import DeliveryKind, PaymentTerm
from .payment_terms import TERMS
from .settings_services import PACKING


def contract_problems(order):
    problems = []

    def add(field, message):
        problems.append({"field": field, "message": message})

    for field, label in (("order_no", "订单号"), ("buyer", "购货单位"), ("supplier", "供应商"), ("salesperson", "业务"),
                         ("signed_on", "签约日期"), ("payment_term", "付款方式")):
        if not getattr(order, field):
            add(field, f"还没填{label}。")
    if order.supplier and order.supplier.is_disabled:
        add("supplier", "这家供应商已经停用。")
    if order.buyer and order.buyer.is_disabled:
        add("buyer", "这家购货单位已经停用。")
    if order.payment_term == PaymentTerm.OTHER and not order.payment_text.strip():
        add("payment_text", "付款方式选了“其他”，请写清楚怎么付。")
    if order.payment_term in TERMS and TERMS[order.payment_term].deposit_percent and not order.deposit_amount:
        add("deposit_amount", "选了有定金的付款方式，定金却是 0，请改定金或改选全款。")
    for row in order.clauses:
        if row["key"] in ("delivery", "payment") and not row["body"]:
            add("clauses", f"“{row['title']}”这一条不能空着。")
        if PACKING in row["body"] and not row.get("fill"):
            add("clauses", "还没填包装方式。")
    if not order.clauses:
        add("clauses", "还没有合同条款，请先在“采购设置”里填好。")

    products, batches = list(order.products.all()), list(order.batches.all())
    if not products:
        add("products", "还没有产品。")
    total = 0
    for index, product in enumerate(products, 1):
        name = product.name or f"第{index}个产品"
        if not product.name:
            add("products", f"第{index}个产品还没填品名。")
        if not any(not line.is_sample for line in product.lines.all()):
            add("products", f"“{name}”还没有数量。")
        for line in product.lines.all():
            where = f"“{name}”{line.color}"
            if not line.quantity:
                add("products", f"{where}还没填数量。")
            if line.unit_price is None or (not line.is_sample and line.unit_price == 0):
                add("products", f"{where}还没填单价。")
            total += line.amount
    if order.deposit_amount and order.deposit_amount > total:
        add("deposit_amount", "定金比总金额还多。")
    _check_delivery(order, products, batches, add)
    return problems


def _check_delivery(order, products, batches, add):
    signed = order.signed_on
    if order.delivery_kind == DeliveryKind.AFTER_READY:
        if not order.delivery_days:
            add("delivery_days", "还没填条件齐后几天交货。")
        return
    if order.delivery_kind == DeliveryKind.BATCHES:
        if not batches:
            add("batches", "选了分批，还没有填批次。")
        for index, batch in enumerate(batches, 1):
            if not batch.delivery_on:
                add("batches", f"第{index}批还没填交期。")
            elif signed and batch.delivery_on < signed:
                add("batches", f"第{index}批的交期比签约日期还早。")
        quantities = [row for batch in batches for row in batch.quantities.all()]
        for product in products:
            for line in product.lines.all():
                planned = sum(row.quantity for row in quantities if row.line_id == line.pk)
                if batches and not line.is_sample and planned != (line.quantity or 0):
                    add("batches", f"“{product.name}”{line.color}各批加起来是 {planned}，和数量 {line.quantity or 0} 对不上。")
        return
    if order.delivery_kind == DeliveryKind.TEXT and not order.delivery_text.strip():
        add("delivery_text", "还没写交期。")
    if not order.delivery_on:
        add("delivery_on", "还没填预计日期。" if order.delivery_kind == DeliveryKind.TEXT else "还没填交期。")
    elif signed and order.delivery_on < signed:
        add("delivery_on", "交期比签约日期还早，请核对年份。")
