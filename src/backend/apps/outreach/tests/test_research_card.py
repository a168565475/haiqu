"""背调卡（M9）：5 项核对、程序算结论、风险不进客户资料和开发信、排队和失败重来。"""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.organizations.models import Employee
from apps.outreach import online_research, research_card, search
from apps.outreach.assistant import service as assistant
from apps.outreach.generation import evidence as letter_evidence
from apps.outreach.models import ContactLookup, Evidence, LeadCompany, ResearchCard, SearchChannel, SearchSettings

from .test_api import grant
from .test_imports import Base
from .test_search import BASE, logged

SITE = "https://garten-demo.example/"
NEWS = "https://news.example/a"


def checks(**answers):
    values = dict.fromkeys(research_card.CHECKS, "yes") | {"pays_safely": "unknown"} | answers
    return {name: {"answer": answer, "why_zh": f"{name} 的依据", "ids": ["E1"]} for name, answer in values.items()}


def item(kind, text, url=NEWS, severity="", same="yes"):
    return {"kind": kind, "fact_zh": text, "date": "2026-11", "severity": severity, "same_company": same, "source_url": url}


def searched(**values):
    return dict.fromkeys(research_card.TOPICS, True) | values


def card_json(**values):
    return {"checks": checks(), "verdict": "GOOD", "reason_zh": "产品对口，有 4 家门店", "watch_zh": "", "timing": [], "topics": [],
            "products": ["folding chair"], "next_steps": ["找采购"]} | values


