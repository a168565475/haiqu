from importlib import import_module

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.organizations.models import Employee
from apps.outreach import finders, job_titles
from apps.outreach.models import ContactLookup, ContactLookupStatus, EmailStatus, LeadCompany, LeadContact, SearchChannel

from .test_api import grant

BASE = "/api/v1/outreach"
FERNET = "x8hS3vYc7Kq0d2eWm4pT9bN1uZ6aL5rJ0oQyE3iVfGk="

HUNTER_SEARCH = {"data": {"domain": "reimo.com", "emails": [
    {"value": "info@reimo.com", "type": "generic", "confidence": 90},
    {"value": "Anna.Schmidt@reimo.com", "type": "personal", "confidence": 94, "first_name": "Anna", "last_name": "Schmidt",
     "position": "Head of Purchasing", "seniority": "senior", "department": "procurement",
     "linkedin": "https://www.linkedin.com/in/annaschmidt", "verification": {"status": "valid"},
     "sources": [{"uri": "https://reimo.com/team"}]},
    {"value": "tom@reimo.com", "type": "personal", "confidence": 70, "first_name": "Tom", "last_name": "Weber",
     "position": "Marketing Assistant", "seniority": "junior", "department": "marketing",
     "verification": {"status": "accept_all"}},
]}, "meta": {"results": 3}}


