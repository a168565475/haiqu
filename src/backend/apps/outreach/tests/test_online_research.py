from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.organizations.models import Employee
from apps.outreach import generation_queue, online_research
from apps.outreach.generation import evidence as evidence_mod
from apps.outreach.generation.checks import REVIEW_EVIDENCE, check_fill
from apps.outreach.models import (Evidence, EvidenceSource, GenerateStep, LeadCompany, LeadContact, LetterStage, SearchChannel,
                                  VerifyStatus)
from apps.outreach.selectors import with_letter_stage

from .test_generation import fill

REVIEWS = "https://www.bergfreunde.de/uquip-trinity-campingstuhl-bewertung/"
LINKEDIN = "https://de.linkedin.com/company/skanfriends-gmbh"
FOUND = {
    "findings": [
        {"topic": "REVIEWS", "fact": "Several one-star reviews report that the Trinity stool's seat fabric tore near the seams. "
                                     "([bergfreunde.de](https://www.bergfreunde.de/x?utm_source=openai))",
         "fact_zh": "多条一星差评说 Trinity 凳子座面布在接缝处撕裂。", "product": "Trinity", "source_url": REVIEWS + "?utm_source=openai"},
        {"topic": "LINKEDIN", "fact": "Skanfriends lists 11-50 employees on LinkedIn.", "fact_zh": "领英显示 11-50 人。",
         "product": "", "source_url": LINKEDIN},
        {"topic": "AMAZON", "fact": "Made-up Amazon listing.", "fact_zh": "编的", "product": "X",
         "source_url": "https://www.amazon.de/never-opened"},
    ],
    "amazon_store_url": "", "company_linkedin_url": LINKEDIN, "notes_zh": "",
}


class OnlineResearchTests(TestCase):
    """网上背调：只留这次真的打开过的网页上的发现，存成「网上背调」证据，30 天内不重复搜。"""

    def setUp(self):
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        self.company = LeadCompany.objects.create(name="Uquip", website_url="https://www.uquip.de", country_code="DE")
        self.fake = FakeLLMClient({online_research.TASK: FOUND})
        self.fake.search_sources = [REVIEWS, LINKEDIN]

    def test_keeps_only_findings_from_pages_it_opened_and_stores_them(self):
        Evidence.objects.create(company=self.company, source_type=EvidenceSource.ONLINE, excerpt="old", retrieved_at=timezone.now())
        findings = online_research.ensure(self.company, llm=self.fake)
        self.assertEqual([f.topic for f in findings], ["REVIEWS", "LINKEDIN"])  # 没打开过的亚马逊页面不要
        self.assertEqual(findings[0].fact, "Several one-star reviews report that the Trinity stool's seat fabric tore near the seams.")
        self.assertEqual(findings[0].source_url, REVIEWS)
        rows = list(Evidence.objects.filter(company=self.company, source_type=EvidenceSource.ONLINE).order_by("excerpt"))
        self.assertEqual(len(rows), 2)  # 旧的背调换掉
        self.assertTrue(rows[0].excerpt.startswith(REVIEW_EVIDENCE))
        self.assertIn("(product: Trinity)", rows[0].excerpt)
        self.company.refresh_from_db()
        self.assertIsNotNone(self.company.online_research_at)
        self.assertEqual(self.company.social_links["linkedin"]["url"], "https://www.linkedin.com/company/skanfriends-gmbh")
        self.assertEqual(self.fake.search_options[0].country, "DE")

        self.assertIsNone(online_research.ensure(self.company, llm=self.fake))  # 30 天内不再搜
        self.assertEqual(len(self.fake.calls), 1)
        later = timezone.now() + timedelta(days=31)
        self.assertTrue(online_research.should_run(self.company, later))

    def test_nothing_when_channel_cannot_be_used_or_search_fails(self):
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=False)
        self.assertFalse(online_research.should_run(self.company))
        self.assertIsNone(online_research.ensure(self.company, llm=self.fake))
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        failing = FakeLLMClient()  # 没预设：抛 LLMError
        with self.assertLogs("apps.outreach.online_research", level="WARNING"):
            self.assertIsNone(online_research.ensure(self.company, llm=failing))
        self.company.refresh_from_db()
        self.assertIsNone(self.company.online_research_at)  # 失败不算背调过，下次再试

    def test_review_paragraph_must_cite_review_evidence(self):
        online_research.ensure(self.company, llm=self.fake)
        items = evidence_mod.collect(self.company)
        review_ref = next(i.ref for i in items if i.text.startswith(REVIEW_EVIDENCE))
        other_ref = next(i.ref for i in items if i.source == "网上背调" and not i.text.startswith(REVIEW_EVIDENCE))
        text = "I noticed a few reviews of your Trinity stool mention the seat fabric tearing near the seams."
        ok = check_fill(fill(review=text, review_refs=(review_ref,)), items, company_name="Uquip")
        self.assertEqual(ok.values["review_paragraph"], text)
        wrong = check_fill(fill(review=text, review_refs=(other_ref,)), items, company_name="Uquip")
        self.assertEqual(wrong.values["review_paragraph"], "")
        self.assertTrue(any("差评段落" in issue for issue in wrong.issues))
        self.assertTrue(wrong.needs_attention)


