"""回信草稿（AI）和从 ERP 发出回信。"""
from uuid import uuid4

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.ai_gateway.models import AISettings
from apps.mailer.devtools import samples
from apps.mailer.inbound.service import store_message
from apps.mailer.models import OutboundMessage, SendSettings
from apps.mailer.queue import build_email, process_next
from apps.mailer.transport.base import GuardedSender, InboundRaw
from apps.mailer.transport.fake import FakeMailSender
from apps.outreach import replies, reply_drafts, sequences
from apps.outreach.models import InboundLink

from .test_api import grant
from .test_sequences import BASE, WORKDAY, Fixture, fake_llm

DRAFT = {"subject": "Re: Aluminium bistro sets",
         "body": "Hi Anna,\n\nThanks for your reply. I will send the catalogue today.\n\nBest regards,\nJack\nHitree",
         "check_zh": ["附上最新目录 PDF"]}


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"], OUTREACH_KB_PROVIDER="fake",
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com", OUTREACH_TEST_RECIPIENTS=["anna@nordicpatio.example"])
class ReplyDraftTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 0
        config.save()
        self.sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=fake_llm())
        sequences.approve(sequence=self.sequence, actor_employee=self.employee)
        with self.captureOnCommitCallbacks(execute=True):
            process_next(uuid4(), sender=GuardedSender(FakeMailSender()), now=WORKDAY)
        self.first = OutboundMessage.objects.get(pk=self.sequence.drafts.get(step_number=1).outbound_message_id)
        raw = samples.reply(sender="Anna <anna@nordicpatio.example>", to=self.mailbox.email_address,
                            original_id=self.first.message_id, text="Please send your catalogue and prices for 500 chairs.")
        with self.captureOnCommitCallbacks(execute=True):
            self.inbound = store_message(self.mailbox, InboundRaw(uid="1", raw_bytes=raw))
        self.link = InboundLink.objects.get(inbound=self.inbound)

    def test_auto_draft_for_question(self):
        AISettings.objects.update(classify_replies=True)
        llm = FakeLLMClient({"outreach.classify_reply": {"label": "QUESTION", "summary_zh": "要目录和报价"},
                             "outreach.reply_draft": DRAFT, "outreach.claims_check": {"statements": []}})
        replies.on_inbound_received(inbound_id=self.inbound.pk, llm=llm)
        self.link.refresh_from_db()
        self.assertEqual((self.link.reply_subject, self.link.reply_check_zh), (DRAFT["subject"], ["附上最新目录 PDF"]))
        prompt = [call for call in llm.calls if call.task == "outreach.reply_draft"][0].user
        self.assertIn("prices for 500 chairs", prompt)  # 客户来信
        self.assertIn(self.first.subject, prompt)  # 我们发的那封
        self.assertIn("SIGN-OFF", prompt)

    def test_no_auto_draft_when_not_interested(self):
        AISettings.objects.update(classify_replies=True)
        llm = FakeLLMClient({"outreach.classify_reply": {"label": "NOT_INTERESTED", "summary_zh": "不需要"},
                             "outreach.reply_draft": DRAFT, "outreach.claims_check": {"statements": []}})
        replies.on_inbound_received(inbound_id=self.inbound.pk, llm=llm)
        self.link.refresh_from_db()
        self.assertEqual(self.link.reply_body, "")

    def test_send_reply_threads_and_skips_footer(self):
        self.mailbox.is_active = True
        self.mailbox.save()
        with self.assertRaises(Exception):  # 占位没填不让发
            reply_drafts.send(self.link, subject="Re: x", body="Price is [price to be confirmed].", employee=self.employee)
        reply_drafts.send(self.link, subject="Re: Aluminium bistro sets", body=DRAFT["body"], employee=self.employee)
        self.link.refresh_from_db()
        message = self.link.reply_message
        self.assertTrue(message.is_reply)
        self.assertEqual((message.to_address, message.in_reply_to), ("anna@nordicpatio.example", self.inbound.message_id))
        self.assertIn(self.inbound.message_id, message.references)
        self.assertIn("> Please send your catalogue", message.text_body)  # 引用对方来信
        self.assertIsNotNone(self.link.handled_at)
        email = build_email(message)
        self.assertEqual(email.text_body, message.text_body)  # 不加退订尾巴
        self.assertNotIn("List-Unsubscribe", email.headers)
        self.assertEqual(email.in_reply_to, self.inbound.message_id)
        # 回信不等对方工作时间：半夜也马上发
        sender = FakeMailSender()
        process_next(uuid4(), sender=GuardedSender(sender), now=WORKDAY.replace(hour=23))
        message.refresh_from_db()
        self.assertEqual(message.status, "SENT")
        with self.assertRaises(Exception):  # 不能回两次
            reply_drafts.send(self.link, subject="Re: again", body="Hi", employee=self.employee)

    def test_inactive_mailbox_cannot_send(self):
        self.mailbox.is_active = False
        self.mailbox.save()
        with self.assertRaises(Exception):
            reply_drafts.send(self.link, subject="Re: x", body="Hi", employee=self.employee)


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class ReplyDraftApiTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        grant(self.user, "outreach.view_inboundlink", "outreach.change_inboundlink")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        self.headers = {"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value}
        raw = samples.reply(sender="anna@nordicpatio.example", to=self.mailbox.email_address, original_id="<none@x>")
        with self.captureOnCommitCallbacks(execute=True):
            inbound = store_message(self.mailbox, InboundRaw(uid="1", raw_bytes=raw))
        type(inbound).objects.filter(pk=inbound.pk).update(category="REPLY")
        self.mailbox.is_active = True
        self.mailbox.save()
        self.link = InboundLink.objects.get(inbound=inbound)

    def test_draft_and_send_endpoints(self):
        from unittest.mock import patch

        with patch("apps.ai_gateway.registry.get_llm_client", return_value=FakeLLMClient({"outreach.reply_draft": DRAFT, "outreach.claims_check": {"statements": []}})):
            response = self.client.post(f"{BASE}/inbound/{self.link.pk}/draft-reply/", {}, format="json", **self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data["data"]
        self.assertEqual((data["reply_body"], data["can_reply"], data["reply_sent"]), (DRAFT["body"], True, None))
        sent = self.client.post(f"{BASE}/inbound/{self.link.pk}/send-reply/", {"subject": "Re: hi", "body": "Hello Anna"},
                                format="json", **self.headers)
        self.assertEqual(sent.status_code, 200, sent.data)
        self.assertEqual(sent.data["data"]["reply_sent"]["status"], "QUEUED")
