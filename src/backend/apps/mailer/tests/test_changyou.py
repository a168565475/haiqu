import json
import urllib.error
from datetime import datetime
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from django.test import TestCase, override_settings

from apps.mailer import changyou
from apps.mailer.credentials import decrypt_password
from apps.mailer.models import (ChangyouEvent, ChangyouSettings, InboundCategory, InboundMessage, Mailbox,
                                OutboundMessage, OutboundStatus, SecurityMode, SendChannel, SendSettings, Suppression,
                                SuppressionReason)
from apps.mailer.queue import TEST_SUBJECT, enqueue_message, process_next, send_test
from apps.mailer.transport.base import GuardedSender
from apps.mailer.transport.fake import FakeMailSender

BERLIN = ZoneInfo("Europe/Berlin")
WORKDAY = datetime(2026, 12, 9, 10, 0, tzinfo=BERLIN)  # 周三，柏林上午 10 点
FERNET = [Fernet.generate_key().decode()]


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"],
                   OUTREACH_TEST_RECIPIENTS=["buyer@example.com"], OUTREACH_MAILBOX_FERNET_KEYS=FERNET,
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class ChangyouSendTests(TestCase):
    def setUp(self):
        self.mailbox = Mailbox.objects.create(
            email_address="anna@hitree.test", display_name="Anna Li", username="", smtp_host="mailpit",
            smtp_port=1025, smtp_security=SecurityMode.NONE, is_active=True, daily_limit=40,
            send_channel=SendChannel.CHANGYOU,
        )
        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 0
        config.track_opens = True
        config.save()
        changyou.update_settings(user_id="ec_test", key="secret-key-1234")
        self.api = changyou.FakeChangyouApi()
        self.smtp = FakeMailSender()
        self.owner = uuid4()

    def queue(self, to="buyer@example.com", **extra):
        return enqueue_message(mailbox=self.mailbox, to_address=to, subject="Hello", text_body="Hi there\n\nAnna",
                               reply_to="anna.li@hitree.com", recipient_country="DE", idempotency_key=uuid4().hex,
                               language_code="en", **extra)

    def run_queue(self):
        for _ in range(10):
            if not process_next(self.owner, sender=GuardedSender(self.smtp), now=WORKDAY, changyou_api=self.api):
                break

    def test_test_send_follows_the_mailbox_channel(self):
        ok, message = send_test(self.mailbox, "Buyer@Example.com", now=WORKDAY, sender=GuardedSender(self.smtp),
                                changyou_api=self.api)
        self.assertTrue(ok, message)
        self.assertIn("畅邮已接收", message)
        path, fields = self.api.calls[-1]
        self.assertEqual((path, fields["to"], fields["subject"], fields["is_track"]),
                         ("api/waibu/mail/send", "buyer@example.com", TEST_SUBJECT, "0"))
        self.assertIn("发信方式：畅邮云投", fields["text"])
        self.assertEqual(self.smtp.outbox, [])

        self.mailbox.send_channel = SendChannel.SMTP
        self.mailbox.save(update_fields=["send_channel"])
        ok, message = send_test(self.mailbox, "buyer@example.com", now=WORKDAY, sender=GuardedSender(self.smtp),
                                changyou_api=self.api)
        self.assertTrue(ok, message)
        self.assertIn("邮箱直发", message)
        self.assertEqual(len(self.api.calls), 1)
        email = self.smtp.outbox[0][1]
        self.assertEqual((email.to_address, email.from_address, email.subject), ("buyer@example.com", "anna@hitree.test", TEST_SUBJECT))
        self.assertIn("发信方式：邮箱直发", email.text_body)
        # 不进发送记录，不占每天上限
        self.assertFalse(OutboundMessage.objects.exists())

    def test_test_send_keeps_the_safety_checks(self):
        ok, message = send_test(self.mailbox, "stranger@example.com", now=WORKDAY, changyou_api=self.api)
        self.assertFalse(ok)
        self.assertIn("测试收件白名单", message)
        Suppression.objects.create(email="buyer@example.com", reason=SuppressionReason.UNSUBSCRIBE)
        ok, message = send_test(self.mailbox, "buyer@example.com", now=WORKDAY, changyou_api=self.api)
        self.assertFalse(ok)
        self.assertIn("禁止发送名单", message)
        self.assertEqual(self.api.calls, [])

    def test_key_is_encrypted_and_letter_goes_to_changyou(self):
        config = ChangyouSettings.load()
        self.assertNotIn("secret", config.key_ciphertext)
        self.assertEqual((config.key_hint, decrypt_password(config.key_ciphertext)), ("1234", "secret-key-1234"))
        message = self.queue()
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.channel), (OutboundStatus.SENT, SendChannel.CHANGYOU))
        self.assertTrue(message.provider_id.startswith("FAKE"))
        self.assertEqual(self.smtp.outbox, [])
        path, fields = self.api.calls[0]
        self.assertEqual(path, "api/waibu/mail/send")
        self.assertEqual((fields["fromName"], fields["replyTo"], fields["to"], fields["subject"], fields["is_track"]),
                         ("Anna Li", "anna.li@hitree.com", "buyer@example.com", "Hello", "1"))
        self.assertEqual(json.loads(fields["options"]), {"reply_address": 1, "sender": 0, "link_track": 0})
        url = f"https://erp.example.com/api/v1/outreach/unsubscribe/{message.unsubscribe_token}/"
        self.assertIn(url, fields["html"])
        self.assertIn(url, fields["text"])
        self.assertNotIn("/o/", fields["html"])  # 追踪用畅邮的，不加我们的小图
        self.assertEqual(fields["date"], "2026-12-09 17:00:00")  # 北京时间
        self.assertNotIn("user_key", fields)  # 密钥不在业务字段里（只在请求体里）

    def test_reply_to_customer_still_uses_smtp(self):
        message = self.queue(is_reply=True, in_reply_to="<abc@buyer.com>")
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.channel), (OutboundStatus.SENT, SendChannel.SMTP))
        self.assertEqual(len(self.smtp.outbox), 1)
        self.assertEqual(self.api.calls, [])

    def test_non_test_recipient_is_blocked_outside_production(self):
        message = self.queue(to="real@customer.com")
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.error_code), (OutboundStatus.BLOCKED, "TEST_RECIPIENT_NOT_ALLOWED"))
        self.assertEqual(self.api.calls, [])

    def test_not_configured_fails_without_retry(self):
        ChangyouSettings.objects.update(user_id="", key_ciphertext="")
        message = self.queue()
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.error_code), (OutboundStatus.FAILED, "CHANGYOU_NOT_CONFIGURED"))

    def test_api_error_is_retried_later(self):
        class Down:
            def call(self, *args):
                raise changyou.ChangyouError("连不上畅邮接口：timeout", code="CHANGYOU_NETWORK")

        self.api = Down()
        message = self.queue()
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.error_code), (OutboundStatus.QUEUED, "CHANGYOU_NETWORK"))

    def test_from_mailbox_option(self):
        changyou.update_settings(from_mailbox=True)
        self.queue()
        self.run_queue()
        self.assertEqual(json.loads(self.api.calls[0][1]["options"])["sender"], 1)