class GenerationStepTests(TestCase):
    """批量生成：排队中 → 背调中 → 生成中，公司列表和联系人都看得到。"""

    def setUp(self):
        user = get_user_model().objects.create_user(username="steps")
        self.employee = Employee.objects.create(user=user, employee_code="STEPS", display_name="业务员")
        self.company = LeadCompany.objects.create(name="Uquip", website_url="https://www.uquip.de", country_code="DE")
        self.contact = LeadContact.objects.create(company=self.company, full_name="Anna Berg", email="anna@uquip.de")

    def stage(self):
        return with_letter_stage(LeadCompany.objects.filter(pk=self.company.pk)).get().letter_stage

    def test_steps_show_while_it_works(self):
        generation_queue.request_generation(contacts=[self.contact], employee=self.employee)
        self.assertEqual(self.stage(), LetterStage.QUEUED)
        seen = {}

        def research(company, llm=None):
            seen["research"] = (LeadContact.objects.get(pk=self.contact.pk).generate_step, self.stage())

        def generate(contact, actor_employee, llm=None):
            seen["write"] = (LeadContact.objects.get(pk=self.contact.pk).generate_step, self.stage())
            raise LLMError("CONNECTION_FAILED", "连不上 OpenAI")

        with patch.object(online_research, "should_run", return_value=True), \
                patch.object(online_research, "ensure", side_effect=research), \
                patch.object(generation_queue.sequences, "generate_sequence", side_effect=generate), \
                self.assertLogs("apps.outreach.generation_queue", level="ERROR"):
            self.assertTrue(generation_queue.process_next(None))
        self.assertEqual(seen["research"], (GenerateStep.RESEARCH, LetterStage.RESEARCHING))
        self.assertEqual(seen["write"], (GenerateStep.WRITE, LetterStage.GENERATING))
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.generate_status, self.contact.generate_step), (VerifyStatus.FAILED, ""))
        self.assertEqual(self.stage(), LetterStage.FAILED)

    def test_no_research_step_when_it_is_not_needed(self):
        generation_queue.request_generation(contacts=[self.contact], employee=self.employee)
        steps = []
        with patch.object(online_research, "should_run", return_value=False), \
                patch.object(online_research, "ensure") as ensure, \
                patch.object(generation_queue.sequences, "generate_sequence",
                             side_effect=lambda **kw: steps.append(LeadContact.objects.get(pk=self.contact.pk).generate_step)
                             or (_ for _ in ()).throw(LLMError("X", "x"))), \
                self.assertLogs("apps.outreach.generation_queue", level="ERROR"):
            generation_queue.process_next(None)
        ensure.assert_not_called()
        self.assertEqual(steps, [GenerateStep.WRITE])
