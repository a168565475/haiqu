"""真实收信关联、权限和队列，企业微信网关只用隔离替身。"""
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
from threading import Barrier
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.mailer.models import InboundCategory, InboundMessage
from apps.organizations.models import EmployeeRoleAssignment
from apps.outreach import replies, signals
from apps.outreach.models import InboundLink, LeadCompany, LeadContact
from apps.outreach.tests.test_api import grant
from apps.wecom.credentials import encrypt_secret
from apps.wecom.management.commands.configure_production_notification_rules import notification_plan
from apps.wecom.models import (
    NotificationDelivery, NotificationEvent, NotificationRecipient, NotificationRule, WeComBinding, WeComConfig,
)
from apps.wecom.notification_selectors import recipient_target
from apps.wecom.notification_services import preview_rule, process_delivery
from apps.wecom.outreach_notifications import EVENT_CODE, OWNER_SCOPE
from .test_notifications import INBOX_URL, SETTINGS, create_rule, employee, grant_role, rule_data


class ReplyFixture:
    def setUp(self):
        super().setUp()
        self.owner = employee("REPLY_OWNER")
        grant(self.owner.user, "outreach.view_inboundlink")
        self.company = LeadCompany.objects.create(name="示例客户", country_code="SE",
            website_url="https://customer.example.com", owner_employee=self.owner)
        self.contact = LeadContact.objects.create(company=self.company, full_name="Alex", email="alex@example.com")
        self.mail = InboundMessage.objects.create(message_id="<reply@example.com>", from_address=self.contact.email,
            subject="Re: Chair", received_at=timezone.now(), category=InboundCategory.REPLY)
        self.rule = create_rule(EVENT_CODE, self.owner, [])

    def link(self):
        return InboundLink.objects.create(inbound=self.mail, company=self.company, contact=self.contact,
            owner_employee=self.owner)

    def announce(self, link, **extra):
        signals.customer_replied.send(sender=InboundLink, link_id=link.pk, owner_employee_id=self.owner.pk,
            notice={**replies.reply_notice(link, self.mail), **extra})
        return NotificationEvent.objects.get()


