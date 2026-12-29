"""订单里要变成一句话的东西：交期、付款方式。合同、列表、检查都用这里的，不各写一份。"""
from datetime import timedelta

from .models import DeliveryKind


def chinese_date(value):
    return f"{value.year}年{value.month}月{value.day}日"


def delivery_date(order, batches):
    """用来倒计时的日期；条件还没齐、日期还没填的返回 None。"""
    if order.delivery_kind == DeliveryKind.AFTER_READY:
        if order.delivery_ready_on and order.delivery_days:
            return order.delivery_ready_on + timedelta(days=order.delivery_days)
        return None
    if order.delivery_kind == DeliveryKind.BATCHES:
        return min((batch.delivery_on for batch in batches if batch.delivery_on), default=None)
    return order.delivery_on


def delivery_sentence(order, batches):
    if order.delivery_kind == DeliveryKind.AFTER_READY:
        deposit = "付清定金、" if order.deposit_amount else ""
        return f"合同确认后，{deposit}确认好唛头和样品起{order.delivery_days or ''}天内完货。"
    if order.delivery_kind == DeliveryKind.BATCHES:
        parts = [f"第{index}批{chinese_date(batch.delivery_on) if batch.delivery_on else ''}前" for index, batch in enumerate(batches, 1)]
        return f"分批完货：{'，'.join(parts)}。"
    if order.delivery_kind == DeliveryKind.TEXT:
        text = order.delivery_text.strip()
        return text if not text or text[-1] in "。！!" else f"{text}。"
    return f"{chinese_date(order.delivery_on)}前完货。" if order.delivery_on else ""
