"""查联系人 →「AI 找关键人」，再用 Hunter 按名字查邮箱。"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.organizations.models import Employee
from apps.outreach import finders, people_ai
from apps.outreach.models import ContactLookup, LeadCompany, LeadContact, SearchChannel
from apps.outreach.providers.fake import FakePageFetcher

from .test_api import grant
from .test_finders import BASE, FERNET, FakeHttp

AI_PEOPLE = {"notes_zh": "", "company_linkedin_url": "https://de.linkedin.com/company/reimo-gmbh/about/",
             "company_facebook_url": "https://www.facebook.com/sharer.php?u=x", "people": [
    {"full_name": "Anna Schmidt", "title": "Head of Purchasing", "linkedin_url": "https://www.linkedin.com/in/annaschmidt",
     "public_email": "", "source_url": "https://reimo.com/team", "still_there": True},
    {"full_name": "Max Muster", "title": "Geschäftsführer", "linkedin_url": "", "public_email": "max@reimo.com",
     "source_url": "https://www.reimo.com/impressum", "still_there": True},
    {"full_name": "Made Up", "title": "Buyer", "linkedin_url": "", "public_email": "", "source_url": "https://other.com/x",
     "still_there": True},
    {"full_name": "Old Guy", "title": "Purchasing", "linkedin_url": "", "public_email": "", "source_url": "https://reimo.com/team",
     "still_there": False},
    {"full_name": "Eve Gmail", "title": "Category Manager", "linkedin_url": "https://de.linkedin.com/company/reimo",
     "public_email": "eve@gmail.com", "source_url": "https://reimo.com/team", "still_there": True},
]}


def ai():
    fake = FakeLLMClient({"outreach.find_people": AI_PEOPLE})
    fake.search_sources = ["https://reimo.com/team", "https://www.reimo.com/impressum"]
    return fake


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[FERNET])
class PeopleAiTests(TestCase):
    def setUp(self):
        self.web = SearchChannel.objects.get(code="openai_web")
        self.web.is_enabled = True
        self.web.save()
        self.hunter = SearchChannel.objects.get(code="hunter")
        self.company = LeadCompany.objects.create(name="Reimo", website_url="https://www.reimo.com/", country_code="DE")
        user = get_user_model().objects.create_user(username="people")
        self.employee = Employee.objects.create(user=user, employee_code="PEOPLE", display_name="业务员")
        LeadCompany.objects.filter(pk=self.company.pk).update(owner_employee=self.employee)
        grant(user, "outreach.view_leadcompany", "outreach.change_leadcompany")
        self.client = APIClient()
        self.client.force_login(user)
        page = patch("apps.outreach.people_ai.get_page_fetcher", return_value=FakePageFetcher({"https://www.reimo.com/impressum": "<p>max@reimo.com</p>"}))
        page.start()
        self.addCleanup(page.stop)

    def test_a_directory_home_page_proves_nothing(self):
        """考试查出来的：出处只写到 rocketreach 首页，证明不了这个人。"""
        def person(name, source):
            return {"full_name": name, "title": "Buyer", "linkedin_url": "", "public_email": "", "source_url": source, "still_there": True}

        fake = FakeLLMClient({"outreach.find_people": {**AI_PEOPLE, "people": [person("Bianca Seiler", "https://rocketreach.example"), person("Jörg Müller", "https://xing.example/"), person("Eva Klein", "https://reimo.com/")]}})
        fake.search_sources = ["https://rocketreach.example/top-people", "https://xing.example/profile/Joerg_Muller", "https://xing.example/profile/J%C3%B6rg_Mueller", "https://xing.example/profile/Jorg_Muller12", "https://reimo.com/"]
        people = people_ai.find_people(self.company, llm=fake)
        self.assertEqual([(item.full_name, item.source_url) for item in people], [("Jörg Müller", "https://xing.example/profile/Jorg_Muller12"), ("Eva Klein", "https://reimo.com/")])

    def test_an_email_must_stand_on_that_page(self):
        for text, kept in (("Max Muster, max@reimo.com", "max@reimo.com"), ("Max Muster, office@reimo.com", ""), (None, "")):
            with self.subTest(kept or text):
                fetcher = FakePageFetcher({"https://www.reimo.com/impressum": f"<p>{text}</p>"} if text else {})
                people = {item.full_name: item.email for item in people_ai.find_people(self.company, llm=ai(), fetcher=fetcher)}
                self.assertEqual(people["Max Muster"], kept)

    def test_find_people_filters_unseen_and_bad_data(self):
        people = people_ai.find_people(self.company, llm=ai())
        self.assertEqual([p.full_name for p in people], ["Anna Schmidt", "Max Muster", "Eve Gmail"])
        anna, max_, eve = people
        self.assertTrue(anna.decision_maker and max_.decision_maker and eve.decision_maker)
        self.assertEqual((anna.email, anna.linkedin_url), ("", "https://www.linkedin.com/in/annaschmidt"))
        self.assertEqual(max_.email, "max@reimo.com")  # 官网上公开的
        self.assertEqual((eve.email, eve.linkedin_url), ("", ""))  # 不是对方域名的邮箱、不是个人领英，都不要
        self.company.refresh_from_db()
        self.assertEqual(self.company.social_links, {"linkedin": {"url": "https://www.linkedin.com/company/reimo-gmbh",
                                                                  "source": "AI 搜索"}})

    def test_local_job_titles_follow_the_country(self):
        fake = ai()
        people_ai.find_people(self.company, llm=fake)
        self.assertIn("German: Einkaufsleiter, Einkäufer", fake.calls[0].user)
        self.assertNotIn("Acheteur", fake.calls[0].user)
        LeadCompany.objects.filter(pk=self.company.pk).update(country_code="US")
        self.company.refresh_from_db()
        fake = ai()
        people_ai.find_people(self.company, llm=fake)
        self.assertNotIn("Job titles", fake.calls[0].user)

    def test_lookup_then_email_by_name(self):
        self.assertEqual(finders.available(), [{"code": "ai", "name": "AI 找关键人"}])
        lookup = finders.request_lookup(company=self.company, employee=self.employee, channel_code="ai")
        self.assertEqual(lookup.channel, self.web)
        lookup = finders.run_lookup(lookup, llm=ai())
        self.assertEqual((lookup.status, lookup.credits_used, len(lookup.people)), ("DONE", 0, 3))
        # 没开 Hunter：查不了邮箱
        with self.assertRaises(Exception):
            finders.find_email(lookup=lookup, index=0)
        finders.set_credentials(self.hunter, {"api_key": "k"})
        self.hunter.is_enabled = True
        self.hunter.save()
        http = FakeHttp({("GET", "email-finder"): (200, {"data": {"email": "anna.schmidt@reimo.com", "score": 96,
                                                                   "verification": {"status": "valid"}}})})
        lookup = finders.find_email(lookup=lookup, index=0, http=http)
        self.assertEqual(http.calls[0][2], {"domain": "reimo.com", "first_name": "Anna", "last_name": "Schmidt"})
        anna = lookup.people[0]
        self.assertEqual((anna["email"], anna["email_status"], anna["confidence"]), ("anna.schmidt@reimo.com", "VALID", 96))
        hunter_record = ContactLookup.objects.get(channel=self.hunter)
        self.assertEqual((hunter_record.by_name, hunter_record.credits_used), (True, 1))
        self.assertEqual(finders.usage(self.hunter)["month_credits"], 1)
        # 加进联系人：来源写 Hunter
        self.assertEqual(finders.add_people(lookup=lookup, emails=["anna.schmidt@reimo.com", "max@reimo.com"]), 2)
        contact = LeadContact.objects.get(email="anna.schmidt@reimo.com")
        self.assertIn("Hunter.io", contact.email_check_detail)
        self.assertTrue(contact.is_decision_maker)
        # 弹窗里显示的还是 AI 那次查询，不被按名字查的记录顶掉
        page = self.client.get(f"{BASE}/companies/{self.company.pk}/contact-lookup/").data["data"]
        self.assertEqual((page["lookup"]["id"], page["lookup"]["channel"]), (str(lookup.pk), "AI 找关键人"))
        self.assertEqual(page["email_finder"], "Hunter.io")

    def test_find_email_api_not_found(self):
        lookup = finders.run_lookup(finders.request_lookup(company=self.company, employee=self.employee, channel_code="ai"), llm=ai())
        finders.set_credentials(self.hunter, {"api_key": "k"})
        self.hunter.is_enabled = True
        self.hunter.save()
        http = FakeHttp({("GET", "email-finder"): (200, {"data": {"email": None}})})
        with patch("apps.outreach.finders.http_json", http):
            response = self.client.post(f"{BASE}/companies/{self.company.pk}/contact-lookup/{lookup.pk}/find-email/",
                                        {"index": 2}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["data"]["lookup"]["people"][2]["email_missing"])
        self.assertFalse(ContactLookup.objects.filter(channel=self.hunter).exists())  # 没查到不扣点
