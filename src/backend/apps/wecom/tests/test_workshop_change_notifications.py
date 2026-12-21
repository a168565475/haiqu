"""07已确认增量：管材外发少回通知随独立外发终收退役，库内旧规则与旧事件只作停用记录。"""
from uuid import uuid4

from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.wecom.models import NotificationEvent, NotificationRule
from apps.wecom.notification_access import event_object_accessible
from apps.wecom.notification_catalog import registered_event
from apps.wecom.notification_selectors import all_rule_payloads, recipient_payload
from apps.wecom.workshop_change_notifications import CHANGE_EVENTS

from .test_notifications import SETTINGS
from .test_workshop_notifications import receiver

SHORTAGE = "TUBE_OUTSOURCING_SHORTAGE_RECORDED"


class RetiredShortageFixture:
    def setUp(self):
        self.manager, self.role = receiver("U07_TUBE_DIFF_MANAGER", "outsourcing.view_outsourcingorder")
        self.rule = NotificationRule.objects.create(
            event_code=SHORTAGE, name="管材外发少回记录", title_template="管材外发少回",
            body_template="外发单号：{{document_no}}", allowed_variables=["document_no"],
            recipient_role_codes=[self.role.role_code], recipient_scope="ROLE_MEMBERS", enabled=True,
            updated_by_employee=self.manager)
        order_id = str(uuid4())
        self.event = NotificationEvent.objects.create(
            event_code=SHORTAGE, idempotency_key=f"{SHORTAGE}:{uuid4()}:1",
            object_type="outsourcing.TubeOutsourcingReceiptLine", object_id=str(uuid4()), object_version="1",
            context={"document_no": "WG-OLD", "quantity": "2", "unit": "支"}, rule_version=1,
            template_name="管材外发少回记录", rendered_title="管材外发少回", rendered_body="外发单号：WG-OLD",
            target={"target_key": "tube-outsourcing-shortage-detail", "route_name": "workshop-outsourcing-tube-detail",
                    "params": {"id": order_id}})
        self.recipient = self.event.recipients.create(employee=self.manager, employee_name=self.manager.display_name,
                                                      role_codes=[self.role.role_code], scope="ROLE_MEMBERS")
        self.client = APIClient()
        self.client.force_authenticate(self.manager.user)


@override_settings(**SETTINGS, TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class RetiredTubeShortageNotificationTests(RetiredShortageFixture, TestCase):
    def test_shortage_event_is_no_longer_registered_or_configurable(self):
        self.assertFalse(registered_event(SHORTAGE))
        self.assertNotIn(SHORTAGE, CHANGE_EVENTS)
        self.assertNotIn(SHORTAGE, {row["event_code"] for row in all_rule_payloads()})
        self.assertTrue(NotificationRule.objects.filter(event_code=SHORTAGE).exists())

    def test_old_shortage_event_lists_as_retired_without_content_or_target(self):
        response = self.client.get("/api/v1/notifications/inbox/")
        self.assertEqual(response.status_code, 200, response.data)
        row = response.data["data"][0]
        self.assertEqual((row["event_code"], row["event_name"], row["title"]), (SHORTAGE, "已停用的通知", "通知已停用"))
        self.assertFalse(row["target_accessible"])
        self.assertIsNone(row["target"])
        target = self.client.get(reverse("notification-target", kwargs={"recipient_id": self.recipient.pk}))
        self.assertEqual(target.status_code, 404, target.data)
        self.assertFalse(recipient_payload(self.recipient, self.manager.user)["target_accessible"])
        self.assertFalse(event_object_accessible(SHORTAGE, self.event.object_id, self.manager.user))


@override_settings(**SETTINGS, TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class RetiredTubeShortageDeliveryTests(RetiredShortageFixture, TransactionTestCase):
    def test_pending_shortage_delivery_finishes_without_sending(self):
        from apps.wecom.models import NotificationDelivery
        from apps.wecom.notification_services import process_delivery

        delivery = NotificationDelivery.objects.create(recipient=self.recipient, channel="WECOM",
                                                       idempotency_key=f"retired:{self.recipient.pk}:WECOM")
        result = process_delivery(delivery)
        self.assertEqual((result.status, result.error_code, result.attempt_count), ("FAILED", "EVENT_RETIRED", 0))
