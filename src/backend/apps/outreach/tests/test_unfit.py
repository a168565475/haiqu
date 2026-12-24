"""标「不合适」（M8-T4）：不再写开发信、可以恢复；指令搜索下次避开同类，普通搜索不变。"""
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.outreach import finders, generation_queue, guided, search, sequences, unfit, workbench
from apps.outreach.models import (
    CandidateResult, ContactLookup, LeadCompany, LeadContact, LeadGrade, SearchCandidate, SearchChannel, SearchKind, SearchRun,
    SearchSettings, Sequence, SequenceStatus,
)

from .test_api import grant
from .test_imports import Base
from .test_workbench import BASE, person


def lead(name, owner=None, country="DE", **kwargs):
    domain = name.lower().replace(" ", "-")
    company = LeadCompany.objects.create(name=name, website_url=f"https://{domain}.example", country_code=country,
                                         owner_employee=owner, **kwargs)
    LeadContact.objects.create(company=company, email=f"info@{domain}.example")
    return company


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class UnfitTests(Base, TestCase):
    def setUp(self):
        self.make_people()
        self.company = lead("Demo Fabrik", self.employee, grade=LeadGrade.A)
        self.contact = self.company.contacts.get()

    def mark(self, company=None, reason="PEER", note="", employee=None):
        return unfit.mark(company=company or self.company, reason=reason, note=note, employee=employee or self.employee)

    def test_no_letters_until_restored(self):
        company = self.mark(note=" 有自己的  工厂 ")
        self.assertEqual((company.status, company.unfit_reason, company.unfit_note, company.unfit_by_employee),
                         ("DISQUALIFIED", "PEER", "有自己的 工厂", self.employee))
        self.assertIsNotNone(company.unfit_at)
        self.assertEqual(generation_queue.eligible_contacts([company.pk]), [])
        self.contact.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, "同行工厂"):
            sequences._check_contact(self.contact)
        self.assertEqual(workbench.summary(employee=self.employee, see_all=False)["leads"]["total"], 0)

        company = unfit.restore(company=company)
        self.assertEqual((company.status, company.unfit_reason, company.unfit_note, company.unfit_by_employee, company.unfit_at),
                         ("NEW", "", "", None, None))
        self.assertEqual(generation_queue.eligible_contacts([company.pk]), [self.contact])
        self.assertEqual(workbench.summary(employee=self.employee, see_all=False)["leads"]["total"], 1)

    def test_other_needs_a_note(self):
        with self.assertRaises(ValidationError) as ctx:
            self.mark(reason="OTHER", note="  ")
        self.assertIn("note", ctx.exception.detail)

    def test_letters_in_progress_must_be_stopped_first(self):
        sequence = Sequence.objects.create(contact=self.contact, owner_employee=self.employee, to_email=self.contact.email,
                                           status=SequenceStatus.PENDING_REVIEW)
        for status in (SequenceStatus.PENDING_REVIEW, SequenceStatus.ACTIVE, SequenceStatus.PAUSED):
            Sequence.objects.filter(pk=sequence.pk).update(status=status)
            with self.subTest(status), self.assertRaisesMessage(ValidationError, "开发信"):
                self.mark()
        Sequence.objects.filter(pk=sequence.pk).update(status=SequenceStatus.STOPPED)
        LeadContact.objects.filter(pk=self.contact.pk).update(generate_status="PENDING")
        with self.assertRaisesMessage(ValidationError, "正在写开发信"):
            self.mark()
        LeadContact.objects.filter(pk=self.contact.pk).update(generate_status="")
        self.assertEqual(self.mark().status, "DISQUALIFIED")

    def test_waiting_auto_lookup_is_dropped(self):
        channel = SearchChannel.objects.get(code="xfindly")
        auto = ContactLookup.objects.create(company=self.company, channel=channel, domain="x.example", auto=True)
        asked = ContactLookup.objects.create(company=self.company, channel=channel, domain="x.example")
        self.mark()
        auto.refresh_from_db()
        asked.refresh_from_db()
        self.assertEqual((auto.status, asked.status), ("FAILED", "QUEUED"))
        self.company.refresh_from_db()
        self.assertIsNone(finders.queue_auto_lookup(self.company))

    # ── 指令搜索避开同类 ──

    def guided_prompt(self, **kwargs):
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        run, = guided.queue_guided(**({"markets": ["DE"], "products": ["folding chair"], "count": 3, "directions": ["IMPORT"],
                                       "employee": self.employee} | kwargs))
        return search._prompt(run, SearchSettings.load())

    def test_guided_search_avoids_the_same_kind(self):
        self.assertNotIn("REJECTED", self.guided_prompt())
        self.mark(note="自有工厂")
        self.mark(lead("Klein Laden"), "TOO_SMALL")
        self.mark(lead("Alter Kunde"), "COOPERATING")
        self.mark(lead("Paris Usine", country="FR"), "PEER")
        prompt = self.guided_prompt()
        block = prompt.split("REJECTED", 1)[1]
        self.assertIn("a factory that makes the same products as us: 1", block)
        self.assertIn("too small: 1", block)
        self.assertIn("Demo Fabrik (DE, demo-fabrik.example)", block)
        self.assertIn("自有工厂", block)
        self.assertNotIn("Alter Kunde", prompt)  # 已在合作的只排除这一家，不影响同类
        self.assertIn("alter-kunde.example", prompt)
        self.assertNotIn("Paris Usine", prompt)  # 别的国家、别的品类

    def test_same_product_in_another_country_counts(self):
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        paris = lead("Paris Usine", country="FR")
        run = SearchRun.objects.create(channel=SearchChannel.objects.get(code="openai_web"), kind=SearchKind.COMBO, market="FR",
                                       product="beach chair, folding chair")
        SearchCandidate.objects.create(run=run, name=paris.name, company=paris, result=CandidateResult.CREATED)
        self.mark(paris)
        self.assertIn("Paris Usine", self.guided_prompt())
        self.assertNotIn("Paris Usine", self.guided_prompt(products=["gazebo"]))

    def test_only_the_latest_examples_are_sent(self):
        for index in range(12):
            self.mark(lead(f"Fabrik {index:02d}"))
        prompt = self.guided_prompt()
        self.assertIn("a factory that makes the same products as us: 12", prompt)
        self.assertIn("Fabrik 11 (", prompt)
        self.assertIn("Fabrik 02 (", prompt)
        self.assertNotIn("Fabrik 01 (", prompt)

    def test_normal_search_stays_the_same(self):
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        run, = search.queue_searches(markets=["DE"], products=["folding chair"], employee=self.employee)
        before = search._prompt(run, SearchSettings.load())
        self.mark()
        self.assertEqual(search._prompt(run, SearchSettings.load()), before)