class FakeResponse(BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=FERNET)
class ChangyouApiTests(TestCase):
    credentials = changyou.Credentials("ec_test", "secret")

    def test_posts_multipart_and_reads_data(self):
        with patch("apps.mailer.changyou._urlopen", return_value=FakeResponse(b'{"errorCode":0,"errorMsg":"success","data":{"sender_id":"S1"}}')) as urlopen:
            data = changyou.ChangyouApi().call("api/waibu/mail/send", self.credentials, {"to": "a@b.com"})
        self.assertEqual(data, {"sender_id": "S1"})
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "https://api.cy-email.com/api/waibu/mail/send")
        self.assertTrue(request.headers["Content-type"].startswith("multipart/form-data; boundary="))
        self.assertIn(b'name="user_id"\r\n\r\nec_test', request.data)
        self.assertIn(b'name="to"\r\n\r\na@b.com', request.data)

    def test_account_not_found_is_permanent(self):
        error = urllib.error.HTTPError("https://api.cy-email.com/", 404, "Not Found", {}, BytesIO(b'{"errorCode":98,"errorMsg":"Account not found"}'))
        with patch("apps.mailer.changyou._urlopen", side_effect=error):
            with self.assertRaises(changyou.ChangyouError) as caught:
                changyou.ChangyouApi().call("api/waibu/account/summary", self.credentials, {})
        self.assertEqual((caught.exception.code, caught.exception.temporary), ("CHANGYOU_98", False))
        self.assertIn("Account not found", str(caught.exception))

    def test_network_error_is_temporary(self):
        with patch("apps.mailer.changyou._urlopen", side_effect=urllib.error.URLError("timed out")):
            with self.assertRaises(changyou.ChangyouError) as caught:
                changyou.ChangyouApi().call("api/waibu/account/summary", self.credentials, {})
        self.assertEqual((caught.exception.code, caught.exception.temporary), ("CHANGYOU_NETWORK", True))

    def test_check_account_saves_summary_or_error(self):
        changyou.update_settings(user_id="ec_test", key="secret")
        config = changyou.check_account(api=changyou.FakeChangyouApi())
        self.assertEqual((config.summary["balance_count"], config.check_error), (1000, ""))

        class Refused:
            def call(self, *args):
                raise changyou.ChangyouError("畅邮返回错误 97：IP not allowed", code="CHANGYOU_97")

        config = changyou.check_account(api=Refused())
        self.assertIn("IP not allowed", config.check_error)