@override_settings(**SETTINGS)
class CustomerReplyTests(ReplyFixture, TestCase):
    def test_real_reply_waits_for_commit_and_only_registers_owner(self):
        another = employee("REPLY_OTHER")
        grant(another.user, "outreach.view_inboundlink")
        with patch("apps.wecom.notification_services.WeComClient.send_text_notice") as send:
            with self.captureOnCommitCallbacks(execute=True):
                replies.on_inbound_received(inbound_id=self.mail.pk)
                self.assertFalse(NotificationEvent.objects.exists())
            send.assert_not_called()
        link = InboundLink.objects.get()
        event = NotificationEvent.objects.get()
        self.assertEqual((event.event_code, event.idempotency_key, event.object_type, event.object_id),
            ("OUTREACH_CUSTOMER_REPLIED", f"outreach-reply:{link.pk}", "outreach.InboundLink", str(link.pk)))
        self.assertEqual(event.rendered_title, "客户回信：示例客户")
        received = timezone.localtime(self.mail.received_at).strftime("%Y-%m-%d %H:%M")
        self.assertEqual(event.rendered_body, f"联系人：Alex\n邮箱：alex@example.com\n主题：Re: Chair\n收到时间：{received}")
        recipient = NotificationRecipient.objects.get()
        self.assertEqual((recipient.employee_id, recipient.scope, recipient.role_codes), (self.owner.pk, OWNER_SCOPE, []))
        self.assertEqual(recipient.eligibility_snapshot["required_permissions"], ["outreach.view_inboundlink"])
        self.assertEqual(recipient_target(recipient, self.owner.user), {
            "target_key": "outreach-inbound", "route_name": "outreach-inbound", "object_id": str(link.pk), "params": {},
        })
        self.assertIsNone(recipient_target(recipient, another.user))
        target = f"{INBOX_URL}{recipient.pk}/target/"
        self.client.force_login(another.user)
        self.assertEqual(self.client.get(target).status_code, 404)
        self.client.force_login(self.owner.user)
        self.assertEqual(self.client.get(target).data["data"]["target"], event.target)
        self.assertCountEqual(NotificationDelivery.objects.values_list("channel", "status"),
            [("IN_APP", "ACCEPTED"), ("WECOM", "PENDING")])

    def test_rollback_manual_reclassification_and_auto_reply_are_silent(self):
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                replies.on_inbound_received(inbound_id=self.mail.pk)
                transaction.set_rollback(True)
            replies.on_inbound_received(inbound_id=self.mail.pk, manual=True)
            self.mail.category = InboundCategory.AUTO_REPLY
            self.mail.save()
            replies.on_inbound_received(inbound_id=self.mail.pk)
        self.assertFalse(NotificationEvent.objects.exists())

    def test_ai_fields_are_optional_and_reclassification_cannot_replace_the_snapshot(self):
        link = self.link()
        event = self.announce(link, intent="询价", summary_zh="询问单价", page="https://untrusted.example.com")
        self.assertTrue(event.rendered_body.endswith("\n意向：询价\n中文摘要：询问单价"))
        self.assertEqual(event.target["route_name"], "outreach-inbound")
        self.assertNotIn("page", event.context)
        duplicate = self.announce(link, intent="其他", summary_zh="")
        self.assertEqual((duplicate.pk, duplicate.rendered_body), (event.pk, event.rendered_body))
        self.assertEqual(NotificationDelivery.objects.filter(channel="WECOM").count(), 1)

    def test_external_text_stays_on_one_line_and_fits_the_card(self):
        event = self.announce(self.link(), subject="{{intent}}\r\n" + "长" * 500,
            contact_name="", summary_zh="申请报价" * 500, company_name="示例" * 250)
        self.assertIn("联系人：未填写\n", event.rendered_body)
        self.assertIn("主题：{{intent}} 长", event.rendered_body)
        self.assertNotIn("\n意向：", event.rendered_body)
        self.assertEqual(len(event.rendered_body.splitlines()), 5)
        self.assertLessEqual(len(f"{event.rendered_title}\n\n{event.rendered_body}".encode()), 2048)

    def test_unauthorized_owner_gets_no_delivery(self):
        self.owner.user.user_permissions.clear()
        self.assertEqual(self.announce(self.link()).status, "NO_RECIPIENT")
        self.assertFalse(NotificationRecipient.objects.exists())

    def test_inactive_owner_gets_no_delivery(self):
        self.owner.user.is_active = False
        self.owner.user.save()
        self.assertEqual(self.announce(self.link()).status, "NO_RECIPIENT")

    def test_superuser_does_not_receive_even_when_owner(self):
        self.owner.user.is_superuser = True
        self.owner.user.save()
        self.assertEqual(self.announce(self.link()).status, "NO_RECIPIENT")
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_supervisor_does_not_receive_even_when_owner(self):
        grant(self.owner.user, "outreach.review_all_sequences")
        self.assertEqual(self.announce(self.link()).status, "NO_RECIPIENT")
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_no_broadcast_or_role_selection_and_tampered_owner_is_rejected(self):
        other = employee("REPLY_DIFFERENT")
        grant_role(other, "REPLY_OTHER_ROLE", "outreach.view_inboundlink")
        with self.assertRaises(ValidationError):
            preview_rule(EVENT_CODE, rule_data(EVENT_CODE, ["REPLY_OTHER_ROLE"]), {})
        with self.assertRaises(ValidationError):
            preview_rule(EVENT_CODE, rule_data(EVENT_CODE, [], recipient_scope="ROLE_MEMBERS"), {})
        link = self.link()
        link.owner_employee = other
        link.save()
        self.assertEqual(self.announce(link).status, "NO_RECIPIENT")
        self.assertFalse(NotificationRecipient.objects.exists())

    def test_role_permission_on_owner_cannot_expand_to_other_members(self):
        self.owner.user.user_permissions.clear()
        role = grant_role(self.owner, "REPLY_SELLER", "outreach.view_inboundlink")
        EmployeeRoleAssignment.objects.create(employee=employee("OTHER_SELLER"), role_profile=role,
            effective_from=timezone.now())
        self.assertEqual(self.announce(self.link()).status, "CREATED")
        self.assertEqual(NotificationRecipient.objects.get().employee_id, self.owner.pk)

    def test_disabled_rule_does_not_send_or_backfill(self):
        self.rule.enabled = False
        self.rule.save()
        link = self.link()
        self.assertEqual(self.announce(link).status, "DISABLED")
        self.rule.enabled = True
        self.rule.save()
        self.assertEqual(self.announce(link).status, "DISABLED")
        self.assertFalse(NotificationDelivery.objects.exists())


