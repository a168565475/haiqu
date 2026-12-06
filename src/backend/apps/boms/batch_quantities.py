import re
from decimal import Decimal
from typing import NamedTuple


BREAKDOWN_KEY = "product_batch_breakdown"


def product_batch_breakdowns(task):
    """每个产品行对应的交货批次。没有批次返回空映射，不能归属的批次不分摊。"""
    batches = list(task.delivery_batches.all())
    if not batches:
        return {}
    return _allocate_batches(list(task.products.all()), batches, task.sales_order_delivery_batch_id)


def _allocate_batches(products, batches, source_batch_id):
    if len(products) == 1:
        return {products[0].pk: [batch.quantity for batch in batches]}
    if (source_batch_id and len(batches) == 1
            and all(product.sales_order_delivery_batch_line_id for product in products)
            and batches[0].quantity == sum(product.quantity for product in products)):
        # 从同一销售交付批建立任务时，每个产品行的数量就是本任务实际分到的数量。
        return {product.pk: [Decimal(product.quantity)] for product in products}

    colors = {}
    for product in products:
        color = product.color_name_snapshot.strip()
        if not color or color == "无颜色":
            color = product.customer_color_snapshot.strip()
        if color and color != "无颜色":
            # 接受独立色名和“黄秀#23号银灰色”这样的色号标注，避免把银灰色认作灰色。
            colors[product.pk] = re.compile(rf"(?:^|[^\w]|号){re.escape(color)}(?=$|[^\w])", re.IGNORECASE)
    breakdowns = {product.pk: [] for product in products}
    for batch in batches:
        matches = [pk for pk, color in colors.items() if color.search(batch.note)]
        if len(matches) != 1:
            return dict.fromkeys(breakdowns)  # 任一未分清的批次都可能影响当前款色的合计。
        breakdowns[matches[0]].append(batch.quantity)
    return breakdowns


class BatchComparison(NamedTuple):
    total: Decimal | None
    breakdown: list[Decimal] | None
    difference: Decimal

    def snapshot(self):
        return None if self.breakdown is None else [str(value) for value in self.breakdown]


def compare_batches(breakdowns, product_id, order_quantity, source_quantity):
    parts = breakdowns.get(product_id)
    total = sum(parts, Decimal(0)) if parts is not None else None
    compared = total if total is not None else source_quantity
    difference = compared - order_quantity if compared is not None else Decimal(0)
    return BatchComparison(total, parts if product_id in breakdowns else [], difference)


def saved_batch_comparison(bom):
    if BREAKDOWN_KEY in bom.calculation_summary:
        parts = bom.calculation_summary[BREAKDOWN_KEY]
        return BatchComparison(bom.batch_quantity, None if parts is None else [Decimal(q) for q in parts],
                               bom.quantity_difference)
    if bom.batch_quantity is None:
        return BatchComparison(None, [], bom.quantity_difference)

    # 旧版持久化的是整单合计。单产品快照可继续使用，多产品须重新核实归属。
    task = bom.production_task
    batches = list(task.delivery_batches.all())
    products = list(task.products.all())
    if len(products) == 1:
        return BatchComparison(bom.batch_quantity, [batch.quantity for batch in batches], bom.quantity_difference)
    if not batches or (bom.confirmed_at and any(row.updated_at > bom.confirmed_at for row in [*batches, *products])):
        breakdowns = {bom.product_line_id: None}
    else:
        breakdowns = _allocate_batches(products, batches, task.sales_order_delivery_batch_id)
    return compare_batches(breakdowns, bom.product_line_id, bom.order_quantity, bom.source_quantity)
