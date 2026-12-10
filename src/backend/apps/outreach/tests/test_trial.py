"""M6 试运行：发件地址自动暂停、恢复、按天统计。"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from django.test import TestCase, override_settings

from apps.mailer import services as mailer_services
from apps.mailer.devtools import samples
from apps.mailer.health import pause_reason
from apps.mailer.inbound.service import store_message
from apps.mailer.models import OutboundMessage, OutboundStatus
from apps.mailer.queue import process_next
from apps.mailer.transport.base import GuardedSender, InboundRaw
from apps.mailer.transport.fake import FakeMailSender
from apps.outreach import send_stats, sequences
from apps.outreach.models import InboundLink

from .test_sequences import WORKDAY, Fixture, fake_llm


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"],
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class TrialRunTests(Fixture, TestCase):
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

    def receive(self, raw, uid="1"):
        with self.captureOnCommitCallbacks(execute=True):
            return store_message(self.mailbox, InboundRaw(uid=uid, raw_bytes=raw))

    def test_rules(self):
        with override_settings(OUTREACH_PAUSE_MIN_SENT=20, OUTREACH_PAUSE_BOUNCE_RATE=0.05):
            self.assertEqual(pause_reason({"sent": 19, "bounced": 5, "complaints": 0}), "")  # 发得太少不判断
            self.assertEqual(pause_reason({"sent": 40, "bounced": 2, "complaints": 0}), "")  # 正好 5% 不停
            self.assertIn("硬退信率 8%", pause_reason({"sent": 40, "bounced": 3, "complaints": 0}))
            self.assertIn("投诉", pause_reason({"sent": 1, "bounced": 0, "complaints": 1}))

    @override_settings(OUTREACH_PAUSE_MIN_SENT=1)
    # 退信率只看最近 24 小时：把「现在」固定在发信后一小时，测试不随真实日期过期
    @mock.patch("django.utils.timezone.now", return_value=WORKDAY + timedelta(hours=1))
    def test_bounce_pauses_mailbox_and_queue_waits_until_resumed(self, _now):
        self.receive(samples.dsn_bounce(mailbox=self.mailbox.email_address, failed="anna@nordicpatio.example",
                                        original_id=self.first.message_id))
        self.mailbox.refresh_from_db()
        self.assertIsNotNone(self.mailbox.paused_at)
        self.assertIn("硬退信率", self.mailbox.pause_reason)
        # 这组信因为退信已停；另放一封排队的信，确认暂停时只顺延、不拦截
        queued = OutboundMessage.objects.create(
            idempotency_key="trial-1", mailbox=self.mailbox, from_address=self.mailbox.email_address,
            to_address="someone@else.example", subject="Hi", text_body="Hello", status=OutboundStatus.QUEUED)
        process_next(uuid4(), sender=GuardedSender(FakeMailSender()), now=WORKDAY + timedelta(minutes=5))
        queued.refresh_from_db()
        self.assertEqual((queued.status, queued.error_code), ("QUEUED", "MAILBOX_PAUSED"))
        mailer_services.update_mailbox(mailbox=self.mailbox, data={"resume": True})
        self.mailbox.refresh_from_db()
        self.assertEqual((self.mailbox.paused_at, self.mailbox.pause_reason), (None, ""))

    def test_complaint_pauses_even_with_few_sends(self):
        self.receive(samples.complaint(mailbox=self.mailbox.email_address, complainer="anna@nordicpatio.example",
                                       original_id=self.first.message_id))
        self.mailbox.refresh_from_db()
        self.assertIn("投诉", self.mailbox.pause_reason)

    def test_daily_stats(self):
        self.receive(samples.reply(sender="Anna <anna@nordicpatio.example>", to=self.mailbox.email_address,
                                   original_id=self.first.message_id), uid="2")
        InboundLink.objects.update(ai_label="INTERESTED")
        rows = send_stats.daily_stats(days=400)  # 发信在测试固定日期，回信在今天：按各自发生的那天计
        self.assertEqual({row["mailbox_id"] for row in rows}, {str(self.mailbox.pk)})
        totals = {key: sum(row[key] for row in rows) for key in send_stats.FIELDS}
        self.assertEqual((totals["sent"], totals["replied"], totals["interested"], totals["bounced"]), (1, 1, 1, 0))


class RejectingSender:
    def send(self, endpoint, message):
        from apps.mailer.transport.base import SendResult
        return SendResult(accepted=False, message_id="", error_code="RECIPIENT_REJECTED", temporary=False,
                          error_detail="550 User not found")


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"],
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class SmtpRejectTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        from apps.mailer.models import SendSettings

        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 0
        config.save()
        self.sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=fake_llm())
        sequences.approve(sequence=self.sequence, actor_employee=self.employee)

    @override_settings(OUTREACH_PAUSE_MIN_SENT=1)
    def test_rejected_recipient_is_suppressed_counted_and_stops_sequence(self):
        from apps.mailer.models import Suppression

        with self.captureOnCommitCallbacks(execute=True):
            process_next(uuid4(), sender=GuardedSender(RejectingSender()), now=WORKDAY)
        suppression = Suppression.objects.get(email="anna@nordicpatio.example")
        self.assertEqual((suppression.reason, suppression.source_system), ("HARD_BOUNCE", "smtp_reject"))
        self.sequence.refresh_from_db()
        self.assertEqual(self.sequence.status, "STOPPED")
        self.mailbox.refresh_from_db()
        self.assertIn("硬退信率 100%（1 / 1）", self.mailbox.pause_reason)
        rows = send_stats.daily_stats(days=400)
        self.assertEqual((sum(r["sent"] for r in rows), sum(r["bounced"] for r in rows)), (0, 1))
        self.assertEqual(rows[0]["bounce_rate"], 1.0)
