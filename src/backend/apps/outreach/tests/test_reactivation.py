"""业务助手「激活沉睡客户」（M10-T5）：点选组成指令、两个提醒由程序算、两条消息加海报。"""
from datetime import date
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.organizations.models import Employee
from apps.outreach.assistant import reactivation, service
from apps.outreach.models import AssistantMessage, LeadCompany, SearchSettings

from .super_kb import SuperKB
from .test_api import grant

BASE = "/api/v1/outreach"
DETAILS = {"last_product": "折叠椅", "last_month": "2025-03", "last_price": "9.80", "now_price": "", "reason": "MOQ", "change": "现在 500 个起订",
           "product": "XY-118D", "hook": "LOW_MOQ", "channel": "EMAIL", "note": ""}
ANSWER = {"conclusion": "值得激活", "evidence": [], "missing": [], "next_actions": ["今天发第 1 条"], "draft": "Subject: Your folding chairs\n\nHi Tom,", "draft_language": "en",
          "stage": "", "explanation": "先提上次的折叠椅", "second_draft": "Following up on your chairs.",
          "poster": {"kicker": "For your camping range", "headline": ["Minimum order", "too high?"], "sub": "Padded folding armchair, double-layer 600D seat"}}


class ReactivationTests(SuperKB, TestCase):
    def setUp(self):
        self.use_kb()
        self.user = get_user_model().objects.create_user(username="reactivate")
        self.employee = Employee.objects.create(user=self.user, employee_code="REACT", display_name="业务甲")
        grant(self.user, "outreach.view_assistantthread", "outreach.add_assistantthread", "outreach.view_leadcompany", "outreach.review_all_sequences")
        self.company = LeadCompany.objects.create(name="Old Friend Ltd", website_url="https://oldfriend.example", country_code="GB", owner_employee=self.employee)
        self.client = APIClient()
        self.client.force_login(self.user)

    def ask(self, **changes):
        return self.client.post(f"{BASE}/assistant/", {"scenario": "reactivate", "company_id": str(self.company.pk), "details": {**DETAILS, **changes}}, format="json")

    def answer(self, **changes):
        llm = FakeLLMClient({"outreach.assistant": {**ANSWER, **changes}})
        service.process_next(uuid4(), llm=llm)
        return AssistantMessage.objects.get(), llm.calls[-1]

    def test_choices_become_an_instruction_and_an_answer_with_a_poster(self):
        response = self.ask()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["data"]["messages"][0]["question"],
                         "激活 Old Friend Ltd。上次买 折叠椅，时间 2025-03，成交价 9.80。停下来的原因：起订量太高。现在的变化：现在 500 个起订。"
                         "这次推夹棉扶手露营椅 XY-118D，拿低起订量吸引他，发邮件。")
        message, request = self.answer()
        for expected in ("钢管 Ø19×1 mm", "from 500 pcs per item", "不写「冒昧打扰」"):
            self.assertIn(expected, request.user)
        self.assertEqual((message.result["second_draft"], message.result["warnings"]), ("Following up on your chairs.", []))
        self.assertEqual(message.result["poster"]["texts"]["big"], "500 pcs")
        url = f"{BASE}/assistant/{message.thread_id}/messages/{message.pk}/poster/"
        self.assertEqual(self.client.get(url)["Content-Type"], "image/jpeg")
        self.assertIn("attachment", self.client.get(url, {"shape": "tall", "download": "1"})["Content-Disposition"])
        other = get_user_model().objects.create_user(username="other_reactivate")
        Employee.objects.create(user=other, employee_code="REACT2", display_name="业务乙")
        grant(other, "outreach.view_assistantthread")
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_program_warns_about_price_and_recent_orders(self):
        today = date(2026, 12, 24)
        self.assertEqual(reactivation.warnings(DETAILS, today), [])
        lower = reactivation.warnings({**DETAILS, "now_price": "9.20"}, today)
        self.assertIn("这次的价格（9.20）比上次成交价（9.80）低", lower[0])
        self.assertIn("5 个月前还下过单", reactivation.warnings({**DETAILS, "last_month": "2026-07"}, today)[0])

    def test_bad_words_are_reported_and_a_bad_poster_is_not_drawn(self):
        self.ask()
        message, _ = self.answer(draft="Now only $8, delivery within 10 days", poster={**ANSWER["poster"], "headline": ["This headline is much too long", "x"]})
        self.assertIsNone(message.result["poster"])
        text = " ".join(message.result["warnings"])
        for expected in ("提到了金额", "承诺了时间", "海报没出图"):
            self.assertIn(expected, text)

    def test_wrong_or_missing_choices(self):
        response = self.ask(last_month="去年", product="XY-1", reason="", last_price="九块八")
        self.assertEqual(response.status_code, 400)
        for name in ("last_month", "product", "reason", "last_price"):
            self.assertIn(name, str(response.data))
        SearchSettings.load()
        SearchSettings.objects.update(active_customers=["oldfriend.example"])
        with self.assertRaisesMessage(ValidationError, "在合作客户"):
            reactivation.clean(DETAILS, self.company)

    def test_follow_up_question_is_a_normal_one(self):
        self.ask()
        message, _ = self.answer()
        response = self.client.post(f"{BASE}/assistant/{message.thread_id}/follow_up/", {"question": "他回了说太贵"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(AssistantMessage.objects.order_by("created_at").last().details, {})

    def test_other_scenarios_ignore_details(self):
        self.client.post(f"{BASE}/assistant/", {"scenario": "followup", "question": "怎么跟进", "details": DETAILS}, format="json")
        self.assertEqual((AssistantMessage.objects.get().question, AssistantMessage.objects.get().details), ("怎么跟进", {}))