class FakeHttp:
    """按 (方法, 网址片段) 回放；记下每次请求。"""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, *, params=None, data=None, headers=None):
        self.calls.append((method, url, params, data, headers))
        for (m, part), reply in self.routes.items():
            if m == method and part in url:
                return reply() if callable(reply) else reply
        return 404, {"errors": [{"details": f"no route {url}"}]}


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[FERNET])
class FinderTests(TestCase):
    def setUp(self):
        self.hunter = SearchChannel.objects.get(code="hunter")
        self.snov = SearchChannel.objects.get(code="snov")
        self.company = LeadCompany.objects.create(name="Reimo", website_url="https://www.reimo.com/")
        user = get_user_model().objects.create_user(username="finder")
        self.employee = Employee.objects.create(user=user, employee_code="FINDER", display_name="业务员")
        LeadCompany.objects.filter(pk=self.company.pk).update(owner_employee=self.employee)
        grant(user, "outreach.view_leadcompany", "outreach.change_leadcompany")
        self.client = APIClient()
        self.client.force_login(user)

    def ready_hunter(self):
        finders.set_credentials(self.hunter, {"api_key": "hunter-secret"})
        self.hunter.is_enabled = True
        self.hunter.save()

    def test_credentials_encrypted_and_state(self):
        self.assertEqual(finders.finder_state(self.hunter)[0], "DISABLED")
        self.hunter.is_enabled = True
        self.assertEqual(finders.finder_state(self.hunter), ("NOT_READY", "还没填 API 密钥"))
        finders.set_credentials(self.hunter, {"api_key": "hunter-secret"})
        self.hunter.save()
        self.assertNotIn("hunter-secret", self.hunter.api_credentials)
        self.assertEqual(finders.credentials(self.hunter), {"api_key": "hunter-secret"})
        self.assertEqual(finders.finder_state(self.hunter)[0], "READY")
        # 空值不覆盖已存的
        finders.set_credentials(self.hunter, {"api_key": ""})
        self.assertEqual(finders.credentials(self.hunter), {"api_key": "hunter-secret"})

    def test_hunter_lookup_and_add(self):
        self.ready_hunter()
        response = self.client.post(f"{BASE}/companies/{self.company.pk}/find-contacts/", {}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        lookup_id = response.data["data"]["lookup"]["id"]
        http = FakeHttp({("GET", "/v2/domain-search"): (200, HUNTER_SEARCH)})
        self.assertTrue(finders.process_next(None, http=http))
        self.assertEqual(http.calls[0][2]["domain"], "reimo.com")
        self.assertEqual(http.calls[0][4]["X-API-KEY"], "hunter-secret")  # 密钥放请求头，不进网址
        self.assertNotIn("hunter-secret", http.calls[0][1])

        data = self.client.get(f"{BASE}/companies/{self.company.pk}/contact-lookup/").data["data"]
        people = data["lookup"]["people"]
        self.assertEqual(data["lookup"]["status"], "DONE")
        self.assertEqual([p["email"] for p in people], ["anna.schmidt@reimo.com", "info@reimo.com", "tom@reimo.com"])
        anna = people[0]
        self.assertEqual((anna["full_name"], anna["title"], anna["email_status"], anna["decision_maker"]),
                         ("Anna Schmidt", "Head of Purchasing", EmailStatus.VALID, True))
        self.assertEqual(ContactLookup.objects.get(pk=lookup_id).credits_used, 1)

        added = self.client.post(f"{BASE}/companies/{self.company.pk}/contact-lookup/{lookup_id}/add/",
                                 {"emails": ["anna.schmidt@reimo.com"]}, format="json")
        self.assertEqual(added.status_code, 200, added.data)
        self.assertEqual(added.data["data"]["added"], 1)
        contact = self.company.contacts.get()
        self.assertEqual((contact.full_name, contact.email_status, contact.is_decision_maker, contact.source_system),
                         ("Anna Schmidt", EmailStatus.VALID, True, "hunter"))
        self.assertIn("可信度 94", contact.email_check_detail)
        self.assertTrue(added.data["data"]["lookup"]["people"][0]["added"])
        again = self.client.post(f"{BASE}/companies/{self.company.pk}/contact-lookup/{lookup_id}/add/",
                                 {"emails": ["anna.schmidt@reimo.com"]}, format="json")
        self.assertEqual(again.data["data"]["added"], 0)

        # 30 天内再查：直接给上次结果，不新建
        reuse = self.client.post(f"{BASE}/companies/{self.company.pk}/find-contacts/", {}, format="json")
        self.assertEqual(reuse.data["data"]["lookup"]["id"], lookup_id)
        forced = self.client.post(f"{BASE}/companies/{self.company.pk}/find-contacts/", {"force": True}, format="json")
        self.assertNotEqual(forced.data["data"]["lookup"]["id"], lookup_id)

    def test_order_and_status_mapping(self):
        people, credits = finders.HunterFinder({"api_key": "k"}, http=FakeHttp({("GET", "domain-search"): (200, HUNTER_SEARCH)})).find("reimo.com")
        self.assertEqual([p.email for p in people], ["anna.schmidt@reimo.com", "info@reimo.com", "tom@reimo.com"])
        self.assertEqual(people[2].email_status, EmailStatus.RISKY)
        self.assertEqual(credits, 1)

    def test_invalid_key_pauses_channel(self):
        self.ready_hunter()
        lookup = finders.request_lookup(company=self.company, employee=self.employee)
        finders.run_lookup(lookup, http=FakeHttp({("GET", "domain-search"): (401, {"errors": [{"details": "No valid API key"}]})}))
        lookup.refresh_from_db()
        self.hunter.refresh_from_db()
        self.assertEqual(lookup.status, ContactLookupStatus.FAILED)
        self.assertIsNotNone(self.hunter.paused_at)
        self.assertEqual(finders.finder_state(self.hunter)[0], "PAUSED")
        with self.assertRaises(Exception):
            finders.request_lookup(company=self.company, employee=self.employee, force=True)

    def test_options_list_only_enabled_finders(self):
        finders.set_credentials(self.hunter, {"api_key": "k"})
        self.hunter.save()  # 填了密钥但没启用：不出现
        self.assertEqual(self.client.get(f"{BASE}/companies/options/").data["data"]["contact_finders"], [])
        self.ready_hunter()
        self.assertEqual(self.client.get(f"{BASE}/companies/options/").data["data"]["contact_finders"],
                         [{"code": "hunter", "name": "Hunter.io"}])

    def test_no_domain_or_no_finder(self):
        response = self.client.post(f"{BASE}/companies/{self.company.pk}/find-contacts/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Hunter.io", str(response.data))
        self.ready_hunter()
        bare = LeadCompany.objects.create(name="No Site", owner_employee=self.employee)
        self.assertIn("官网", str(self.client.post(f"{BASE}/companies/{bare.pk}/find-contacts/", {}, format="json").data))

    def test_snov_flow(self):
        finders.set_credentials(self.snov, {"client_id": "cid", "client_secret": "csecret"})
        polls = iter([(200, {"status": "in_progress"}), (200, {"status": "completed", "data": [
            {"first_name": "Lena", "last_name": "Kraus", "position": "Einkauf Leitung", "source_page": "https://x.de/team",
             "search_emails_start": "https://api.snov.io/v2/domain-search/prospects/search-emails/start/p1"},
            {"first_name": "Max", "last_name": "Ohne", "position": "Designer",
             "search_emails_start": "https://api.snov.io/v2/domain-search/prospects/search-emails/start/p2"},
        ]})])
        http = FakeHttp({
            ("POST", "/v1/oauth/access_token"): (200, {"access_token": "tok", "expires_in": 3600}),
            ("POST", "/prospects/start"): (200, {"meta": {"task_hash": "t1"}, "links": {"result": "https://api.snov.io/v2/domain-search/prospects/result/t1"}}),
            ("GET", "/prospects/result/t1"): lambda: next(polls),
            ("POST", "/search-emails/start/p1"): (200, {"links": {"result": "https://api.snov.io/v2/domain-search/prospects/search-emails/result/e1"}}),
            ("POST", "/search-emails/start/p2"): (200, {"links": {"result": "https://api.snov.io/v2/domain-search/prospects/search-emails/result/e2"}}),
            ("GET", "/search-emails/result/e1"): (200, {"status": "completed", "data": {"emails": [{"email": "lena@x.de", "smtp_status": "valid"}]}}),
            ("GET", "/search-emails/result/e2"): (200, {"status": "completed", "data": {"emails": []}}),
        })
        sleeps = []
        people, credits = finders.SnovFinder(finders.credentials(self.snov), http=http, sleep=sleeps.append).find("x.de")
        self.assertEqual([(p.full_name, p.email, p.email_status, p.decision_maker) for p in people],
                         [("Lena Kraus", "lena@x.de", EmailStatus.VALID, True)])
        self.assertEqual((credits, sleeps), (2, [2]))
        self.assertEqual(http.calls[1][4]["Authorization"], "Bearer tok")

    def test_channel_api_saves_credentials_without_echo(self):
        user = get_user_model().objects.create_user(username="finder_admin")
        Employee.objects.create(user=user, employee_code="FINDER_ADMIN", display_name="管理员")
        grant(user, "outreach.view_searchsettings", "outreach.change_searchsettings")
        client = APIClient()
        client.force_login(user)
        channel = next(c for c in client.get(f"{BASE}/search/").data["data"]["channels"] if c["code"] == "hunter")
        self.assertEqual((channel["credential_fields"], channel["has_credentials"]), (["api_key"], False))
        url = f"{BASE}/search/channels/{channel['id']}/"
        refused = client.patch(url, {"is_enabled": True}, format="json", HTTP_IF_MATCH=channel["version"])
        self.assertEqual(refused.status_code, 400)
        saved = client.patch(url, {"credentials": {"api_key": "hunter-secret"}}, format="json", HTTP_IF_MATCH=channel["version"])
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertNotIn("hunter-secret", str(saved.data))
        row = next(c for c in saved.data["data"]["channels"] if c["code"] == "hunter")
        self.assertEqual((row["has_credentials"], row["is_enabled"], row["state"]), (True, True, "READY"))
        account = FakeHttp({("GET", "/v2/account"): (200, {"data": {
            "plan_name": "Starter", "requests": {"searches": {"used": 3, "available": 500, "remaining": 497}}}})})
        ok, message = finders.test_finder(SearchChannel.objects.get(code="hunter"), http=account)
        self.assertTrue(ok)
        self.assertIn("497", message)


class DecisionMakerTests(SimpleTestCase):
    """采购岗位在各国的叫法（M8-T6，资料包 buyer-titles.md）。"""

    def test_every_title_in_the_list_counts(self):
        for language, titles in job_titles.LOCAL_TITLES.items():
            for title in titles:
                with self.subTest(language=language, title=title):
                    self.assertTrue(finders.is_decision_maker(title))
        for title in ("Senior Buyer", "Supply Chain Manager", "Import Manager", "Head of Purchasing", "Leiter Einkauf", "EINKÄUFERIN", "Einka\u0308ufer"):
            with self.subTest(title):
                self.assertTrue(finders.is_decision_maker(title))

    def test_other_jobs_do_not(self):
        for title in ("Vertriebsleiter", "Kundenbetreuer", "Responsable Marketing", "Directeur Commercial", "Jefe de Ventas", "Addetto Vendite",
                      "営業部長", "영업 매니저", "Gerente de Vendas", "Verkoopmanager", "Kierownik Sprzedaży", "Менеджер по продажам", "Export Manager"):
            with self.subTest(title):
                self.assertFalse(finders.is_decision_maker(title))


class DecisionMakerBackfillTests(TestCase):
    def test_existing_contacts_are_recognised(self):
        company = LeadCompany.objects.create(name="Demo")
        titles = {"Einkäufer": False, "Vertriebsleiter": False, "": False, "Vertrieb": True}
        for title, flag in titles.items():
            LeadContact.objects.create(company=company, full_name=title, title=title, is_decision_maker=flag)
        import_module("apps.outreach.migrations.0029_local_job_titles").mark_decision_makers(django_apps, None)
        marked = set(LeadContact.objects.filter(is_decision_maker=True).values_list("title", flat=True))
        self.assertEqual(marked, {"Einkäufer", "Vertrieb"})  # 原来就标着的不取消
