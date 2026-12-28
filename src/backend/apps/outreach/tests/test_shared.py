"""页面和智能体共用的两个函数。先钉住页面接口原来的返回，抽出来以后一字不能变。"""
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.mailer.models import Suppression
from apps.outreach.models import (
    LeadCompany, LeadContact, LeadGrade, SearchChannel, SearchRun, SearchSettings, Sequence, TemplateSet, VerifyStatus,
)

from .test_api import grant
from .test_sequences import BASE, Fixture


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"])
class BulkWriteTests(Fixture, APITestCase):
    def setUp(self):
        self.make_world()
        grant(self.user, "outreach.view_leadcompany", "outreach.add_sequence", "outreach.change_leadcompany")
        self.client.force_login(self.user)

    def lead(self, name, email="", **values):
        company = LeadCompany.objects.create(name=name, website_url=f"https://{name.lower()}.example", country_code="DE", owner_employee=values.pop("owner", self.employee), **values)
        if email:
            LeadContact.objects.create(company=company, full_name=name, email=email)
        return company

    def write(self, *companies):
        return self.client.post(f"{BASE}/companies/bulk/", {"ids": [str(c.pk) for c in companies], "action": "generate"}, format="json")

    def test_every_reason_is_told(self):
        """一次选了各种情况的：每种各说几家，数和话都不变。"""
        waiting = self.lead("Waiting", "a@waiting.example")
        LeadContact.objects.filter(company=waiting).update(generate_status=VerifyStatus.PENDING)
        writing = self.lead("Writing", "a@writing.example")
        Sequence.objects.create(contact=writing.contacts.get(), owner_employee=self.employee, to_email="a@writing.example", status="PENDING_REVIEW")
        stopped = self.lead("Stopped", "a@stopped.example")
        Suppression.objects.create(email="a@stopped.example", reason="UNSUBSCRIBE")
        out, empty = self.lead("Out", "a@out.example", grade=LeadGrade.EXCLUDE), self.lead("Empty")
        theirs = self.lead("Theirs", "a@theirs.example", owner=None)
        response = self.write(self.company, waiting, writing, stopped, out, empty, theirs)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(dict(response.data), {
            "action": "generate", "count": 1, "skipped": 3,
            "message": "已排队生成 1 组开发信，生成后在「开发信审核」里审核。2 家已经生成过或正在生成，没有再生成。1 家没有邮箱，先补联系人邮箱。"
                       "2 家的邮箱这次不能发（退订、已有进行中的开发信、排除级或不合适）。"})
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.generate_status, self.contact.generate_requested_by, self.contact.generate_first, self.contact.generate_options),
                         ("PENDING", self.employee, False, {}))

    def test_nothing_to_write(self):
        response = self.write(self.lead("Empty"))
        self.assertEqual(dict(response.data), {"action": "generate", "count": 0, "skipped": 0, "message": "已排队生成 0 组开发信。1 家没有邮箱，先补联系人邮箱。"})

    def test_no_template_and_no_right(self):
        TemplateSet.objects.update(is_active=False)
        response = self.write(self.company)
        self.assertEqual(response.status_code, 400)
        self.assertIn("还没有启用的开发信模板", str(response.data))
        self.user.user_permissions.remove(*self.user.user_permissions.filter(codename="add_sequence"))
        self.client.force_login(type(self.user).objects.get(pk=self.user.pk))
        response = self.write(self.company)
        self.assertEqual((response.status_code, "没有生成开发信的权限" in str(response.data)), (403, True))


@override_settings(OUTREACH_ENVIRONMENT="development")
class GuidedLimitTests(Fixture, APITestCase):
    def setUp(self):
        self.make_world()
        grant(self.user, "outreach.view_searchrun", "outreach.add_searchrun")
        self.client.force_login(self.user)
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        SearchSettings.objects.filter(pk=SearchSettings.load().pk).update(companies_per_search=2, max_markets_per_search=5)
        state = patch("apps.outreach.search.channel_state", return_value=("READY", ""))
        state.start()
        self.addCleanup(state.stop)

    def search(self, count):
        return self.client.post(f"{BASE}/search/guided/", {"markets": ["RU"], "products": ["folding chair"], "directions": ["IMPORT"], "count": count}, format="json")

    def test_what_is_waiting_counts_too(self):
        self.assertEqual(self.search(60).status_code, 201)
        response = self.search(24)
        self.assertEqual(response.status_code, 400)
        self.assertIn("这条指令要搜 12 次，加上排队的 30 次超过 40 次。少选几个国家或方向，或等搜完再加。", str(response.data))
        self.assertEqual(SearchRun.objects.count(), 30)  # 超过的整批退回
        self.assertEqual(self.search(20).status_code, 201)
        self.assertEqual(SearchRun.objects.count(), 40)