class UnfitApiTests(TestCase):
    def setUp(self):
        self.user, self.me = person("小王")
        _, self.other = person("小李")
        grant(self.user, "outreach.view_leadcompany", "outreach.view_searchsettings", "outreach.add_sequence")
        self.client = APIClient()
        self.client.force_login(self.user)
        self.mine, self.theirs = lead("Mine", self.me), lead("Theirs", self.other)

    def url(self, company, name):
        return f"{BASE}/companies/{company.pk}/{name}/"

    def test_mark_and_restore(self):
        self.assertEqual(self.client.post(self.url(self.mine, "unfit"), {"reason": "PEER"}).status_code, 403)
        grant(self.user, "outreach.change_leadcompany")
        self.assertEqual(self.client.post(self.url(self.theirs, "unfit"), {"reason": "PEER"}).status_code, 404)  # 别人的客户
        self.assertEqual(self.client.post(self.url(self.mine, "unfit"), {"reason": "NOPE"}).status_code, 400)
        data = self.client.post(self.url(self.mine, "unfit"), {"reason": "OTHER", "note": "只做租赁"}).data["data"]
        self.assertEqual((data["status_label"], data["unfit_reason_label"], data["unfit_note"], data["unfit_by_name"]),
                         ("不开发", "其他", "只做租赁", "小王"))
        row = self.client.get(f"{BASE}/companies/", {"status": "DISQUALIFIED"}).data["data"][0]
        self.assertEqual((row["name"], row["unfit_reason_label"]), ("Mine", "其他"))
        options = self.client.get(f"{BASE}/companies/options/").data["data"]["unfit_reasons"]
        self.assertEqual([item["label"] for item in options], ["同行工厂", "规模太小", "不卖相关产品", "已在合作", "其他"])
        with patch("apps.outreach.api.views.sequence_services.active_template"):
            result = self.client.post(f"{BASE}/companies/bulk/", {"ids": [str(self.mine.pk)], "action": "generate"}, format="json").data
        self.assertEqual(result["count"], 0)
        self.assertIn("不合适", result["message"])
        data = self.client.post(self.url(self.mine, "restore")).data["data"]
        self.assertEqual((data["status_label"], data["unfit_reason_label"]), ("新线索", ""))

    def test_search_result_shows_who_is_unfit_only_for_own_companies(self):
        run = SearchRun.objects.create(channel=SearchChannel.objects.get(code="openai_web"), market="DE", product="tent",
                                       requested_by_employee=self.me)
        for company in (self.mine, self.theirs):
            SearchCandidate.objects.create(run=run, name=company.name, company=company, result=CandidateResult.DUPLICATE)
            unfit.mark(company=company, reason="TOO_SMALL", note="", employee=self.me)
        rows = self.client.get(f"{BASE}/search/runs/{run.pk}/").data["data"]["candidates"]
        self.assertEqual({row["name"]: row["company_unfit"] for row in rows}, {"Mine": "规模太小", "Theirs": ""})
