"""每周简报。"""
from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.mailer.devtools import samples
from apps.mailer.inbound.service import store_message
from apps.mailer.models import InboundCategory, InboundMessage, OutboundMessage, SendSettings
from apps.mailer.queue import process_next
from apps.mailer.transport.base import GuardedSender, InboundRaw
from apps.mailer.transport.fake import FakeMailSender
from apps.outreach import sequences, weekly
from apps.outreach.models import InboundLink, WeeklyReport

from .test_api import grant
from .test_sequences import BASE, WORKDAY, Fixture, fake_llm

WEEK = date(2026, 12, 7)
AI = {"summary_zh": "上周发了 1 封，瑞典有 1 家有兴趣。", "findings": ["瑞典 1 封 1 回，样本太小。"],
      "next_searches": [{"market": "se", "product": "aluminium bistro sets", "buyer_type": "garden furniture importer",
                         "reason_zh": "瑞典有人感兴趣"}, {"market": "DE", "product": "", "buyer_type": "", "reason_zh": "没品类"}]}


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"], OUTREACH_KB_PROVIDER="fake",
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com", OUTREACH_TEST_RECIPIENTS=["anna@nordicpatio.example"])
class WeeklyTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        self.company.product_categories = ["Garden furniture"]
        self.company.save()
        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 0
        config.save()
        sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=fake_llm())
        sequences.approve(sequence=sequence, actor_employee=self.employee)
        with self.captureOnCommitCallbacks(execute=True):
            process_next(uuid4(), sender=GuardedSender(FakeMailSender()), now=WORKDAY)
        first = OutboundMessage.objects.get(pk=sequence.drafts.get(step_number=1).outbound_message_id)
        OutboundMessage.objects.filter(pk=first.pk).update(sent_at=WORKDAY)
        raw = samples.reply(sender="Anna <anna@nordicpatio.example>", to=self.mailbox.email_address,
                            original_id=first.message_id, text="Interested, send catalogue.")
        with self.captureOnCommitCallbacks(execute=True):
            inbound = store_message(self.mailbox, InboundRaw(uid="1", raw_bytes=raw))
        InboundMessage.objects.filter(pk=inbound.pk).update(received_at=WORKDAY + timedelta(hours=2), category=InboundCategory.REPLY)
        InboundLink.objects.filter(inbound=inbound).update(ai_label="INTERESTED", ai_summary_zh="要目录")

    def test_compute_and_generate(self):
        stats = weekly.compute(WEEK)
        totals = stats["totals"]
        self.assertEqual((totals["sent"], totals["first"], totals["replies"], totals["interested"], totals["hot"]), (1, 1, 1, 1, 1))
        self.assertEqual(stats["breakdown"]["country"][0], {"key": "SE", "contacted": 1, "replies": 1, "hot": 1,
                                                             "contacted_4w": 1, "replies_4w": 1})
        self.assertEqual(stats["breakdown"]["product"][0]["key"], "garden furniture")
        self.assertEqual(stats["breakdown"]["source"][0]["key"], "手动添加")
        self.assertEqual(stats["hot_replies"][0]["summary_zh"], "要目录")
        self.assertEqual(weekly.compute(WEEK - timedelta(days=7))["totals"]["sent"], 0)

        llm = FakeLLMClient({"outreach.weekly_report": AI})
        report = weekly.generate(WEEK, llm=llm)
        self.assertIn("SE: 1 / 1 / 1 / 1 / 1", llm.calls[0].user)
        self.assertEqual(report.next_searches, [{"market": "SE", "product": "aluminium bistro sets",
                                                 "buyer_type": "garden furniture importer", "reason_zh": "瑞典有人感兴趣"}])
        failed = weekly.generate(WEEK, llm=FakeLLMClient())  # AI 不行：数字照样有，记下原因
        self.assertTrue(failed.stats and failed.error)

    def test_auto_once_on_monday_morning(self):
        llm = FakeLLMClient({"outreach.weekly_report": AI})
        monday = WORKDAY + timedelta(days=5)  # 12-14 周一
        self.assertFalse(weekly.process_next(None, now=monday - timedelta(hours=10), llm=llm))
        self.assertFalse(weekly.process_next(None, now=monday + timedelta(days=1), llm=llm))
        self.assertTrue(weekly.process_next(None, now=monday, llm=llm))
        self.assertFalse(weekly.process_next(None, now=monday, llm=llm))
        self.assertEqual(WeeklyReport.objects.get().week_start, WEEK)

    @patch("apps.outreach.weekly.get_llm_client")
    def test_api(self, get_llm):
        get_llm.return_value = FakeLLMClient({"outreach.weekly_report": AI})
        grant(self.user, "outreach.view_leadcompany")
        client = APIClient()
        client.force_login(self.user)
        self.assertEqual(client.get(f"{BASE}/weekly-reports/").status_code, 403)  # 简报只给管理员
        self.assertEqual(client.post(f"{BASE}/weekly-reports/generate/", {"week": "2026-12-07"}, format="json").status_code, 403)
        grant(self.user, "outreach.review_all_sequences")
        client.force_login(self.user)
        data = client.get(f"{BASE}/weekly-reports/").data["data"]
        self.assertEqual((data["report"], data["can_generate"]), (None, True))
        self.assertEqual(client.post(f"{BASE}/weekly-reports/generate/", {"week": "2026-12-08"}, format="json").status_code, 400)
        response = client.post(f"{BASE}/weekly-reports/generate/", {"week": "2026-12-07"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        data = client.get(f"{BASE}/weekly-reports/", {"week": "2026-12-07"}).data["data"]
        self.assertEqual((data["report"]["stats"]["totals"]["sent"], data["weeks"]), (1, ["2026-12-07"]))
