from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.ai_gateway.models import AISettings
from apps.mailer.devtools import samples
from apps.mailer.inbound.service import reclassify, store_message
from apps.mailer.models import InboundMessage, OutboundMessage, OutboundStatus, Suppression
from apps.mailer.queue import process_next
from apps.mailer.transport.base import GuardedSender, InboundRaw
from apps.mailer.transport.fake import FakeMailFetcher, FakeMailSender
from apps.organizations.models import Employee
from apps.outreach import replies, sequences, signals
from apps.outreach.models import InboundLink

from .test_api import grant
from .test_sequences import BASE, WORKDAY, Fixture, fake_llm


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"],
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class ReplyFlowTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        from apps.mailer.models import SendSettings

        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 0
        config.save()
        self.sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=fake_llm())
        sequences.approve(sequence=self.sequence, actor_employee=self.employee)
        with self.captureOnCommitCallbacks(execute=True):
            process_next(uuid4(), sender=GuardedSender(FakeMailSender()), now=WORKDAY)
        self.first = OutboundMessage.objects.get(pk=self.sequence.drafts.get(step_number=1).outbound_message_id)
        self.assertEqual(self.first.status, "SENT")

    def receive(self, raw, uid="1"):
        with self.captureOnCommitCallbacks(execute=True):
            return store_message(self.mailbox, InboundRaw(uid=uid, raw_bytes=raw))

    def test_reply_stops_sequence_and_waits_for_owner(self):
        inbound = self.receive(samples.reply(sender="Anna <anna@nordicpatio.example>", to=self.mailbox.email_address,
                                             original_id=self.first.message_id))
        self.sequence.refresh_from_db()
        self.assertEqual((self.sequence.status, self.sequence.stop_reason), ("STOPPED", "对方回信"))
        self.assertEqual(OutboundMessage.objects.filter(status=OutboundStatus.CANCELLED).count(), 4)
        link = InboundLink.objects.get(inbound=inbound)
        self.assertEqual((link.contact, link.sequence, link.owner_employee, link.handled_at), (self.contact, self.sequence, self.employee, None))
        inbound.refresh_from_db()
        self.assertIn("已停止这组开发信", inbound.action_taken)
        self.assertFalse(Suppression.objects.exists())
        replies.mark_handled(link=link, employee=self.employee)
        link.refresh_from_db()
        self.assertIsNotNone(link.handled_at)

    def listen(self, listener=None):
        heard = []
        listener = listener or (lambda sender, **kwargs: heard.append(kwargs))
        signals.customer_replied.connect(listener, weak=False)
        self.addCleanup(signals.customer_replied.disconnect, listener)
        return heard

    def test_customer_reply_tells_only_the_owner(self):
        heard = self.listen()
        auto = self.receive(samples.auto_reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address,
                                               original_id=self.first.message_id))
        self.receive(samples.reply(sender="stranger@else.example", to=self.mailbox.email_address, original_id=""), uid="2")
        self.assertEqual(heard, [])  # 自动回复、对不上人的信：不通知
        inbound = self.receive(samples.reply(sender="Anna <anna@nordicpatio.example>", to=self.mailbox.email_address,
                                             original_id=self.first.message_id), uid="3")
        link = InboundLink.objects.get(inbound=inbound)
        self.assertEqual(len(heard), 1)
        self.assertEqual((heard[0]["link_id"], heard[0]["owner_employee_id"]), (link.pk, self.employee.pk))
        notice = heard[0]["notice"]
        self.assertEqual((notice["company_name"], notice["contact_name"], notice["contact_email"], notice["subject"], notice["page"]),
                         ("Nordic Patio AB", "Anna Lind", "anna@nordicpatio.example", "Re: Outdoor furniture", "/outreach/inbound"))
        with self.captureOnCommitCallbacks(execute=True):
            reclassify(auto, "REPLY")
        self.assertEqual(len(heard), 1)  # 人工改分类：业务员自己在看，不再通知

    def test_a_broken_listener_does_not_stop_reply_handling(self):
        def broken(sender, **kwargs):
            raise RuntimeError("企业微信连不上")

        self.listen(broken)
        with self.assertLogs("apps.outreach.replies", level="ERROR"):
            self.receive(samples.reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address,
                                       original_id=self.first.message_id))
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "STOPPED")

    def test_auto_reply_keeps_sequence(self):
        inbound = self.receive(samples.auto_reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address,
                                                  original_id=self.first.message_id))
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "ACTIVE")
        link = InboundLink.objects.get(inbound=inbound)
        self.assertIsNotNone(link.handled_at)
        inbound.refresh_from_db()
        self.assertIn("不停发", inbound.action_taken)

    def test_bounce_suppresses_and_stops(self):
        self.receive(samples.dsn_bounce(mailbox=self.mailbox.email_address, failed="anna@nordicpatio.example",
                                        original_id=self.first.message_id))
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "STOPPED")
        self.assertEqual(Suppression.objects.get().reason, "HARD_BOUNCE")

    def test_ai_reads_reply_when_switched_on(self):
        # 收信时 AI 开关关着（测试里不连真模型）；打开后用假 AI 重跑一次，检查结果写进对应关系
        llm = FakeLLMClient({"outreach.classify_reply": {"label": "QUESTION", "summary_zh": "对方要目录和小餐桌椅的照片。"}})
        raw = samples.reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address, original_id=self.first.message_id)
        inbound = self.receive(raw)
        AISettings.objects.update(classify_replies=True)
        replies.on_inbound_received(inbound_id=inbound.pk, llm=llm)
        link = InboundLink.objects.get(inbound=inbound)
        self.assertEqual((link.ai_label, link.ai_summary_zh), ("QUESTION", "对方要目录和小餐桌椅的照片。"))

        llm = FakeLLMClient({"outreach.classify_reply": {"label": "UNSUBSCRIBE", "summary_zh": "对方不想再收到邮件。"}})
        other = samples.reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address,
                              original_id=self.first.message_id, text="We are all set, thanks.")
        AISettings.objects.update(classify_replies=False)
        second = self.receive(other, uid="2")
        AISettings.objects.update(classify_replies=True)
        replies.on_inbound_received(inbound_id=second.pk, llm=llm)
        second.refresh_from_db()
        self.assertEqual((second.category, second.classified_by), ("UNSUBSCRIBE", "AI"))
        self.assertTrue(Suppression.objects.filter(email="anna@nordicpatio.example", reason="UNSUBSCRIBE").exists())

    def test_ai_off_by_default_and_unknown_sender_needs_person(self):
        self.assertFalse(AISettings.load().classify_replies)
        inbound = self.receive(samples.reply(sender="stranger@else.example", to=self.mailbox.email_address, original_id=""))
        link = InboundLink.objects.get(inbound=inbound)
        self.assertEqual((inbound.category, link.contact, link.handled_at, link.ai_label), ("OTHER", None, None, ""))
        self.assertEqual(link.owner_employee, self.employee)  # 对不上人时交给邮箱负责人
        self.assertEqual(InboundMessage.objects.count(), 1)


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"], OUTREACH_DEV_IMAP_HOSTS=["imap-dev"],
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class InboundApiTests(Fixture, APITestCase):
    def setUp(self):
        self.make_world()
        grant(self.user, "outreach.view_inboundlink", "outreach.change_inboundlink", "mailer.view_sendsettings",
              "mailer.change_mailbox")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        self.headers = {"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value}
        self.sent = OutboundMessage.objects.create(
            idempotency_key="api-1", mailbox=self.mailbox, from_address=self.mailbox.email_address,
            to_address="anna@nordicpatio.example", subject="Aluminium bistro sets", status="SENT",
            sent_at=timezone.now(), message_id="<api-1@hitree.test>")

    def call(self, method, path, data=None, etag=None):
        headers = dict(self.headers, **({"HTTP_IF_MATCH": etag} if etag else {}))
        return getattr(self.client, method)(path, data or {}, format="json", **headers)

    def receive(self, raw, uid="1"):
        with self.captureOnCommitCallbacks(execute=True):
            return store_message(self.mailbox, InboundRaw(uid=uid, raw_bytes=raw))

    def test_list_detail_handle_and_reclassify(self):
        self.receive(samples.reply(sender="Anna <anna@nordicpatio.example>", to=self.mailbox.email_address,
                                   original_id="<api-1@hitree.test>"))
        self.receive(samples.auto_reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address), uid="2")
        summary = self.client.get(f"{BASE}/inbound/summary/").data["data"]
        self.assertEqual(summary["unhandled"], 1)
        listing = self.client.get(f"{BASE}/inbound/", {"handled": "false"}).data["data"]
        self.assertEqual([(row["category"], row["company_name"], row["contact_name"]) for row in listing],
                         [("REPLY", "Nordic Patio AB", "Anna Lind")])
        by_contact = self.client.get(f"{BASE}/inbound/", {"contact_id": str(self.contact.pk)}).data["data"]
        self.assertEqual(len(by_contact), 2)

        link_id = listing[0]["id"]
        detail = self.client.get(f"{BASE}/inbound/{link_id}/")
        self.assertEqual(detail.data["data"]["outbound_subject"], "Aluminium bistro sets")
        self.assertIn("catalogue", detail.data["data"]["text_body"])
        etag = detail["ETag"]
        self.assertEqual(self.call("post", f"{BASE}/inbound/{link_id}/handle/").status_code, 428)
        handled = self.call("post", f"{BASE}/inbound/{link_id}/handle/", {"handled": True}, etag)
        self.assertEqual(handled.status_code, 200, handled.data)
        self.assertEqual((handled.data["data"]["handled"], handled.data["data"]["handled_by_name"]), (True, "审核员"))

        response = self.call("post", f"{BASE}/inbound/{link_id}/reclassify/", {"category": "UNSUBSCRIBE"}, handled["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data["data"]["category"], response.data["data"]["classified_by"]), ("UNSUBSCRIBE", "MANUAL"))
        self.assertTrue(Suppression.objects.filter(email="anna@nordicpatio.example").exists())

    def test_other_salesperson_sees_nothing(self):
        self.receive(samples.reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address,
                                   original_id="<api-1@hitree.test>"))
        other_user = get_user_model().objects.create_user(username="other_sales")
        Employee.objects.create(user=other_user, employee_code="OTHERSALES", display_name="别人")
        grant(other_user, "outreach.view_inboundlink")
        client = APIClient()
        client.force_login(other_user)
        self.assertEqual(client.get(f"{BASE}/inbound/").data["data"], [])
        self.assertEqual(client.get(f"{BASE}/inbound/summary/").data["data"]["unhandled"], 0)

    def test_imap_settings_and_test_receive(self):
        page = self.client.get(f"{BASE}/send-settings/")
        box = page.data["data"]["mailboxes"][0]
        self.assertEqual((box["imap_enabled"], box["use_for_sending"]), (False, True))
        path = f"{BASE}/send-settings/mailboxes/{self.mailbox.pk}/"
        bad = self.call("patch", path, {"imap_enabled": True}, box["version"])
        self.assertEqual(bad.status_code, 400)
        ok = self.call("patch", path, {"imap_enabled": True, "imap_host": "IMAP-DEV", "imap_port": 1143,
                                       "imap_security": "NONE"}, box["version"])
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual(ok.data["data"]["mailboxes"][0]["imap_host"], "imap-dev")
        box = ok.data["data"]["mailboxes"][0]
        bad = self.call("patch", path, {"signature": "{{brand}}"}, box["version"])
        self.assertEqual(bad.status_code, 400)
        ok = self.call("patch", path, {"signature": " {{sender_name}} | Sales  \r\nHitree\n"}, box["version"])
        self.assertEqual(ok.data["data"]["mailboxes"][0]["signature"], "{{sender_name}} | Sales\nHitree")
        with patch("apps.mailer.inbound.service.get_mail_fetcher") as get_fetcher:
            get_fetcher.return_value = FakeMailFetcher(fail={self.mailbox.email_address: "AUTH_FAILED"})
            result = self.call("post", f"{path}test-receive/")
        self.assertEqual((result.status_code, result.data["ok"], result.data["error_code"]), (200, False, "AUTH_FAILED"))
        self.assertIn("密码", result.data["message"])
        with patch("apps.mailer.inbound.service.get_mail_fetcher") as get_fetcher:
            get_fetcher.return_value = FakeMailFetcher()
            result = self.call("post", f"{path}test-receive/")
        self.assertEqual((result.data["ok"], result.data["message"]), (True, "连接成功，没有新邮件。"))
        box = self.client.get(f"{BASE}/send-settings/").data["data"]["mailboxes"][0]
        self.assertEqual(box["imap_error_code"], "")
        self.assertIsNotNone(box["imap_checked_at"])
