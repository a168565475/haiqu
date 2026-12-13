"""每人只看自己的：线索公司、搜索记录、搜索结果、找同类、生成开发信、业务助手、导入、每周简报；管理员看全部。"""
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.organizations.models import Employee
from apps.outreach import imports, search
from apps.outreach.models import (CandidateResult, LeadCompany, LeadContact, SearchCandidate, SearchChannel, SearchRun,
                                  SearchRunStatus)

from .test_api import grant
from .test_imports import xlsx

BASE = "/api/v1/outreach"
SALES = ("outreach.view_leadcompany", "outreach.add_leadcompany", "outreach.change_leadcompany", "outreach.view_sequence",
         "outreach.add_sequence", "outreach.view_searchsettings", "outreach.add_searchrun", "outreach.view_assistantthread",
         "outreach.add_assistantthread")


def person(name, *extra):
    user = get_user_model().objects.create_user(username=f"vis_{uuid4().hex[:6]}")
    grant(user, *SALES, *extra)
    return user, Employee.objects.create(user=user, employee_code=f"V{uuid4().hex[:6].upper()}", display_name=name)


@override_settings(OUTREACH_ENVIRONMENT="development")
class VisibilityTests(APITestCase):
    def setUp(self):
        self.a_user, self.a = person("谢欢")
        self.b_user, self.b = person("江红")
        self.boss_user, self.boss = person("管理员", "outreach.review_all_sequences")
        self.mine = LeadCompany.objects.create(name="Mine GmbH", website_url="https://mine.test", owner_employee=self.a)
        self.theirs = LeadCompany.objects.create(name="Theirs Ltd", website_url="https://theirs.test", owner_employee=self.b)
        self.nobody = LeadCompany.objects.create(name="Nobody SRL", website_url="https://nobody.test")
        self.their_contact = LeadContact.objects.create(company=self.theirs, email="anna@theirs.test")
        channel = SearchChannel.objects.get(code=search.OPENAI_WEB)
        self.my_run = SearchRun.objects.create(channel=channel, market="DE", product="tent", requested_by_employee=self.a,
                                               status=SearchRunStatus.DONE)
        SearchCandidate.objects.create(run=self.my_run, name="Mine GmbH", domain="mine.test", result=CandidateResult.CREATED,
                                       company=self.mine)
        SearchCandidate.objects.create(run=self.my_run, name="Theirs Ltd", domain="theirs.test",
                                       result=CandidateResult.DUPLICATE, company=self.theirs)
        self.their_run = SearchRun.objects.create(channel=channel, market="US", product="chair",
                                                  requested_by_employee=self.b, status=SearchRunStatus.DONE)

    def as_(self, user):
        self.client.force_authenticate(user)

    def names(self):
        response = self.client.get(f"{BASE}/companies/")
        self.assertEqual(response.status_code, 200)
        rows = response.data.get("results", response.data.get("data", response.data))
        return {row["name"] for row in rows}

    def test_companies_are_private(self):
        self.as_(self.a_user)
        self.assertEqual(self.names(), {"Mine GmbH"})
        self.assertEqual(self.client.get(f"{BASE}/companies/{self.theirs.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"{BASE}/companies/{self.nobody.pk}/").status_code, 404)
        self.as_(self.boss_user)
        self.assertEqual(self.names(), {"Mine GmbH", "Theirs Ltd", "Nobody SRL"})

    def test_bulk_and_generate_ignore_other_peoples_companies(self):
        self.as_(self.a_user)
        response = self.client.post(f"{BASE}/companies/bulk/", {"action": "assign", "ids": [str(self.theirs.pk)],
                                                                "owner_id": str(self.a.pk)}, format="json")
        self.assertEqual(response.data["count"], 0)
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.owner_employee, self.b)
        response = self.client.post(f"{BASE}/sequences/generate/", {"contact_id": str(self.their_contact.pk)}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_search_runs_and_results_are_private(self):
        self.as_(self.a_user)
        page = self.client.get(f"{BASE}/search/").data["data"]
        self.assertEqual([run["id"] for run in page["runs"]], [str(self.my_run.pk)])
        self.assertEqual(self.client.get(f"{BASE}/search/runs/{self.their_run.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"{BASE}/search/runs/{self.their_run.pk}/download/").status_code, 404)
        rows = {row["name"]: row for row in self.client.get(f"{BASE}/search/runs/{self.my_run.pk}/").data["data"]["candidates"]}
        self.assertEqual(str(rows["Mine GmbH"]["company_id"]), str(self.mine.pk))
        self.assertEqual((rows["Theirs Ltd"]["company_id"], rows["Theirs Ltd"]["result_label"]), (None, "已有，归其他人负责"))
        self.assertEqual(self.client.get(f"{BASE}/search/runs/{self.my_run.pk}/download/").status_code, 200)
        response = self.client.post(f"{BASE}/search/lookalike/", {"seed_ids": [str(self.theirs.pk)]}, format="json")
        self.assertEqual(response.status_code, 404)
        self.as_(self.boss_user)
        self.assertEqual(len(self.client.get(f"{BASE}/search/").data["data"]["runs"]), 2)
        rows = {row["name"]: row for row in self.client.get(f"{BASE}/search/runs/{self.my_run.pk}/").data["data"]["candidates"]}
        self.assertEqual(str(rows["Theirs Ltd"]["company_id"]), str(self.theirs.pk))

    def test_assistant_cannot_read_other_peoples_company(self):
        self.as_(self.a_user)
        response = self.client.post(f"{BASE}/assistant/", {"question": "hi", "company_id": str(self.theirs.pk)}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_weekly_report_only_for_admins(self):
        self.as_(self.a_user)
        self.assertEqual(self.client.get(f"{BASE}/weekly-reports/").status_code, 403)
        self.as_(self.boss_user)
        self.assertEqual(self.client.get(f"{BASE}/weekly-reports/").status_code, 200)

    def test_import_skips_other_peoples_companies(self):
        rows = [["Theirs Ltd", "https://theirs.test", "new@theirs.test"],
                ["Mine GmbH", "mine.test", "new@mine.test"], ["Fresh AG", "fresh.test", "x@fresh.test"]]
        batch = imports.create_batch(file_name="list.xlsx", data=xlsx(rows, headers=["Company", "Website", "Email"]),
                                     actor_employee=self.a, owner_employee=self.a)
        groups = {g["company_name"]: g for g in batch.analysis["groups"]}
        self.assertEqual((groups["Theirs Ltd"]["match_kind"], groups["Theirs Ltd"]["match_company_name"],
                          groups["Theirs Ltd"]["decision"]), ("TAKEN", "", "SKIP"))
        self.assertEqual(groups["Mine GmbH"]["match_kind"], "DOMAIN")
        imports.confirm_batch(batch=batch)
        self.assertFalse(LeadContact.objects.filter(email="new@theirs.test").exists())
        self.assertTrue(LeadContact.objects.filter(email="new@mine.test").exists())
        self.assertEqual(LeadCompany.objects.get(name="Fresh AG").owner_employee, self.a)