@override_settings(**SETTINGS)
class ReplyWorkerTests(ReplyFixture, TransactionTestCase):
    def test_reassignment_hides_target_and_cancels_queued_delivery(self):
        link = self.link()
        self.announce(link)
        link.owner_employee = employee("REPLACEMENT")
        link.save()
        self.assertIsNone(recipient_target(NotificationRecipient.objects.get(), self.owner.user))
        with patch("apps.wecom.notification_services.WeComClient.send_text_notice") as send:
            delivery = process_delivery(NotificationDelivery.objects.get(channel="WECOM"))
            self.assertEqual(delivery.error_code, "RECIPIENT_NOT_ELIGIBLE")
            send.assert_not_called()

    def test_permission_checked_again_before_delivery(self):
        self.announce(self.link())
        self.owner.user.user_permissions.clear()
        self.assertIsNone(recipient_target(NotificationRecipient.objects.get(), self.owner.user))
        self.assertEqual(process_delivery(NotificationDelivery.objects.get(channel="WECOM")).error_code,
            "RECIPIENT_NOT_ELIGIBLE")

    def test_concurrent_duplicate_signals_and_delivery_worker(self):
        config = WeComConfig.objects.create(enabled=True, secret_ciphertext=encrypt_secret("isolated-fixture"))
        WeComBinding.objects.create(employee=self.owner, corp_id=config.corp_id,
            user_id="Reply.Member", member_name="测试业务员", source="MANUAL", created_by_employee=self.owner)
        link = self.link()
        barrier = Barrier(2)

        def announce(intent):
            try:
                barrier.wait(timeout=10)
                return self.announce(link, intent=intent).pk
            finally:
                connections.close_all()

        with patch("apps.wecom.notification_services.WeComClient.send_text_notice", return_value={"msgid": "fixture"}) as send:
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(len(set(pool.map(announce, ["询价", ""]))), 1)
            send.assert_not_called()
            for _ in range(2):
                call_command("process_notification_deliveries", execute=True, stdout=StringIO())
            recipient = NotificationRecipient.objects.get()
            send.assert_called_once_with("Reply.Member", title=recipient.event.rendered_title,
                body=recipient.event.rendered_body, url=f"{config.erp_origin}/?notification={recipient.pk}", preview=False)
            self.assertEqual(NotificationDelivery.objects.get(channel="WECOM").status, "ACCEPTED")

    def test_scoped_activation_is_audited_and_never_creates_notifications(self):
        self.rule.delete()
        self.owner.user.is_superuser = True
        self.owner.user.save()
        output = StringIO()
        call_command("configure_production_notification_rules", event_code=EVENT_CODE, stdout=output)
        plan = json.loads(output.getvalue())
        self.assertEqual((plan["create_count"], plan["preserve_count"], plan["will_send"]), (1, 0, False))
        self.assertFalse(NotificationRule.objects.exists())
        for expected in (1, 0):
            output = StringIO()
            call_command("configure_production_notification_rules", event_code=EVENT_CODE, apply=True,
                database_name=connection.settings_dict["NAME"], actor_username=self.owner.user.username,
                expected_digest=notification_plan(EVENT_CODE)["digest"], stdout=output)
            self.assertEqual(json.loads(output.getvalue())["created_count"], expected)
        rule = NotificationRule.objects.get()
        self.assertEqual((rule.event_code, rule.enabled, rule.recipient_scope, rule.recipient_role_codes),
            (EVENT_CODE, True, OWNER_SCOPE, []))
        self.assertEqual(AuditLog.objects.filter(object_type="WECOM_NOTIFICATION", action="RULE_UPDATE").count(), 1)
        self.assertFalse(NotificationEvent.objects.exists())
        with self.assertRaises(CommandError):
            notification_plan("UNREGISTERED")