class DecideTests(SimpleTestCase):
    def decide(self, grade="A", findings=(), **answers):
        return research_card.decide(checks(**answers), grade=grade, findings=list(findings))

    def test_rules(self):
        high = {"severity": "HIGH", "same_company": True}
        cases = [
            ({}, ("GOOD", "")), ({"pays_safely": "no"}, ("TRY", "pays_safely")), ({"buys_itself": "unknown"}, ("TRY", "buys_itself")),
            ({"big_enough": "no"}, ("TRY", "big_enough")), ({"fits": "unknown"}, ("UNKNOWN", "fits")), ({"fits": "no"}, ("HOLD", "fits")),
            ({"independent": "no"}, ("HOLD", "independent")), ({"independent": "unknown"}, ("TRY", "independent")),
            ({"findings": [high]}, ("HOLD", "risk")), ({"findings": [high | {"same_company": False}]}, ("GOOD", "")),
            ({"findings": [high | {"severity": "MEDIUM"}]}, ("GOOD", "")), ({"grade": "EXCLUDE"}, ("HOLD", "grade")),
            ({"fits": "unknown", "independent": "no"}, ("HOLD", "independent")),
        ]
        for values, expected in cases:
            with self.subTest(values):
                self.assertEqual(self.decide(**values), expected)


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class CardFlowTests(Base, TestCase):
    def setUp(self):
        self.make_people()
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        self.company = LeadCompany.objects.create(name="Garten Demo", website_url=SITE, country_code="DE", grade="A",
                                                  owner_employee=self.employee, online_research_at=timezone.now())
        Evidence.objects.create(company=self.company, source_type="ONLINE", url=SITE, retrieved_at=timezone.now(),
                                excerpt="[Customer reviews, web research] seat tears\n[中文] 座布接缝撕裂")

    def run_card(self, items=(), card=None, topics_searched=None, sources=(SITE, NEWS), **fakes):
        fake = FakeLLMClient({research_card.SEARCH_TASK: {"items": list(items), "searched": topics_searched or searched()},
                              research_card.WRITE_TASK: card or card_json()} | fakes)
        fake.search_sources = list(sources)
        research_card.start(company=self.company, employee=self.employee, force=True)
        self.assertTrue(research_card.process_next("w", llm=logged(fake)))
        return self.company.research_cards.first(), fake

    def test_done_card(self):
        card, fake = self.run_card([item("GROWTH", "11 月发布春季目录"), item("SCALE", "有 4 家门店")],
                                   card_json(topics=[{"fact_zh": "座布接缝撕裂", "offer_zh": "可以讲车缝加强", "ids": ["E1"]}],
                                             timing=[{"text_zh": "11 月发布春季目录", "ids": ["F1"]}], products=["Folding chair", "没有这个产品"]))
        self.assertEqual((card.status, card.verdict, card.error), ("DONE", "GOOD", ""))
        self.assertEqual((card.result["reason_zh"], card.result["products"]), ("产品对口，有 4 家门店", ["折叠椅"]))
        self.assertEqual(card.result["refs"]["F1"], {"label": "网页", "url": NEWS})
        self.assertEqual(list(self.company.evidence.filter(excerpt__startswith="[背调]").values_list("excerpt", "url")),
                         [("[背调] 11 月发布春季目录", NEWS)])  # 差评来的话题不重复存
        self.assertEqual([(row["label"], row["text"]) for row in research_card.payload(self.company, self.employee)["material"]],
                         [("扩张信号", "11 月发布春季目录"), ("规模", "有 4 家门店"), ("差评", "座布接缝撕裂")])
        self.assertEqual([call.task for call in fake.calls], [research_card.SEARCH_TASK, research_card.WRITE_TASK])  # 30 天内做过网上背调，不再花钱
        self.assertEqual(search.usage(search.search_channel())["today"], 1)  # 算进联网搜索渠道
        self.run_card()  # 重新背调：旧的那几条换掉，不越积越多
        self.assertFalse(self.company.evidence.filter(excerpt__startswith="[背调]").exists())
        self.assertEqual(self.company.evidence.count(), 1)

    def test_competitor_owner_overrules_ai(self):
        owned = card_json(checks=checks(independent="no"), watch_zh="连年亏损")
        owned["checks"]["independent"].update(why_zh="母公司是宁波某集团", ids=["F1"])
        card, _ = self.run_card([item("OWNER", "母公司是宁波某集团")], owned)
        self.assertEqual((card.verdict, card.result["reason_zh"], card.result["watch_zh"]),
                         ("HOLD", "母公司是宁波某集团", ""))
        owned["checks"]["pays_safely"].update(answer="no", why_zh="连年亏损")
        card, _ = self.run_card([item("OWNER", "母公司是宁波某集团")], owned)
        self.assertEqual((card.result["reason_zh"], card.result["watch_zh"]), ("母公司是宁波某集团", "连年亏损"))
        self.company.refresh_from_db()
        self.assertEqual(self.company.grade, "A")  # 不改分级

    def test_high_risk_overrules_ai(self):
        card, _ = self.run_card([item("RISK", "正在破产清算", severity="HIGH")])
        self.assertEqual((card.verdict, card.result["reason_zh"]), ("HOLD", "正在破产清算"))

    def test_good_card_without_usable_ai_reason(self):
        """程序判「值得做」，AI 判得不一样或没写理由：理由用核对结果拼，不能做不成。"""
        for values in ({"verdict": "TRY", "reason_zh": "AI 觉得再看看"}, {"reason_zh": ""}, {"reason_zh": " "}):
            with self.subTest(values):
                card, _ = self.run_card(card=card_json(**values))
                self.assertEqual((card.status, card.verdict, card.error), ("DONE", "GOOD", ""))
                self.assertEqual(card.result["reason_zh"], "产品对口、自己采购、规模够、独立经营都已确认，还没确认「付款放心」")
        safe = card_json(checks=checks(pays_safely="yes"), verdict="TRY")
        card, _ = self.run_card(card=safe)
        self.assertEqual((card.verdict, card.result["reason_zh"]), ("GOOD", "产品对口、自己采购、规模够、独立经营、付款放心都已确认"))

    def test_answers_without_proof_become_unknown(self):
        loose = card_json()
        loose["checks"]["buys_itself"]["ids"] = ["E99"]
        loose["checks"]["independent"]["ids"] = []
        card, _ = self.run_card(card=loose)
        self.assertEqual((card.result["checks"]["buys_itself"]["answer"], card.result["checks"]["independent"]["answer"]), ("unknown", "yes"))
        self.assertEqual((card.verdict, card.result["reason_zh"]), ("TRY", "还没确认「自己采购」：buys_itself 的依据"))
        card, _ = self.run_card(card=card_json(), topics_searched=searched(owner=False))
        self.assertEqual(card.result["checks"]["independent"]["answer"], "unknown")  # 没查过股东，不能说没有同行控股

    def test_findings_need_opened_pages_and_same_company(self):
        card, fake = self.run_card([item("RISK", "编的网页", "https://made-up.example/x", "HIGH"), item("RISK", "没有网址", "", "HIGH"),
                                    item("RISK", "同名公司破产", severity="HIGH", same="unsure"), item("SCALE", "50 人", NEWS + "?utm_source=openai")])
        self.assertEqual([(f["id"], f["text"], f["same_company"], f["url"]) for f in card.result["findings"]],
                         [("F1", "同名公司破产", False, NEWS), ("F2", "50 人", True, NEWS)])
        self.assertEqual(card.verdict, "GOOD")
        self.assertNotIn("同名公司破产", fake.calls[-1].user)  # 不参与结论

    def test_risk_never_reaches_letters(self):
        found = [item("RISK", "连续三年亏损", severity="MEDIUM"), item("OWNER", "母公司是某集团"), item("GROWTH", "新开两家门店")]
        leaky = card_json(timing=[{"text_zh": "亏损收窄，正好谈", "ids": ["F1"]}, {"text_zh": "新开两家门店", "ids": ["F3"]}],
                          topics=[{"fact_zh": "换了母公司", "offer_zh": "x", "ids": ["E1", "F2"]}, {"fact_zh": "没出处的话题", "offer_zh": "x", "ids": []}])
        card, _ = self.run_card(found, leaky)
        self.assertEqual(([t["text_zh"] for t in card.result["timing"]], card.result["topics"]), (["新开两家门店"], []))
        prompt = letter_evidence.as_prompt(letter_evidence.collect(self.company))  # 写开发信时发给 AI 的客户资料
        self.assertIn("新开两家门店", prompt)
        for secret in ("亏损", "母公司", "某集团"):
            self.assertNotIn(secret, prompt)
        internal = assistant.company_context(self.company)
        self.assertIn("背调（仅内部", internal)
        self.assertIn("连续三年亏损", internal)
        self.assertIn("标「背调（仅内部）」的内容", assistant.POLICY)

    def test_misfiled_risk_is_blocked_by_words(self):
        """AI 分错类、只引用普通资料，也不能把风险和股东带出去。"""
        found = [item("GROWTH", "2026 年被宁波某集团收购"), item("GROWTH", "上架新款折叠椅")]
        leaky = card_json(timing=[{"text_zh": "刚被收购，正好谈", "ids": ["F1"]}],
                          topics=[{"fact_zh": "连年亏损要降成本", "offer_zh": "x", "ids": ["E1"]}, {"fact_zh": "上架新款折叠椅", "offer_zh": "x", "ids": ["F2"]}])
        card, _ = self.run_card(found, leaky)
        self.assertEqual((card.result["timing"], [t["fact_zh"] for t in card.result["topics"]]), ([], ["上架新款折叠椅"]))
        self.assertEqual(len(card.result["findings"]), 2)  # 卡上照样看得到
        prompt = letter_evidence.as_prompt(letter_evidence.collect(self.company))
        self.assertEqual(prompt.count("上架新款折叠椅"), 1)  # 扩张信号和话题是同一句，只存一次
        self.assertNotIn("收购", prompt)

    def test_failure_keeps_old_card_and_can_retry(self):
        done, _ = self.run_card()
        research_card.start(company=self.company, employee=self.employee, force=True)
        self.assertTrue(research_card.process_next("w", llm=logged(FakeLLMClient())))
        data = research_card.payload(self.company, self.employee)
        self.assertEqual((data["card"]["id"], data["running"]), (str(done.pk), ""))
        self.assertIn("背调没做成", data["error"])
        again, _ = self.run_card()
        self.assertEqual((again.status, research_card.payload(self.company, self.employee)["error"]), ("DONE", ""))

    def test_stuck_card_is_released(self):
        card = research_card.start(company=self.company, employee=self.employee)
        ResearchCard.objects.filter(pk=card.pk).update(status="WRITING", started_at=timezone.now() - timedelta(minutes=20))
        self.assertFalse(research_card.process_next("w"))
        card.refresh_from_db()
        self.assertEqual((card.status, card.error), ("FAILED", "背调超时没有完成，请重新背调。"))

    def test_reuse_one_open_and_limits(self):
        first = research_card.start(company=self.company, employee=self.employee)
        self.assertEqual(research_card.start(company=self.company, employee=self.employee, force=True).pk, first.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ResearchCard.objects.create(company=self.company)
        ResearchCard.objects.filter(pk=first.pk).update(status="DONE", finished_at=timezone.now() - timedelta(days=5))
        self.assertEqual(research_card.start(company=self.company, employee=self.employee).pk, first.pk)
        SearchSettings.objects.update(research_daily_limit=1)
        with self.assertRaisesMessage(ValidationError, "今天的 1 家已经用完"):
            research_card.start(company=self.company, employee=self.employee, force=True)
        ResearchCard.objects.update(status="FAILED")
        self.assertEqual(research_card.blocked_reason(self.company, self.employee), "")  # 失败的不算次数
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=False)
        self.assertIn("现在不能用", research_card.blocked_reason(self.company, self.employee))
        self.assertIn("没有官网", research_card.blocked_reason(LeadCompany.objects.create(name="无网站"), self.employee))

    def test_runs_online_research_first_when_stale(self):
        LeadCompany.objects.filter(pk=self.company.pk).update(online_research_at=None)
        self.company.refresh_from_db()
        finding = {"topic": "LINKEDIN", "fact": "20 staff", "fact_zh": "领英显示 20 人", "product": "", "source_url": NEWS}
        _, fake = self.run_card(**{online_research.TASK: {"findings": [finding], "amazon_store_url": "", "company_linkedin_url": "", "notes_zh": ""}})
        self.assertEqual(fake.calls[0].task, online_research.TASK)
        self.assertIn("领英显示 20 人", fake.calls[-1].user)
        self.assertEqual([row["label"] for row in research_card.material(self.company)], ["领英"])

    @patch("apps.outreach.research_card.online_research.ensure", side_effect=lambda company, llm=None: None)
    def test_works_with_no_material_at_all(self, _ensure):
        Evidence.objects.all().delete()
        card, _ = self.run_card(card=card_json(checks=checks(), topics=[], verdict="GOOD"), topics_searched=searched(owner=False))
        self.assertEqual(card.verdict, "UNKNOWN")


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class AutoCardTests(Base, TestCase):
    """新进来的 A 级客户自动背调：只查 A 级，每天有上限，业务员自己点的排在前面。"""

    def setUp(self):
        self.make_people()
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        self.settings(limit=2)
        self.company = self.lead("Auto A")

    def settings(self, enabled=True, limit=2):
        SearchSettings.load()
        SearchSettings.objects.update(research_auto_enabled=enabled, research_auto_daily_limit=limit)

    def lead(self, name, grade="A", **values):
        site = f"https://{name.lower().replace(' ', '-')}.example"
        return LeadCompany.objects.create(**{"name": name, "website_url": site, "country_code": "DE", "grade": grade,
                                             "owner_employee": self.employee, "online_research_at": timezone.now()} | values)

    def claim(self, later=timedelta(minutes=6)):
        card = research_card.claim_next(timezone.now() + later)
        return card and card.company.name

    def test_which_companies_are_queued(self):
        card = research_card.queue_auto(self.company)
        self.assertEqual((card.auto, card.status, card.requested_by_employee), (True, "QUEUED", None))
        self.assertIsNone(research_card.queue_auto(self.company))  # 已经排着
        ResearchCard.objects.update(status="DONE", finished_at=timezone.now())
        self.assertIsNone(research_card.queue_auto(self.company))  # 查过
        for company in (self.lead("Only B", "B"), self.lead("No site", website_url=""), self.lead("Unfit", status="DISQUALIFIED"),
                        self.lead("Gone", archived_at=timezone.now())):
            self.assertIsNone(research_card.queue_auto(company), company.name)
        self.settings(enabled=False)
        self.assertIsNone(research_card.queue_auto(self.lead("Off")))

    def test_waits_for_contact_lookup_then_keeps_to_the_daily_limit(self):
        for name in ("Auto A", "Auto B", "Auto C"):
            research_card.queue_auto(LeadCompany.objects.filter(name=name).first() or self.lead(name))
        self.assertIsNone(self.claim(timedelta(minutes=1)))  # 先等 XFindly 查完联系人和海关
        self.assertEqual([self.claim(), self.claim(), self.claim()], ["Auto A", "Auto B", None])  # 每天 2 家
        ResearchCard.objects.exclude(status="QUEUED").update(status="DONE")
        self.assertEqual(self.claim(timedelta(days=1)), "Auto C")  # 第二天接着查

    def test_switched_off_or_channel_down_keeps_waiting(self):
        research_card.queue_auto(self.company)
        self.settings(enabled=False)
        self.assertIsNone(self.claim())
        self.settings()
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=False)
        self.assertIsNone(self.claim())
        self.assertEqual(ResearchCard.objects.get().status, "QUEUED")  # 不算失败，渠道好了再查

    def test_no_longer_wanted_is_dropped(self):
        for name, change in (("Down", {"grade": "C"}), ("Unfit", {"status": "DISQUALIFIED"}), ("Gone", {"archived_at": timezone.now()})):
            company = self.lead(name)
            research_card.queue_auto(company)
            LeadCompany.objects.filter(pk=company.pk).update(**change)
        research_card.queue_auto(self.company)
        self.assertEqual([self.claim(), self.claim()], ["Auto A", None])
        self.assertEqual(ResearchCard.objects.count(), 1)

    def test_salesperson_goes_first_and_can_take_over(self):
        research_card.queue_auto(self.company)
        clicked = self.lead("Clicked", "C")
        research_card.start(company=clicked, employee=self.employee)
        waiting = research_card.payload(self.company, self.employee)
        self.assertEqual((waiting["running"], waiting["auto_waiting"], waiting["blocked_reason"]), ("", True, ""))  # 等着的时候也能自己点
        self.assertEqual(self.claim(), "Clicked")
        ResearchCard.objects.filter(company=clicked).update(status="DONE")
        self.settings(limit=1)
        ResearchCard.objects.create(company=self.lead("Used up"), auto=True, status="DONE", started_at=timezone.now())
        self.assertIsNone(self.claim())
        card = research_card.start(company=self.company, employee=self.employee)
        self.assertEqual((card.auto, card.requested_by_employee), (False, self.employee))
        self.assertEqual(research_card.used_today(self.employee), 2)
        taken = research_card.payload(self.company, self.employee)
        self.assertEqual((taken["running"], taken["auto_waiting"]), ("排队中", False))
        self.assertEqual(self.claim(timedelta()), "Auto A")

    def test_finished_card_says_it_was_automatic(self):
        research_card.queue_auto(self.company)
        fake = FakeLLMClient({research_card.SEARCH_TASK: {"items": [], "searched": searched()}, research_card.WRITE_TASK: card_json()})
        fake.search_sources = [SITE]
        self.assertTrue(research_card.process_next("w", now=timezone.now() + timedelta(minutes=6), llm=logged(fake)))
        card = research_card.payload(self.company, self.employee)["card"]
        self.assertEqual((card["auto"], card["requested_by_name"]), (True, ""))
        self.assertEqual(research_card.used_today(self.employee), 0)  # 不占业务员自己的次数


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class CardApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username=f"card_{uuid4().hex[:6]}")
        self.employee = Employee.objects.create(user=self.user, employee_code=f"R{uuid4().hex[:5].upper()}", display_name="业务")
        grant(self.user, "outreach.view_leadcompany", "outreach.change_leadcompany")
        self.client.force_login(self.user)
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        self.company = LeadCompany.objects.create(name="Mine", website_url=SITE, country_code="DE", owner_employee=self.employee)
        self.path = f"{BASE}/companies/{self.company.pk}/research-card/"

    def test_material_visible_before_any_card(self):
        now = timezone.now()
        Evidence.objects.create(company=self.company, source_type="ONLINE", url=NEWS, excerpt="[Amazon, web research] x\n[中文] 售价 159 美元", retrieved_at=now)
        Evidence.objects.create(company=self.company, source_type="SEARCH_SNIPPET", url=NEWS, excerpt="[搜索时看到] 椅子售罄", retrieved_at=now)
        Evidence.objects.create(company=self.company, source_type="WEBSITE", url=SITE, excerpt="官网正文", retrieved_at=now)
        ContactLookup.objects.create(company=self.company, channel=SearchChannel.objects.get(code="xfindly_mcp"), domain="x", status="DONE",
                                     extra={"exhibitions": [{"fair": "spoga", "company": "Mine", "country": "DE"}], "customs": None})
        data = self.client.get(self.path).data["data"]
        self.assertIsNone(data["card"])
        self.assertEqual([(row["label"], row["text"]) for row in data["material"]], [("亚马逊", "售价 159 美元"), ("搜索线索", "椅子售罄")])
        self.assertEqual(data["extra"]["exhibitions"][0]["fair"], "spoga")
        self.assertEqual(data["blocked_reason"], "")

    def test_start_and_poll(self):
        started = self.client.post(f"{self.path}start/", {}, format="json")
        self.assertEqual((started.status_code, started.data["data"]["running"]), (200, "排队中"), started.data)
        self.client.post(f"{self.path}start/", {"force": True}, format="json")
        self.assertEqual(ResearchCard.objects.count(), 1)
        self.assertEqual(ResearchCard.objects.get().requested_by_employee, self.employee)

    def test_other_salespeople_cannot_see_or_start(self):
        other = LeadCompany.objects.create(name="Theirs", website_url="https://theirs.example", owner_employee=Employee.objects.create(
            employee_code=f"O{uuid4().hex[:5].upper()}", display_name="别人"))
        for method, path in (("get", "research-card/"), ("post", "research-card/start/")):
            self.assertEqual(getattr(self.client, method)(f"{BASE}/companies/{other.pk}/{path}").status_code, 404)
        viewer = get_user_model().objects.create_user(username=f"view_{uuid4().hex[:6]}")
        employee = Employee.objects.create(user=viewer, employee_code=f"V{uuid4().hex[:5].upper()}", display_name="只看")
        LeadCompany.objects.filter(pk=self.company.pk).update(owner_employee=employee)
        grant(viewer, "outreach.view_leadcompany")
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(self.path).status_code, 200)
        self.assertEqual(self.client.post(f"{self.path}start/").status_code, 403)
