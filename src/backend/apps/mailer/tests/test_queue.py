import smtplib
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from apps.mailer.models import Mailbox, OutboundMessage, OutboundStatus, SecurityMode, SendSettings, Suppression
from apps.mailer.queue import cancel_message, enqueue_message, process_next
from apps.mailer.send_window import next_window_start
from apps.mailer.transport.base import GuardedSender, OutboundEmail, SendResult, SmtpEndpoint
from apps.mailer.transport.fake import FakeMailSender
from apps.mailer.transport.smtp import SmtpMailSender, build_mime

BERLIN = ZoneInfo("Europe/Berlin")
# 2026-12-09 是周三，柏林上午 10 点（工作时间内）。
WORKDAY = datetime(2026, 12, 9, 10, 0, tzinfo=BERLIN)


class FailingSender:
    def __init__(self, temporary=True):
        self.calls = 0
        self.temporary = temporary

    def send(self, endpoint, message):
        self.calls += 1
        return SendResult(accepted=False, message_id="", error_code="SMTP_451", temporary=self.temporary, error_detail="try later")


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"],
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class SendQueueTests(TestCase):
    def setUp(self):
        self.mailbox = Mailbox.objects.create(
            email_address="anna@hitree.test", display_name="Anna Li", username="", smtp_host="mailpit",
            smtp_port=1025, smtp_security=SecurityMode.NONE, is_active=True, daily_limit=40,
        )
        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 0
        config.save()
        self.fake = FakeMailSender()
        self.sender = GuardedSender(self.fake)
        self.owner = uuid4()

    def queue(self, to="buyer@example.com", key=None, country="DE"):
        return enqueue_message(mailbox=self.mailbox, to_address=to, subject="Hello", text_body="Hi there",
                               html_body="<p>Hi there</p>", reply_to="anna.li@hitree.com",
                               recipient_country=country, idempotency_key=key or uuid4().hex)

    def run_queue(self, now=WORKDAY, sender=None, rounds=20):
        for _ in range(rounds):
            if not process_next(self.owner, sender=sender or self.sender, now=now):
                break

    def test_sends_once_with_headers_and_unsubscribe_link(self):
        message = self.queue()
        self.assertEqual(self.queue(key=message.idempotency_key).pk, message.pk)  # 同一幂等键不会排两封
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual(message.status, OutboundStatus.SENT)
        self.assertEqual(message.attempt_count, 1)
        self.assertEqual(len(self.fake.outbox), 1)
        _, email = self.fake.outbox[0]
        url = f"https://erp.example.com/api/v1/outreach/unsubscribe/{message.unsubscribe_token}/"
        self.assertEqual(email.headers["List-Unsubscribe"], f"<{url}>")
        self.assertEqual(email.headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        self.assertEqual(email.headers["Reply-To"], "anna.li@hitree.com")
        self.assertIn(url, email.text_body)
        self.assertIn(url, email.html_body)
        self.assertEqual(email.message_id, f"<{message.pk.hex}@hitree.test>")
        # 再跑一轮（相当于 worker 重启）不会重发
        self.run_queue()
        self.assertEqual(len(self.fake.outbox), 1)

    def test_suppressed_email_and_domain_are_blocked(self):
        Suppression.objects.create(email="no@example.com", reason="MANUAL")
        Suppression.objects.create(domain="blocked.com", reason="MANUAL")
        first, second, ok = self.queue("no@example.com"), self.queue("x@blocked.com"), self.queue("yes@example.com")
        self.run_queue()
        for message in (first, second):
            message.refresh_from_db()
            self.assertEqual((message.status, message.error_code), (OutboundStatus.BLOCKED, "SUPPRESSED"))
        ok.refresh_from_db()
        self.assertEqual(ok.status, OutboundStatus.SENT)
        self.assertEqual([email.to_address for _, email in self.fake.outbox], ["yes@example.com"])

    def test_inactive_mailbox_blocks(self):
        self.mailbox.is_active = False
        self.mailbox.save()
        message = self.queue()
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.error_code), (OutboundStatus.BLOCKED, "MAILBOX_INACTIVE"))

    def test_outside_recipient_hours_is_postponed(self):
        message = self.queue(country="US")  # 柏林 10 点 = 纽约凌晨 4 点
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual(message.status, OutboundStatus.QUEUED)
        self.assertEqual(message.error_code, "OUTSIDE_WINDOW")
        self.assertEqual(message.scheduled_at, datetime(2026, 12, 9, 9, 0, tzinfo=ZoneInfo("America/New_York")))
        self.assertEqual(self.fake.outbox, [])
        # 到了对方工作时间就发
        self.run_queue(now=message.scheduled_at)
        message.refresh_from_db()
        self.assertEqual(message.status, OutboundStatus.SENT)

    def test_window_skips_weekend(self):
        saturday = datetime(2026, 12, 12, 11, 0, tzinfo=BERLIN)
        self.assertEqual(next_window_start(saturday, BERLIN, 9, 17), datetime(2026, 12, 14, 9, 0, tzinfo=BERLIN))
        friday_evening = datetime(2026, 12, 11, 18, 0, tzinfo=BERLIN)
        self.assertEqual(next_window_start(friday_evening, BERLIN, 9, 17), datetime(2026, 12, 14, 9, 0, tzinfo=BERLIN))
        self.assertIsNone(next_window_start(WORKDAY, BERLIN, 9, 17))

    def test_window_skips_recipient_holidays(self):
        new_york = ZoneInfo("America/New_York")
        # 德国：圣诞新年假期（12/24–1/1）整段跳过，1/1 是周五，顺延到 1/4 周一
        self.assertEqual(next_window_start(datetime(2026, 12, 23, 18, 0, tzinfo=BERLIN), BERLIN, 9, 17, "DE"),
                         datetime(2027, 1, 4, 9, 0, tzinfo=BERLIN))
        # 德国复活节星期一（2027-03-29）不发，美国照常
        easter_monday = datetime(2027, 3, 29, 10, 0, tzinfo=BERLIN)
        self.assertEqual(next_window_start(easter_monday, BERLIN, 9, 17, "DE"), datetime(2027, 3, 30, 9, 0, tzinfo=BERLIN))
        self.assertIsNone(next_window_start(datetime(2027, 3, 29, 10, 0, tzinfo=new_york), new_york, 9, 17, "US"))
        # 美国感恩节和次日（2027-11-25/26）跳过
        self.assertEqual(next_window_start(datetime(2027, 11, 25, 10, 0, tzinfo=new_york), new_york, 9, 17, "US"),
                         datetime(2027, 11, 29, 9, 0, tzinfo=new_york))
        # 没收录的国家只看周末
        self.assertIsNone(next_window_start(datetime(2026, 12, 25, 10, 0, tzinfo=BERLIN), BERLIN, 9, 17, "KR"))

    def test_admin_cap_limits_each_mailbox(self):
        config = SendSettings.load()
        config.mailbox_daily_cap = 2
        config.save()
        messages = [self.queue(to=f"b{i}@example.com") for i in range(3)]
        self.run_queue()
        statuses = sorted(OutboundMessage.objects.get(pk=m.pk).status for m in messages)
        self.assertEqual(statuses, [OutboundStatus.QUEUED, OutboundStatus.SENT, OutboundStatus.SENT])
        self.assertEqual(OutboundMessage.objects.get(status=OutboundStatus.QUEUED).error_code, "MAILBOX_DAILY_LIMIT")

    def test_open_tracking_off_by_default_and_counts_when_on(self):
        from apps.mailer.queue import record_open

        plain = OutboundMessage.objects.create(mailbox=self.mailbox, idempotency_key="plain", from_address="anna@hitree.test",
                                               to_address="p@example.com", subject="Hi", text_body="Hello\n\nThanks")
        self.run_queue()
        self.assertNotIn("/o/", self.fake.outbox[-1][1].html_body)
        plain.refresh_from_db()
        self.assertFalse(plain.open_tracked)
        self.assertFalse(record_open(plain.unsubscribe_token))

        config = SendSettings.load()
        config.track_opens = True
        config.save()
        tracked = OutboundMessage.objects.create(mailbox=self.mailbox, idempotency_key="tracked", from_address="anna@hitree.test",
                                                 to_address="t@example.com", subject="Hi", text_body="Hello <you>\n\nThanks")
        self.run_queue()
        email = self.fake.outbox[-1][1]
        self.assertIn(f"/api/v1/outreach/o/{tracked.unsubscribe_token}.gif", email.html_body)
        self.assertIn("Hello &lt;you&gt;", email.html_body)  # 正文转 HTML 时转义
        self.assertIn("Hello <you>", email.text_body)  # 纯文本照旧
        response = self.client.get(f"/api/v1/outreach/o/{tracked.unsubscribe_token}.gif")
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "image/gif"))
        self.client.get(f"/api/v1/outreach/o/{tracked.unsubscribe_token}.gif")
        tracked.refresh_from_db()
        self.assertTrue(tracked.open_tracked)
        self.assertIsNotNone(tracked.opened_at)
        self.assertEqual(tracked.open_count, 2)
        # 无效令牌也返回小图，不暴露任何信息
        self.assertEqual(self.client.get(f"/api/v1/outreach/o/{uuid4()}.gif").status_code, 200)

    def test_holiday_postpones_with_reason(self):
        message = self.queue(country="DE")
        self.run_queue(now=datetime(2027, 5, 6, 10, 0, tzinfo=BERLIN))  # 耶稣升天节
        message.refresh_from_db()
        self.assertEqual((message.status, message.error_code), (OutboundStatus.QUEUED, "HOLIDAY"))
        self.assertIn("耶稣升天节", message.error_detail)
        self.assertEqual(message.scheduled_at, datetime(2027, 5, 7, 9, 0, tzinfo=BERLIN))

    def test_daily_limit_postpones_the_rest(self):
        config = SendSettings.load()
        config.daily_limit = 3
        config.save()
        messages = [self.queue() for _ in range(5)]
        self.run_queue()
        statuses = []
        for message in messages:
            message.refresh_from_db()
            statuses.append((message.status, message.error_code))
        self.assertEqual(statuses.count((OutboundStatus.SENT, "")), 3)
        self.assertEqual(statuses.count((OutboundStatus.QUEUED, "DAILY_LIMIT")), 2)
        self.assertEqual(len(self.fake.outbox), 3)

    def test_mailbox_limit_and_spacing(self):
        self.mailbox.daily_limit = 1
        self.mailbox.save()
        first, second = self.queue(), self.queue()
        self.run_queue()
        second.refresh_from_db()
        self.assertEqual(second.error_code, "MAILBOX_DAILY_LIMIT")

        self.mailbox.daily_limit = 40
        self.mailbox.save()
        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 120
        config.save()
        third = self.queue()
        later = WORKDAY + timedelta(hours=1)
        self.run_queue(now=later)
        third.refresh_from_db()
        self.assertEqual(third.status, OutboundStatus.SENT)
        fourth = self.queue()
        self.run_queue(now=later + timedelta(seconds=30))
        fourth.refresh_from_db()
        self.assertEqual((fourth.status, fourth.error_code), (OutboundStatus.QUEUED, "SPACING"))
        self.assertEqual(fourth.scheduled_at, later + timedelta(seconds=120))

    def test_temporary_failure_retries_three_times_then_fails(self):
        message = self.queue()
        sender = FailingSender(temporary=True)
        now = WORKDAY
        expected_delays = [timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2)]
        for delay in expected_delays:
            process_next(self.owner, sender=sender, now=now)
            message.refresh_from_db()
            self.assertEqual(message.status, OutboundStatus.QUEUED)
            self.assertEqual(message.scheduled_at, now + delay)
            now = message.scheduled_at
        process_next(self.owner, sender=sender, now=now)
        message.refresh_from_db()
        self.assertEqual((message.status, message.attempt_count, sender.calls), (OutboundStatus.FAILED, 4, 4))
        self.assertIn("共尝试 4 次", message.error_detail)

    def test_permanent_failure_fails_immediately(self):
        message = self.queue()
        process_next(self.owner, sender=FailingSender(temporary=False), now=WORKDAY)
        message.refresh_from_db()
        self.assertEqual((message.status, message.attempt_count), (OutboundStatus.FAILED, 1))

    def test_crash_while_sending_is_not_resent(self):
        message = self.queue()
        OutboundMessage.objects.filter(pk=message.pk).update(
            status=OutboundStatus.SENDING, lease_owner=uuid4(), lease_expires_at=WORKDAY - timedelta(minutes=1))
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.error_code), (OutboundStatus.FAILED, "RESULT_UNKNOWN"))
        self.assertEqual(self.fake.outbox, [])

    def test_safety_gate_blocks_real_hosts_in_development(self):
        self.mailbox.smtp_host = "smtp.gmail.com"
        self.mailbox.save()
        message = self.queue()
        self.run_queue()
        message.refresh_from_db()
        self.assertEqual((message.status, message.error_code), (OutboundStatus.BLOCKED, "DEV_SMTP_HOST_NOT_ALLOWED"))
        self.assertEqual(self.fake.outbox, [])

    def test_cancel_only_queued(self):
        message = self.queue()
        self.assertEqual(cancel_message(message.pk).status, OutboundStatus.CANCELLED)
        with self.assertRaises(ValueError):
            cancel_message(message.pk)
        self.run_queue()
        self.assertEqual(self.fake.outbox, [])


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"])
class UnsubscribeTests(TestCase):
    def setUp(self):
        mailbox = Mailbox.objects.create(email_address="anna@hitree.test", display_name="Anna", username="",
                                         smtp_host="mailpit", smtp_security=SecurityMode.NONE, is_active=True)
        self.message = enqueue_message(mailbox=mailbox, to_address="Buyer@Example.com", subject="Hello",
                                       text_body="Hi", idempotency_key="k1")
        self.url = f"/api/v1/outreach/unsubscribe/{self.message.unsubscribe_token}/"

    def test_get_only_shows_button_post_unsubscribes(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<form method=\"post\">")
        self.assertFalse(Suppression.objects.exists())
        # 一键退订：邮件客户端直接 POST，不带 CSRF
        client = self.client_class(enforce_csrf_checks=True)
        response = client.post(self.url, {"List-Unsubscribe": "One-Click"})
        self.assertEqual(response.status_code, 200)
        row = Suppression.objects.get()
        self.assertEqual((row.email, row.reason), ("buyer@example.com", "UNSUBSCRIBE"))
        # 重复点击不会重复加
        self.assertEqual(client.post(self.url).status_code, 200)
        self.assertEqual(Suppression.objects.count(), 1)

    def test_invalid_token(self):
        self.assertEqual(self.client.post(f"/api/v1/outreach/unsubscribe/{uuid4()}/").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/outreach/unsubscribe/not-a-token/").status_code, 404)

    def test_unsubscribed_address_is_blocked_afterwards(self):
        self.client.post(self.url)
        process_next(uuid4(), sender=GuardedSender(FakeMailSender()), now=WORKDAY)
        self.message.refresh_from_db()
        self.assertEqual((self.message.status, self.message.error_code), (OutboundStatus.BLOCKED, "SUPPRESSED"))


class SmtpSenderTests(TestCase):
    endpoint = SmtpEndpoint(host="mailpit", port=1025, username="", password="", security="NONE")
    email = OutboundEmail(from_address="anna@hitree.test", from_name="Anna Li", to_address="b@example.com",
                          subject="Hi", text_body="Hello", html_body="<p>Hello</p>", message_id="<m1@hitree.test>",
                          headers={"Reply-To": "anna@hitree.com"})

    def test_mime_has_both_versions_and_headers(self):
        mime = build_mime(self.email)
        self.assertEqual(mime["From"], "Anna Li <anna@hitree.test>")
        self.assertEqual(mime["Message-ID"], "<m1@hitree.test>")
        self.assertEqual(mime["Reply-To"], "anna@hitree.com")
        self.assertEqual([part.get_content_type() for part in mime.iter_parts()], ["text/plain", "text/html"])

    def test_long_unsubscribe_header_stays_plain(self):
        url = "http://outreach.localhost:8090/api/v1/outreach/unsubscribe/d93dbe7a-1d59-4789-9df1-5ad1761f32f7/"
        email = OutboundEmail(from_address="a@hitree.test", from_name="", to_address="b@example.com", subject="Hi",
                              text_body="x", headers={"List-Unsubscribe": f"<{url}>"})
        raw = build_mime(email).as_bytes().decode()
        self.assertIn(f"List-Unsubscribe: <{url}>", raw)
        self.assertNotIn("=?utf-8?", raw)

    @patch("apps.mailer.transport.smtp.smtplib.SMTP")
    def test_success_and_no_login_without_password(self, smtp):
        client = smtp.return_value
        result = SmtpMailSender().send(self.endpoint, self.email)
        self.assertTrue(result.accepted)
        client.login.assert_not_called()
        client.send_message.assert_called_once()

    @patch("apps.mailer.transport.smtp.smtplib.SMTP")
    def test_error_classification(self, smtp):
        client = smtp.return_value
        cases = [
            (smtplib.SMTPResponseException(451, b"busy"), "SMTP_451", True),
            (smtplib.SMTPRecipientsRefused({"b@example.com": (550, b"no such user")}), "RECIPIENT_REJECTED", False),
            (smtplib.SMTPServerDisconnected("gone"), "CONNECTION_FAILED", True),
        ]
        for exc, code, temporary in cases:
            client.send_message.side_effect = exc
            result = SmtpMailSender().send(self.endpoint, self.email)
            self.assertEqual((result.accepted, result.error_code, result.temporary), (False, code, temporary))
        smtp.side_effect = ConnectionRefusedError("refused")
        self.assertEqual(SmtpMailSender().send(self.endpoint, self.email).error_code, "CONNECTION_FAILED")

    @patch("apps.mailer.transport.smtp.smtplib.SMTP")
    def test_auth_failure_is_permanent(self, smtp):
        client = smtp.return_value
        client.login.side_effect = smtplib.SMTPAuthenticationError(535, b"bad")
        endpoint = SmtpEndpoint(host="mailpit", port=587, username="u", password="p", security="STARTTLS")
        result = SmtpMailSender().send(endpoint, self.email)
        self.assertEqual((result.error_code, result.temporary), ("AUTH_FAILED", False))
        client.starttls.assert_called_once()


@override_settings(OUTREACH_ENVIRONMENT="production", OUTREACH_SEND_ENABLED=True)
class ProductionGateTests(TestCase):
    def test_production_rejects_unencrypted_smtp(self):
        inner = MagicMock()
        endpoint = SmtpEndpoint(host="smtp.example.com", port=25, username="", password="", security="NONE")
        from apps.mailer.safety import OutboundBlocked
        with self.assertRaises(OutboundBlocked) as ctx:
            GuardedSender(inner).send(endpoint, SmtpSenderTests.email)
        self.assertEqual(ctx.exception.code, "INSECURE_SMTP")
        inner.send.assert_not_called()
