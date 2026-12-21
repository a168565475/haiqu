"""07已确认增量：管材外发少回记录、返回岗位及事务；全部限独占测试库。"""
from django.db import transaction
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.outsourcing.models import TubeOutsourcingReceiptLine
from apps.wecom.models import NotificationEvent
from apps.wecom.notification_selectors import recipient_payload

from .test_notifications import SETTINGS, create_rule
from .test_workshop_notifications import receiver


@override_settings(**SETTINGS, TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class TubeShortageNotificationTests(TestCase):
    def setUp(self):
        from apps.outsourcing.tests.test_tube_receipts_api import TubeReceiptsApiTests
        self.f = TubeReceiptsApiTests()
        self.f.setUp()
        self.manager, self.role = receiver("U07_TUBE_DIFF_MANAGER", "outsourcing.view_outsourcingorder")
        create_rule("TUBE_OUTSOURCING_SHORTAGE_RECORDED", self.f.employee, [self.role.role_code])
        self.warehouse, _ = receiver("U07_TUBE_RETURN_KEEPER", "outsourcing.confirm_return_outsourcingorder")
        self.client = APIClient()
        self.client.force_authenticate(self.warehouse.user)

    def test_real_shortage_final_receipt_independent_of_dispatch_source_and_idempotent(self):
        for source_kind in ("RAW_PIPE", "METAL"):
            with self.subTest(source_kind=source_kind):
                order = self.f.dispatched(source_kind, "20")
                payload = self.f.receipt_payload(order, "18", "少回2支")
                saved = self.f.receive_final(order, payload, client=self.client)
                self.assertEqual(saved.status_code, 201, saved.data)
                line = TubeOutsourcingReceiptLine.objects.get(receipt__order_id=order["id"])
                event = NotificationEvent.objects.get(event_code="TUBE_OUTSOURCING_SHORTAGE_RECORDED", object_id=str(line.pk))
                self.assertEqual(event.context["quantity"], "2")
                self.assertEqual(event.context["unit"], "支")
                self.assertEqual(event.recipients.get().employee_id, self.manager.pk)
                self.assertEqual(event.target["params"], {"id": order["id"]})
                self.assertTrue(recipient_payload(event.recipients.get(), self.manager.user)["target_accessible"])
                self.f.receive_final(order, payload, client=self.client, expected=200)
                self.assertEqual(NotificationEvent.objects.filter(event_code="TUBE_OUTSOURCING_SHORTAGE_RECORDED",
                    object_id=str(line.pk)).count(), 1)
                changed = {**payload, "remark": "同请求换内容"}
                self.f.receive_final(order, changed, client=self.client, expected=409)
        self.assertEqual(NotificationEvent.objects.filter(event_code="TUBE_OUTSOURCING_SHORTAGE_RECORDED").count(), 2)

    def test_full_receipt_does_not_notify_and_failed_transaction_does_not_keep_shortage(self):
        order = self.f.dispatched("RAW_PIPE", "20")
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with transaction.atomic():
                self.f.receive_final(order, self.f.receipt_payload(order, "18", "少回"), client=self.client)
                self.assertTrue(NotificationEvent.objects.filter(event_code="TUBE_OUTSOURCING_SHORTAGE_RECORDED").exists())
                raise RuntimeError("rollback")
        self.assertFalse(NotificationEvent.objects.filter(event_code="TUBE_OUTSOURCING_SHORTAGE_RECORDED").exists())
        self.f.receive_final(order, self.f.receipt_payload(order, "20", ""), client=self.client)
        self.assertFalse(NotificationEvent.objects.filter(event_code="TUBE_OUTSOURCING_SHORTAGE_RECORDED").exists())
