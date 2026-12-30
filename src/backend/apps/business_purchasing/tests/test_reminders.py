from datetime import date, datetime, timedelta
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.utils import timezone

from apps.business_purchasing import approvals, reminders, robot
from apps.business_purchasing.models import BizOrder, BizReminderRule, BizSample, BizShipment
from apps.wecom.models import NotificationEvent, NotificationRecipient

from .support import FOLLOWER, OWN_ORDER, ROOT, BusinessPurchasingCase

TODAY = date(2026, 3, 11)  # 星期三


class ReminderTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.sales, self.follower, self.buyer_person = self.person("业务甲", OWN_ORDER), self.person("跟单乙", FOLLOWER), self.person("采购丙", FOLLOWER)
        self.rule = BizReminderRule.objects.create(enabled=True)

    def active(self, due, order_no="T1", **changes):
        order = self.signed(self.sales, order_no=order_no, delivery_on=str(due), order_follower=str(self.follower.employee.pk),
                            purchaser=str(self.buyer_person.employee.pk), **changes)
        return BizOrder.objects.get(pk=order)

    def found(self, today=TODAY, last=None):
        """{姓名: 正文}"""
        last = last or today - timedelta(days=1)
        return {person.display_name: body for person, _title, body in reminders.digests(today, self.rule, last_run_on=last)}

    def test_countdown_days(self):
        self.active(TODAY + timedelta(days=7))
        self.assertEqual(self.found(), {"业务甲": "快到交期：T1 一号 还有 7 天", "跟单乙": "快到交期：T1 一号 还有 7 天"})
        self.assertEqual(self.found(TODAY + timedelta(days=1)), {})
        self.assertIn("还有 3 天", self.found(TODAY + timedelta(days=4))["业务甲"])
        self.assertIn("今天", self.found(TODAY + timedelta(days=7))["业务甲"])

    def test_overdue_first_day_then_every_third_and_adds_the_purchaser(self):
        self.active(TODAY)
        days = [offset for offset in range(1, 9) if self.found(TODAY + timedelta(days=offset))]
        self.assertEqual(days, [1, 4, 7])
        self.assertEqual(set(self.found(TODAY + timedelta(days=1))), {"业务甲", "跟单乙", "采购丙"})

    def test_stops_once_shipped(self):
        order = self.active(TODAY + timedelta(days=3))
        BizShipment.objects.create(order=order, shipped_on=TODAY, quantity=502)
        self.assertIn("快到交期", self.found()["业务甲"])
        BizShipment.objects.create(order=order, shipped_on=TODAY, quantity=1)
        self.assertEqual(self.found(), {})

    def test_each_batch_counts_on_its_own(self):
        order = self.active(TODAY, delivery_kind="BATCHES", batches=[
            {"delivery_on": str(TODAY + timedelta(days=3)), "quantities": {"a": 100, "b": 300, "c": 3}},
            {"delivery_on": str(TODAY + timedelta(days=7)), "quantities": {"a": 100}}])
        self.assertEqual(self.found()["业务甲"], "快到交期：T1第1批 一号 还有 3 天；T1第2批 一号 还有 7 天")
        BizShipment.objects.create(order=order, batch=order.batches.first(), shipped_on=TODAY, quantity=403)
        self.assertEqual(self.found()["业务甲"], "快到交期：T1第2批 一号 还有 7 天")

    def test_invoice_after_three_days_then_mondays(self):
        order = self.active(TODAY + timedelta(days=60))
        BizShipment.objects.create(order=order, shipped_on=TODAY, quantity=5)
        days = [offset for offset in range(0, 13) if any("催发票" in body for body in self.found(TODAY + timedelta(days=offset)).values())]
        self.assertEqual(days, [3, 5, 12])
        self.assertEqual(set(self.found(TODAY + timedelta(days=3))), {"跟单乙", "采购丙"})
        BizOrder.objects.update(taxed=False)
        self.assertEqual(self.found(TODAY + timedelta(days=3)), {})

    def test_sample_refund_day_after_then_mondays(self):
        BizSample.objects.create(sample_no="YP1", name="椅", supplier=self.supplier, purchaser=self.buyer_person.employee, fee=300, refund="WAITING", refund_due_on=TODAY)
        days = [offset for offset in range(0, 13) if self.found(TODAY + timedelta(days=offset))]
        self.assertEqual(days, [1, 5, 12])
        self.assertEqual(self.found(TODAY + timedelta(days=1)), {"采购丙": "样品费该退：YP1 一号 300.00"})

    def test_missed_days_are_caught_up_with_todays_state(self):
        self.active(TODAY + timedelta(days=3))
        later = TODAY + timedelta(days=1)
        self.assertEqual(self.found(later, last=later - timedelta(days=1)), {})
        self.assertIn("还有 2 天", self.found(later, last=TODAY - timedelta(days=1))["业务甲"])

    def test_old_contracts_and_finished_orders_are_left_alone(self):
        self.active(TODAY)
        BizOrder.objects.update(status="COMPLETED", imported_from="旧.xls")
        self.assertEqual(self.found(TODAY + timedelta(days=1)), {})

    def test_people_without_permission_get_nothing(self):
        order = self.active(TODAY)
        BizOrder.objects.filter(pk=order.pk).update(order_follower=self.person("没权限").employee)
        missed, tomorrow = [], TODAY + timedelta(days=1)
        self.assertNotIn("没权限", [row[0].display_name for row in reminders.digests(tomorrow, self.rule, missed=missed)])
        self.assertEqual(missed, ["没权限"])

    def test_sent_once_a_day_after_nine(self):
        # 假装是明天：权限是现在给的，今天早上还没有
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.active(tomorrow + timedelta(days=3))

        def at(hour):
            now = datetime(tomorrow.year, tomorrow.month, tomorrow.day, hour, tzinfo=ZoneInfo("Asia/Shanghai"))
            return patch("django.utils.timezone.now", return_value=now)

        with at(8):
            self.assertIsNone(reminders.run_if_due())
        with at(9):
            self.assertEqual(reminders.run_if_due(), 2)
            self.assertIsNone(reminders.run_if_due())
            self.assertEqual(reminders.send_today(), 0)
        self.assertEqual(NotificationEvent.objects.count(), 2)
        row = self.sales.get("/api/v1/notifications/inbox/").data["data"][0]
        self.assertEqual((row["event_name"], row["title"], row["target"]["route_name"]), ("采购提醒", "采购提醒：快到交期 1 张", "biz-workbench"))
        recipient = NotificationRecipient.objects.get(employee=self.sales.employee)
        self.assertFalse(reminders.accessible(recipient, self.follower.employee.user))

    def test_the_notification_worker_sends_them(self):
        """借通知后台发；提醒出错时它照常往下跑。"""
        from apps.wecom.management.commands import process_notification_deliveries as worker

        for result, logged in ((2, 0), (RuntimeError("坏了"), 3)):
            with patch.object(reminders, "run_if_due", side_effect=[result]) as run, patch.object(robot, "send_waiting", side_effect=[1, result]) as group, patch.object(approvals, "run", side_effect=[None, result]) as asked, patch.object(worker.logger, "exception") as log, \
                    patch.object(worker, "close_old_connections"), patch.object(worker.time, "sleep", side_effect=[None, KeyboardInterrupt]):
                call_command("process_notification_deliveries", watch=True, execute=True, stdout=StringIO())
            self.assertEqual((run.call_count, group.call_count, asked.call_count, log.call_count), (1, 2, 2, logged))

    def test_off_means_nothing_is_sent(self):
        self.active(timezone.localdate() + timedelta(days=3))
        BizReminderRule.objects.update(enabled=False)
        self.assertEqual((reminders.send_today(), reminders.run_if_due()), (0, None))

    def test_settings_page(self):
        manager = self.person("主管", {"manage_bizsettings": "MODULE"})
        self.active(timezone.localdate() + timedelta(days=5))
        self.assertEqual(manager.get(f"{ROOT}reminders/").data["data"]["today"], [])
        saved = self.post(manager, "reminders/", {"enabled": True, "delivery_days": [1, 5, 5], "invoice_days": 2}, method="put").data["data"]
        self.assertEqual((saved["delivery_days"], [row["name"] for row in saved["today"]]), ([5, 1], ["业务甲", "跟单乙"]))
        self.assertEqual(self.post(manager, "reminders/send/").data["data"]["sent"], 2)
        self.assertEqual(self.post(self.sales, "reminders/send/").status_code, 403)
        self.assertEqual(self.post(manager, "reminders/", {"enabled": True, "delivery_days": [], "invoice_days": 2}, method="put").status_code, 400)
