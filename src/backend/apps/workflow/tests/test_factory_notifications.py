"""真实 PostgreSQL 测试任务、通知与并发扫描，不连接企业微信。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assistant_api.tests.mcp_client import FactoryMcpClient
from apps.assistant_api.tests.test_factory import CACHES
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.models import NotificationDelivery, NotificationEvent
from apps.wecom.notification_selectors import recipient_payload, unread_count
from apps.wecom.notification_services import process_delivery
from apps.wecom.send_record_selectors import send_record_payload
from apps.workshop_config.models import Workshop
from ..factory_notifications import delivery_summary, notify_work, process_due_reminders
from ..models import FACTORY_WORK_ORIGIN, BusinessTask, FactoryWork

WORK_CACHES = {name: {**cfg, 'LOCATION': 'work-employee-' + name} for name, cfg in CACHES.items()}


class WorkNotificationFixture:
    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.manager = Employee.objects.create(
            user=get_user_model().objects.create_superuser(username="work_manager"),
            employee_code="WORK_MANAGER", display_name="厂长",
        )
        role, _ = RoleProfile.objects.get_or_create(role_code="FACTORY_MANAGER", defaults={
            "auth_group": Group.objects.create(name="work_manager"), "display_name": "厂长",
        })
        self.assignment = EmployeeRoleAssignment.objects.create(
            employee=self.manager, role_profile=role, effective_from=self.now - timedelta(days=1),
        )
        workshop, _ = Workshop.objects.get_or_create(name="金工车间")
        self.worker, self.other = [
            Employee.objects.create(user=get_user_model().objects.create_user(username=code),
                                    employee_code=code, display_name=code, workshop=workshop)
            for code in ("WORK_EMPLOYEE", "WORK_OTHER")
        ]
        self.task = BusinessTask.objects.create(
            created_by_employee=self.manager, assignee_employee=self.worker, origin_code=FACTORY_WORK_ORIGIN,
            title="联系外发厂核对到货时间", due_at=self.now,
        )
        self.work = FactoryWork.objects.create(task=self.task, criteria="提供承诺时间")
        self.reminder = self.task.reminders.create(remind_at=self.now)


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False)
class WorkNotificationTests(WorkNotificationFixture, TestCase):
    def test_personal_inbox_only_and_read_does_not_mean_accepted(self):
        event = notify_work(self.work, "create", version=1)
        self.assertEqual(notify_work(self.work, "create", version=1), event)
        row = event.recipients.get()
        self.assertEqual(row.employee_id, self.worker.pk)
        self.assertEqual(unread_count(self.worker.pk), 1)
        self.assertEqual(unread_count(self.manager.pk), 0)
        self.assertIsNone(delivery_summary(self.work)["read_at"])
        client = APIClient()
        client.force_authenticate(user=self.worker.user)
        url = f"/api/v1/notifications/inbox/{row.pk}/"
        inbox = client.get("/api/v1/notifications/inbox/")
        self.assertEqual(inbox.status_code, 200, inbox.data)
        item = inbox.data["data"][0]
        self.assertIn(self.task.title, item["body"])
        self.assertEqual(item["target"]["route_name"], "factory-work-detail")
        self.assertEqual(item["target"]["params"], {"id": str(self.task.pk)})
        self.assertEqual(client.get(url + "target/").status_code, 200)
        self.assertEqual(client.post(url + "read/").status_code, 200)
        self.assertEqual(unread_count(self.worker.pk), 0)
        status = delivery_summary(self.work)
        self.assertTrue(status["read_at"])
        self.assertEqual(status["channels"]["IN_APP"]["status"], "ACCEPTED")
        self.assertEqual(status["channels"]["WECOM"]["status"], "SKIPPED")
        record = send_record_payload(row.deliveries.get(channel="WECOM"), "BUSINESS")
        self.assertNotIn(self.task.title, record["body"])
        self.assertNotIn(self.task.task_number, record["title"])
        self.task.refresh_from_db()
        self.assertEqual((self.task.status, self.task.business_version), ("PENDING", 1))
        client.force_authenticate(user=self.other.user)
        self.assertEqual(client.get(url).status_code, 404)
        self.assertEqual(client.post(url + "read/").status_code, 404)

    def test_reassignment_removes_access_and_new_assignee_does_not_inherit_receipt(self):
        row = notify_work(self.work, "create", version=1).recipients.get()
        self.task.assignee_employee = self.other
        self.task.save(update_fields=["assignee_employee"])
        self.assertIsNone(delivery_summary(self.work))
        self.assertIsNone(recipient_payload(row, self.worker.user)["target"])
        self.assertNotIn(self.task.title, recipient_payload(row, self.worker.user)["body"])
        self.assertEqual(unread_count(self.worker.pk), 0)
        self.assertEqual(notify_work(self.work, "update", version=2).recipients.get().employee, self.other)

    def test_employee_events_only_notify_manager_and_review_only_notifies_employee(self):
        for action in ("accept", "progress", "blocked", "submit"):
            row = notify_work(self.work, action, version=1).recipients.get()
            self.assertEqual(row.employee, self.manager)
            self.assertTrue(recipient_payload(row, self.manager.user)["target_accessible"])
        for action in ("remind", "verify", "return"):
            row = notify_work(self.work, action, version=1).recipients.get()
            self.assertEqual(row.employee, self.worker)

    def test_due_once_to_both_with_audit_and_no_change_to_business_version(self):
        unrelated = BusinessTask.objects.create(title="其他任务", assignee_employee=self.worker)
        other = unrelated.reminders.create(remind_at=self.now)
        self.assertEqual(process_due_reminders(now=self.now - timedelta(seconds=1)), 0)
        self.assertEqual(process_due_reminders(now=self.now), 1)
        self.task.reminders.create(remind_at=self.now)
        self.assertEqual(process_due_reminders(now=self.now), 0)
        self.assertEqual(process_due_reminders(now=self.now), 0)
        event = NotificationEvent.objects.get(event_code="FACTORY_WORK")
        self.assertCountEqual(event.recipients.values_list("employee_id", flat=True), [self.manager.pk, self.worker.pk])
        self.assertEqual(NotificationDelivery.objects.filter(channel="IN_APP", status="ACCEPTED").count(), 2)
        self.assertFalse(NotificationDelivery.objects.filter(status="PENDING").exists())
        self.assertEqual(self.task.events.get().event_type, "due")
        self.assertEqual(AuditLog.objects.filter(object_type="FACTORY_WORK", object_id=self.task.pk, action="DUE").count(), 1)
        self.task.refresh_from_db()
        self.reminder.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.task.business_version, 1)
        self.assertEqual((self.reminder.status, self.reminder.sent_at), ("SENT", self.now))
        self.assertEqual(other.status, "SCHEDULED")

    @override_settings(FACTORY_WORK_WECOM_ENABLED=True, CACHES=WORK_CACHES)
    def test_inactive_assignee_notifies_only_manager_once_then_reassignment_resumes_due(self):
        self.worker.user.is_active = False
        self.worker.user.save(update_fields=["is_active"])
        self.assertEqual(process_due_reminders(now=self.now), 1)
        self.task.reminders.create(remind_at=self.now)
        self.assertEqual(process_due_reminders(now=self.now), 0)
        event = NotificationEvent.objects.get(event_code="FACTORY_WORK")
        self.assertEqual(event.context["action"], "reassign_needed")
        row = event.recipients.get()
        self.assertEqual(row.employee, self.manager)
        self.assertIn("改派", event.rendered_title)
        self.assertTrue(recipient_payload(row, self.manager.user)["target_accessible"])
        self.assertEqual(row.deliveries.get(channel="IN_APP").status, "ACCEPTED")
        self.assertEqual(row.deliveries.get(channel="WECOM").status, "SKIPPED")
        self.assertIsNone(delivery_summary(self.work))
        self.assertEqual(self.task.events.get().event_type, "reassign_needed")
        self.assertEqual(AuditLog.objects.filter(object_id=self.task.pk, action="REASSIGN_NEEDED").count(), 1)
        self.reminder.refresh_from_db()
        self.assertEqual((self.reminder.status, self.reminder.sent_at), ("SENT", self.now))

        later = self.now + timedelta(hours=1)
        muse = FactoryMcpClient.for_employee(self.manager, self.assignment.role_profile)
        body = {"id": str(self.task.pk), "idempotency_key": "replace-inactive",
                "parameters": {"assignee_id": str(self.other.pk), "due_at": later.isoformat(), "reason": "人员调整"}}
        preview = muse.tool("factory_work_update", phase="preview", **body)
        self.assertEqual(preview["status"], 200, preview)
        result = muse.tool("factory_work_update", phase="execute", confirmed=True,
                           confirmation=preview["data"]["confirmation"], **body)
        self.assertEqual(result["status"], 200, result)
        self.assertEqual(process_due_reminders(now=self.now), 0)
        self.assertEqual(process_due_reminders(now=later), 1)
        self.assertEqual(process_due_reminders(now=later), 0)
        due = NotificationEvent.objects.get(event_code="FACTORY_WORK", context__action="due")
        self.assertCountEqual(due.recipients.values_list("employee_id", flat=True), [self.manager.pk, self.other.pk])
        self.assertFalse(NotificationDelivery.objects.filter(recipient__employee=self.worker).exists())

    def test_inactive_assignee_does_not_disclose_work_after_manager_loses_scope(self):
        self.worker.user.is_active = False
        self.worker.user.save(update_fields=["is_active"])
        with patch("apps.workflow.factory_access._workshops", return_value=[]):
            self.assertEqual(process_due_reminders(now=self.now), 0)
        self.reminder.refresh_from_db()
        self.assertEqual(self.reminder.status, "CLOSED")
        self.assertFalse(NotificationEvent.objects.filter(event_code="FACTORY_WORK").exists())
        self.assertFalse(self.task.events.exists())
        self.assertTrue(AuditLog.objects.filter(object_id=self.task.pk, action="DUE_SKIPPED").exists())

    def test_rescheduled_submitted_and_completed_never_remind(self):
        self.task.due_at += timedelta(hours=1)
        self.task.save(update_fields=["due_at"])
        self.assertEqual(process_due_reminders(now=self.now), 0)
        self.task.reminders.create(remind_at=self.task.due_at)
        self.work.submitted_at = self.now
        self.work.save()
        self.assertEqual(process_due_reminders(now=self.task.due_at), 0)
        self.work.submitted_at = None
        self.work.save()
        self.task.status, self.task.completed_at = "COMPLETED", self.now
        self.task.save(update_fields=["status", "completed_at"])
        self.task.reminders.create(remind_at=self.task.due_at)
        self.assertEqual(process_due_reminders(now=self.task.due_at), 0)
        self.assertEqual(self.task.reminders.filter(status="CLOSED").count(), 3)
        self.assertFalse(NotificationEvent.objects.filter(event_code="FACTORY_WORK").exists())

    def test_role_loss_or_disabled_feature_cannot_notify(self):
        with override_settings(FACTORY_WORK_ENABLED=False):
            self.assertEqual(process_due_reminders(now=self.now), 0)
        self.reminder.refresh_from_db()
        self.assertEqual(self.reminder.status, "SCHEDULED")
        self.assignment.delete()
        self.assertEqual(process_due_reminders(now=self.now), 0)
        self.reminder.refresh_from_db()
        self.assertEqual(self.reminder.status, "CLOSED")
        self.assertFalse(NotificationEvent.objects.filter(event_code="FACTORY_WORK").exists())


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False)
class WorkNotificationWorkerTests(WorkNotificationFixture, TransactionTestCase):
    def test_concurrent_scans_and_single_cycle_command(self):
        barrier = Barrier(2)

        def scan():
            try:
                barrier.wait(timeout=10)
                return process_due_reminders(now=self.now)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(scan) for _ in range(2)]
            self.assertCountEqual([j.result(timeout=20) for j in jobs], [0, 1])
        output = StringIO()
        call_command("process_factory_work_reminders", "--once", stdout=output)
        self.assertIn("0 项", output.getvalue())
        self.assertEqual(self.task.events.filter(event_type="due").count(), 1)
        self.assertEqual(NotificationEvent.objects.filter(event_code="FACTORY_WORK").count(), 1)

    @override_settings(FACTORY_WORK_WECOM_ENABLED=True)
    def test_pending_wecom_rechecks_switch_and_assignment_before_send(self):
        first = notify_work(self.work, "create", version=1).recipients.get().deliveries.get(channel="WECOM")
        second = notify_work(self.work, "remind", version=1).recipients.get().deliveries.get(channel="WECOM")
        self.assertEqual((first.status, second.status), ("PENDING", "PENDING"))
        with patch("apps.wecom.notification_services.WeComClient.send_text_notice") as send:
            with override_settings(FACTORY_WORK_WECOM_ENABLED=False):
                self.assertEqual(process_delivery(first).status, "SKIPPED")
            self.task.assignee_employee = self.other
            self.task.save(update_fields=["assignee_employee"])
            self.assertEqual(process_delivery(second).error_code, "RECIPIENT_NOT_ELIGIBLE")
            send.assert_not_called()
