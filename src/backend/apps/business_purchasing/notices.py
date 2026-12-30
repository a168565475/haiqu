"""一张单子轮到谁了，给他发一条 ERP 消息，点开就是那张订单。"""
from uuid import uuid4

from django.utils import timezone

from apps.wecom.models import NotificationDelivery, NotificationEvent, NotificationRecipient
from apps.wecom.notification_catalog import BIZ_PURCHASING, BIZ_PURCHASING_NAME

from .permissions import VIEW_ORDER, employee_can


def tell(people, order, what, title, body="", *, skip=None, once=False):
    """skip 是自己动手的那个人，不用告诉他；once 的同一件事对同一个人只说一次。看不到订单的人不发。"""
    for person in dict.fromkeys(person for person in people if person and person != skip):
        if not employee_can(person, VIEW_ORDER):
            continue
        key = f"biz-order:{what}:{order.pk}:{person.pk}" + ("" if once else f":{uuid4().hex[:12]}")
        event, created = NotificationEvent.objects.get_or_create(idempotency_key=key, defaults={
            "event_code": BIZ_PURCHASING, "object_type": "business_purchasing.Order", "object_id": str(order.pk), "rule_version": 0,
            "template_name": BIZ_PURCHASING_NAME, "context": {}, "rendered_title": title, "rendered_body": body or title,
            "target": {"target_key": "biz-order", "route_name": "biz-order-detail", "object_id": str(order.pk), "params": {"orderId": str(order.pk)}}})
        if not created:
            continue
        recipient = NotificationRecipient.objects.create(event=event, employee=person, employee_name=person.display_name, scope=BIZ_PURCHASING)
        NotificationDelivery.objects.create(recipient=recipient, channel="IN_APP", idempotency_key=f"{key}:IN_APP", status="ACCEPTED", finished_at=timezone.now())