@override_settings(OUTREACH_PUBLIC_BASE_URL="https://erp.example.com", OUTREACH_MAILBOX_FERNET_KEYS=FERNET)
class ChangyouCallbackTests(TestCase):
    def setUp(self):
        self.config = ChangyouSettings.load()
        self.mailbox = Mailbox.objects.create(
            email_address="anna@hitree.test", display_name="Anna Li", smtp_host="mailpit", username="",
            is_active=True, send_channel=SendChannel.CHANGYOU,
        )
        self.message = OutboundMessage.objects.create(
            mailbox=self.mailbox, idempotency_key="k1", from_address="anna@hitree.test", to_address="buyer@example.com",
            subject="Hello", status=OutboundStatus.SENT, sent_at=WORKDAY, channel=SendChannel.CHANGYOU,
            provider_id="SID1", message_id="<m1@hitree.test>", open_tracked=True,
        )

    def url(self, kind, token=None):
        return f"/api/v1/outreach/changyou/{token or self.config.callback_token}/{kind}/"

    def post(self, kind, items):
        response = self.client.post(self.url(kind), data=json.dumps(items), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        changyou.process_events()

    def status(self, event, substat, updated_at="2026-12-09 17:05:00"):
        return {"callback_type": 1, "sender_id": "SID1", "email": "buyer@example.com", "status": 2, "error_msg": "ok",
                "event": event, "substat": substat, "created_at": "2026-12-09 17:00:00", "updated_at": updated_at}

    def test_urls_and_get_check(self):
        urls = changyou.callback_urls()
        self.assertEqual(urls["status"], f"https://erp.example.com{self.url('status')}")
        self.assertEqual(set(urls), {"track", "status", "task", "forward", "verify"})
        self.assertEqual(self.client.get(self.url("status")).status_code, 200)
        self.assertEqual(self.client.get(self.url("status", token="wrong")).status_code, 404)
        self.assertEqual(self.client.get(self.url("nope")).status_code, 404)
        self.assertEqual(self.client.post(self.url("status", token="wrong"), data="[]", content_type="application/json").status_code, 404)

    def test_delivered(self):
        self.post("status", [self.status("deliver", "0")])
        self.message.refresh_from_db()
        self.assertEqual((self.message.status, self.message.provider_event), (OutboundStatus.SENT, "deliver"))
        self.assertIsNotNone(self.message.delivered_at)
        self.assertEqual(changyou.provider_text(self.message), "已送达")

    def test_address_not_found_fails_and_suppresses_once(self):
        item = self.status("invalid", "406")
        self.post("status", [item, item])  # 重复推送只算一次
        self.assertEqual(ChangyouEvent.objects.count(), 1)
        self.message.refresh_from_db()
        self.assertEqual((self.message.status, self.message.error_code), (OutboundStatus.FAILED, "CHANGYOU_406"))
        self.assertIn("邮箱地址不存在", self.message.error_detail)
        suppression = Suppression.objects.get(email="buyer@example.com")
        self.assertEqual((suppression.reason, suppression.source_system), (SuppressionReason.HARD_BOUNCE, "changyou"))

    def test_unsubscribe_and_complaint_keep_sent(self):
        self.post("status", [self.status("unsubscribe", "411")])
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, OutboundStatus.SENT)
        self.assertEqual(Suppression.objects.get(email="buyer@example.com").reason, SuppressionReason.UNSUBSCRIBE)

    def test_complaint_without_substat_still_suppresses(self):
        self.post("status", [self.status("report_spam", "")])
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, OutboundStatus.SENT)
        self.assertEqual(Suppression.objects.get(email="buyer@example.com").reason, SuppressionReason.COMPLAINT)

    def test_older_event_does_not_overwrite(self):
        self.post("status", [self.status("deliver", "0", "2026-12-09 17:10:00"), self.status("sending", "0", "2026-12-09 17:01:00")])
        self.message.refresh_from_db()
        self.assertEqual(self.message.provider_event, "deliver")

    def test_task_rejected(self):
        self.post("task", [{"callback_type": 3, "sender_id": "SID1", "status": 2, "created_at": "2026-12-09 17:00:00",
                            "updated_at": "2026-12-09 17:30:00"}])
        self.message.refresh_from_db()
        self.assertEqual((self.message.status, self.message.error_code), (OutboundStatus.FAILED, "CHANGYOU_REJECTED"))

    def test_open_counts_only_people(self):
        base = {"callback_type": 2, "sender_id": "SID1", "email": "buyer@example.com", "user_agent": "Chrome", "os": "Mac",
                "ip": "1.2.3.4", "track_time": "2026-12-09 18:00:00", "track_url": ""}
        self.post("track", [{**base, "id": 1, "is_robot": 1}, {**base, "id": 2, "is_robot": 2},
                            {**base, "id": 3, "is_robot": 1, "track_url": "https://hitree.com"}])
        self.message.refresh_from_db()
        self.assertEqual(self.message.open_count, 1)
        self.assertIsNotNone(self.message.opened_at)

    def test_forwarded_reply_becomes_inbound_reply(self):
        self.post("forward", [{"callback_type": 4, "sender_id": "SID1", "from": "Bob Buyer <buyer@example.com>",
                               "from_name": "Bob Buyer", "from_email": "buyer@example.com", "subject": "Re: Hello",
                               "cc": "", "to": "x123@user.cy-email.com", "recipient": "x123@user.cy-email.com",
                               "html": "<p>Yes, please send the catalogue.</p>", "text": "Yes, please send the catalogue.",
                               "ip": "", "forwarded_at": "2026-12-09 19:00:00"}])
        inbound = InboundMessage.objects.get()
        self.assertEqual((inbound.category, inbound.mailbox_id, inbound.outbound_message_id, inbound.counterpart_email),
                         (InboundCategory.REPLY, self.mailbox.pk, self.message.pk, "buyer@example.com"))
        self.assertIn("catalogue", inbound.text_body)

    def test_bad_event_is_recorded_not_stuck(self):
        ChangyouEvent.objects.create(kind="forward", dedupe_key="bad", payload={"sender_id": "SID1", "forwarded_at": "x", "from": None})
        with patch("apps.mailer.changyou._handle_forward", side_effect=ValueError("boom")):
            changyou.process_events()
        event = ChangyouEvent.objects.get(dedupe_key="bad")
        self.assertIsNotNone(event.processed_at)
        self.assertIn("boom", event.error)
