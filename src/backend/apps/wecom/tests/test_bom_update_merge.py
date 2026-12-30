"""BOM 资料变更通知按收件人合并：真实登记、收件规则和发送队列，企微网络只验证调用次数。"""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.boms.services import update_bom_lines
from apps.core.audit import write_audit_log
from apps.organizations.models import EmployeeRoleAssignment
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import NotificationDelivery, NotificationEvent, WeComBinding, WeComConfig
from apps.wecom.notification_selectors import inbox_queryset, unread_count

from .test_notifications import SETTINGS, create_rule, employee, grant_role
from .test_task_bom_notifications import aggregation_fixture, request_for


@override_settings(**SETTINGS)
class BomUpdateMergeTests(TransactionTestCase):
    def setUp(self):
        self.f = aggregation_fixture(saved_rule=False)
        # 夹具按旧规则准备好资料后再打开岗位规则，只统计本组自己登记的通知。
        policy = override_settings(CONFIRMED_ROLE_POLICY_ENABLED=True)
        policy.enable()
        self.addCleanup(policy.disable)
        self.first, self.second = employee("BOM_MERGE_FIRST"), employee("BOM_MERGE_SECOND")
        role = grant_role(self.first, "TECHNICAL", "boms.view_bom")
        EmployeeRoleAssignment.objects.create(employee=self.second, role_profile=role,
                                              effective_from=timezone.now() - timedelta(minutes=1))
        create_rule("BOM_UPDATED", self.f.employee, ["TECHNICAL"], recipient_scope="ROLE_POLICY")
        config = WeComConfig.objects.create(enabled=True, secret_ciphertext=encrypt_secret("bom-update-merge-test-only"))
        for member in (self.first, self.second):
            WeComBinding.objects.create(employee=member, corp_id=config.corp_id, user_id=member.employee_code,
                                        member_name=member.display_name, source="MANUAL",
                                        created_by_employee=self.f.employee)

    def edited(self, actor=None, bom=None):
        """每次保存 BOM 都写这条审计，通知由审计登记。"""
        log = write_audit_log(object_type="BOM", action="UPDATE", object_id=(bom or self.f.bom).pk,
                              actor_employee=actor or self.f.employee)
        return NotificationEvent.objects.get(event_code="BOM_UPDATED", object_id=str(log.pk))

    def age(self, minutes):
        for event in NotificationEvent.objects.all():
            NotificationEvent.objects.filter(pk=event.pk).update(created_at=event.created_at - timedelta(minutes=minutes))

    def send(self):
        """执行一轮发送，返回本轮收到企业微信的人。"""
        with patch("apps.wecom.notification_services.WeComClient.send_text_notice",
                   return_value={"msgid": "bom-update"}) as sender:
            call_command("process_notification_deliveries", execute=True, stdout=StringIO())
        return sorted(call.args[0] for call in sender.call_args_list)

    def wecom(self, event, member):
        row = NotificationDelivery.objects.get(channel="WECOM", recipient__event=event, recipient__employee=member)
        return row.status, row.error_code, row.attempt_count

    def listed(self, member):
        return set(inbox_queryset(member.pk).values_list("event_id", flat=True))

    @override_settings(WECOM_NOTIFICATIONS_ENABLED=False)
    def test_off_merges_three_saves_before_skipping_the_last(self):
        for _ in range(3):
            self.f.bom.refresh_from_db()
            update_bom_lines(bom=self.f.bom, sections=[], actor_employee=self.f.employee,
                             request=request_for(self.f, self.f.bom))
            self.assertEqual(self.send(), [])
        first, second, last = NotificationEvent.objects.filter(event_code="BOM_UPDATED").order_by("created_at", "pk")
        for member in (self.first, self.second):
            for old in (first, second):
                self.assertEqual(self.wecom(old, member), ("SKIPPED", "EVENT_STALE", 0))
            self.assertEqual(self.wecom(last, member), ("PENDING", "", 0))
        self.age(11)
        self.assertEqual(self.send(), [])
        for member in (self.first, self.second):
            self.assertEqual(self.wecom(last, member), ("SKIPPED", "WECOM_NOTIFICATIONS_OFF", 0))
            self.assertEqual(self.listed(member), {last.pk})
            self.assertEqual(unread_count(member.pk), 1)

    def test_reopening_during_bom_wait_does_not_backfill(self):
        with override_settings(WECOM_NOTIFICATIONS_ENABLED=False):
            event = self.edited()
            self.assertEqual(self.wecom(event, self.first), ("PENDING", "", 0))
        with override_settings(WECOM_NOTIFICATIONS_ENABLED=True):
            self.age(11)
            self.assertEqual(self.send(), [])
        self.assertEqual(self.wecom(event, self.first), ("SKIPPED", "WECOM_NOTIFICATIONS_OFF", 0))
        self.assertEqual(self.listed(self.first), {event.pk})

    def test_repeated_saves_send_and_list_only_the_last_one(self):
        for _ in range(3):
            self.f.bom.refresh_from_db()
            update_bom_lines(bom=self.f.bom, sections=[], actor_employee=self.f.employee,
                             request=request_for(self.f, self.f.bom))
        *merged, last = NotificationEvent.objects.filter(event_code="BOM_UPDATED").order_by("created_at", "pk")
        self.assertEqual(len(merged), 2)
        for member in (self.first, self.second):
            self.assertEqual([self.wecom(event, member) for event in merged], [("SKIPPED", "EVENT_STALE", 0)] * 2)
            self.assertEqual(self.wecom(last, member), ("PENDING", "", 0))
            self.assertEqual(self.listed(member), {last.pk})
            self.assertEqual(unread_count(member.pk), 1)
            self.assertEqual(inbox_queryset(member.pk, unread_only=True).count(), 1)
        self.age(9)
        self.assertEqual(self.send(), [])
        self.age(2)
        self.assertEqual(self.send(), ["BOM_MERGE_FIRST", "BOM_MERGE_SECOND"])

    def test_editor_still_hears_about_the_change_a_colleague_made_before(self):
        by_first = self.edited(self.first)
        by_second = self.edited(self.second)
        # 自己改的不通知自己：第二人只有第一人的那条，不能被自己的保存顶掉。
        self.assertEqual(self.listed(self.first), {by_second.pk})
        self.assertEqual(self.listed(self.second), {by_first.pk})
        self.assertEqual(self.wecom(by_first, self.second), ("PENDING", "", 0))
        self.age(11)
        self.assertEqual(self.send(), ["BOM_MERGE_FIRST", "BOM_MERGE_SECOND"])

    def test_different_boms_are_not_merged(self):
        events = [self.edited(bom=bom) for bom in self.f.boms]
        self.assertEqual(self.listed(self.first), {event.pk for event in events})
        self.age(11)
        self.assertEqual(self.send(), ["BOM_MERGE_FIRST"] * 2 + ["BOM_MERGE_SECOND"] * 2)

    def test_save_after_sending_notifies_again_and_keeps_the_sent_record(self):
        sent = self.edited()
        self.age(11)
        self.assertEqual(len(self.send()), 2)
        again = self.edited()
        self.assertEqual(self.wecom(sent, self.first), ("ACCEPTED", "", 1))
        self.assertEqual(self.listed(self.first), {sent.pk, again.pk})
        self.assertEqual(unread_count(self.first.pk), 2)
        self.age(11)
        self.assertEqual(len(self.send()), 2)
