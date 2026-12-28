"""获客换成 DeepSeek（M11，D43、D47）：写信的、上网搜的各选一家，它写的、翻的带提醒；默认什么都不变，换回去就没有提醒。模型都是假的。"""
import json
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.ai_gateway import registry, writing
from apps.ai_gateway import services as ai
from apps.ai_gateway.llm.base import LLMError, LLMFile, LLMRequest
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.ai_gateway.models import AIModule, AISettings, LLMCallLog, LLMProvider
from apps.ai_gateway.tests.test_deepseek import OPEN, USAGE, Wire, chunk
from apps.assistant.models import AssistantSettings
from apps.mailer.models import InboundCategory, InboundMessage
from apps.outreach import generation_queue, replies, search, sequences, super_letters
from apps.outreach.models import InboundLink, LeadCompany, LeadContact, PainList, SearchChannel, Sequence

from .test_api import grant
from .test_generation import RESEARCH, fill
from .test_sequences import BASE, translate
from .test_super_letters import DEV, World, german, super_llm

def ask(task):
    return LLMRequest(task=task, system="s", user="u", schema={"type": "object"}, prompt_version="v")


class Two:
    """两家各一个假模型，看每样活去了哪一家。"""

    def use_two(self):
        self.openai, self.deepseek = FakeLLMClient(), FakeLLMClient()
        for target, client in (("_usual_client", lambda: self.openai), ("FailoverClient", lambda config: self.deepseek)):
            patcher = patch.object(registry, target, client)
            patcher.start()
            self.addCleanup(patcher.stop)

    def switch(self, to="deepseek", search="openai"):
        AISettings.load()
        AISettings.objects.update(write_provider=to, search_provider=search, classify_replies=True)


class RouteTests(Two, TestCase):
    def setUp(self):
        self.use_two()
        for client in (self.openai, self.deepseek):
            client.responses = {"outreach.fill": {}, "outreach.reply_draft": {}, "outreach.verify": {}, "outreach.search": {}, "outreach.assistant": {}}

    def went(self, task, **more):
        before = len(self.openai.calls)
        registry.get_llm_client().complete_json(replace(ask(task), **more))
        return "openai" if len(self.openai.calls) > before else "deepseek"

    def test_nothing_changes_by_default(self):
        self.assertIs(registry.get_llm_client(), self.openai)
        self.assertEqual([writing.caution(name) for name in writing.CAUTIONS], ["", "", "", ""])

    def test_all_but_the_web_goes_to_deepseek(self):
        self.switch()
        self.assertEqual({self.went(task) for task in ("outreach.fill", "outreach.reply_draft", "outreach.verify", "outreach.assistant")}, {"deepseek"})
        registry.get_llm_client().search_json(ask("outreach.search"), None)
        self.assertEqual(self.openai.calls[-1].task, "outreach.search")
        self.assertEqual(self.went("outreach.assistant", files=(LLMFile("a.pdf", "application/pdf", b"x"),)), "openai")  # 它看不了 PDF 和图片
        self.switch("openai")
        self.assertIs(registry.get_llm_client(), self.openai)

    def test_searching_is_chosen_apart_from_writing(self):
        self.switch("openai", search="deepseek")
        registry.get_llm_client().search_json(ask("outreach.search"), None)
        self.assertEqual(([call.task for call in self.deepseek.calls], self.went("outreach.fill")), (["outreach.search"], "openai"))  # 只换搜的，写信照旧
        self.switch("deepseek", search="deepseek")
        with patch.object(registry, "_usual_client", side_effect=LLMError("NOT_CONFIGURED")):  # 两样都换了，没有 OpenAI 的 Key 也行
            registry.get_llm_client().search_json(ask("outreach.search"), None)
            self.assertEqual(self.went("outreach.fill"), "deepseek")

    def test_search_says_why_it_needs_openai(self):
        self.switch()
        for code, text in (("NOT_CONFIGURED", "还没有可用的 API Key"), ("QUOTA_EXCEEDED", "OpenAI 额度已用完")):
            with self.subTest(code), patch.object(registry, "_usual_client", side_effect=LLMError(code, text)), self.assertRaises(LLMError) as caught:
                registry.get_llm_client().search_json(ask("outreach.search"), None)
            self.assertEqual((caught.exception.code, str(caught.exception)), (code, f"上网搜现在用的是 OpenAI，可以在「AI 模型」里换成 DeepSeek。{text}"))
        with patch.object(registry, "_usual_client", side_effect=LLMError("NOT_CONFIGURED")):
            self.assertEqual(self.went("outreach.fill"), "deepseek")  # OpenAI 没有 Key 不耽误写信


@override_settings(**DEV)
class PagesTests(Two, World, APITestCase):
    """业务员审核、发送之前看得见提醒；提醒跟着那一份走，不是跟着现在的设置。"""

    def setUp(self):
        self.make_super()
        self.use_two()
        for client in (self.openai, self.deepseek):
            client.responses = {**super_llm().responses, "outreach.research": RESEARCH, "outreach.fill": fill(refs=("E2",)), "outreach.translate_template": translate,
                                "outreach.letter_check": {"problems": [], "summary_zh": "没问题"}, "outreach.translate_sequence": german,
                                "outreach.classify_reply": {"label": "QUESTION", "summary_zh": "要目录"},
                                "outreach.reply_draft": {"subject": "Re: chairs", "body": "Hi Anna,\n\nThanks.", "check_zh": ["补目录链接"]}}
        grant(self.user, "outreach.view_sequence", "outreach.change_sequence", "outreach.view_inboundlink", "outreach.change_inboundlink", "outreach.review_all_sequences")
        self.client = APIClient()
        self.client.force_login(self.user)

    def german_contact(self):
        LeadCompany.objects.filter(pk=self.company.pk).update(country_code="DE")
        self.contact = LeadContact.objects.select_related("company").get(pk=self.contact.pk)

    def act(self, sequence, action):
        url = f"{BASE}/sequences/{sequence.pk}/"
        return self.client.post(f"{url}{action}/", {}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"]).data["data"]

    def test_letters_and_their_translation(self):
        self.switch()
        self.german_contact()
        generation_queue.request_generation(contacts=[self.contact], employee=self.employee, first=True)
        with patch("apps.outreach.generation_queue.finders.check_before_writing"), patch("apps.outreach.generation_queue.online_research.should_run", return_value=False):
            generation_queue.process_next(uuid4())
        sequence = Sequence.objects.get(contact=self.contact)
        self.assertEqual((sequence.drafts.count(), sequence.local_language, sequence.generation["ai_check"]["summary_zh"]), (5, "de", "没问题"))
        self.assertEqual(self.openai.calls, [])
        self.assertEqual(sequence.generation["cautions"], {"TRANSLATE": writing.CAUTIONS["TRANSLATE"]})  # 五封填空是稳的，不提醒
        self.switch("openai")
        letter = sequences.edit_letter(sequence=sequence, step_number=2, subject="New subject", body=sequence.drafts.get(step_number=2).body)
        self.assertTrue(letter.generation["cautions"]["TRANSLATE"])  # 别的几封还是 DeepSeek 翻的
        self.assertEqual(self.act(sequence, "retranslate")["generation"]["cautions"], {"TRANSLATE": ""})  # 整组换 OpenAI 重翻，就不用提醒了

    def test_english_letters_need_no_reminder(self):
        self.switch()
        sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee)
        self.assertEqual([line for line in sequence.generation["cautions"].values() if line], [])

    def test_super_letters(self):
        self.switch()
        PainList.objects.create(company=self.company, status="DONE", items=super_letters.find_pains(self.company, registry.get_llm_client()))
        self.company = LeadCompany.objects.get(pk=self.company.pk)
        options = super_letters.clean_options({"pain": 0, "product": "XY-118D"}, self.company)
        sequence = super_letters.generate(contact=self.contact, options=options, actor_employee=self.employee)
        self.assertEqual(self.act(sequence, "ai-check")["generation"]["cautions"]["SUPER"], writing.CAUTIONS["SUPER"])
        self.switch("openai")
        self.assertEqual(self.act(sequence, "regenerate")["generation"]["cautions"]["SUPER"], "")  # 换个写法用的是 OpenAI

    def test_reply_drafts(self):
        self.switch()
        inbound = InboundMessage.objects.create(mailbox=self.mailbox, message_id=f"<{uuid4().hex}@x>", from_address=self.contact.email, subject="Re: chairs",
                                                text_body="Please send your catalogue.", received_at=timezone.now(), category=InboundCategory.REPLY,
                                                counterpart_email=self.contact.email_normalized)
        replies.on_inbound_received(inbound_id=inbound.pk)
        link = InboundLink.objects.get(inbound=inbound)
        self.assertEqual((link.ai_label, link.reply_check_zh), ("QUESTION", [writing.CAUTIONS["REPLY_DRAFT"], "补目录链接"]))  # 页面上“发送前请核对”的第一条
        self.switch("openai")
        self.client.post(f"{BASE}/inbound/{link.pk}/draft-reply/")
        link.refresh_from_db()
        self.assertEqual(link.reply_check_zh, ["补目录链接"])


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[Fernet.generate_key().decode()], OUTREACH_OPENAI_API_KEY="", OUTREACH_LLM_PROVIDER="openai")
class SettingsTests(World, APITestCase):
    url = "/api/v1/outreach/ai-settings/"

    def setUp(self):
        self.make_world()
        grant(self.user, "ai_gateway.view_aisettings", "ai_gateway.change_aisettings")
        self.client = APIClient()
        self.client.force_login(self.user)

    def page(self):
        return self.client.get(self.url).data["data"]

    def save(self, **data):
        return self.client.patch(f"{self.url}settings/", data, format="json", HTTP_IF_MATCH=self.client.get(self.url)["ETag"])

    def test_needs_its_own_key_first(self):
        self.assertEqual(self.page()["settings"]["write_provider"], "openai")
        ai.create_key(name="智能体的", api_key="sk-assistant-" + "a" * 24, module=AIModule.ASSISTANT, provider=LLMProvider.DEEPSEEK)  # 智能体的不算
        refused = self.save(write_provider="deepseek")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("获客还没有 DeepSeek 的 Key", refused.content.decode())
        self.client.post(f"{self.url}keys/", {"name": "写信", "api_key": "sk-writing-" + "b" * 24, "provider": "deepseek"}, format="json")
        self.assertEqual(self.save(write_provider="deepseek").data["data"]["settings"]["write_provider"], "deepseek")
        config = writing.config()
        self.assertEqual(([choice.key.name for choice in config.keys], config.model, config.reasoning_effort), (["写信"], "deepseek-flash", "low"))  # 默认就是考过的型号和强度
        self.assertEqual(ai.current_config().keys, [])  # 不会拿它去连 OpenAI
        self.assertEqual(self.save(reasoning_effort="low").data["data"]["settings"]["write_provider"], "deepseek")  # 改别的不冲掉

    def test_searching_on_deepseek(self):
        channel = search.search_channel()
        SearchChannel.objects.filter(pk=channel.pk).update(is_enabled=True, paused_at=timezone.now(), pause_reason="OpenAI 额度已用完")
        self.assertEqual(self.page()["settings"]["search_provider"], "openai")
        refused = self.save(search_provider="deepseek")
        self.assertIn("获客还没有 DeepSeek 的 Key", refused.content.decode())
        self.assertEqual(search.channel_state(search.search_channel())[0], "PAUSED")
        key = ai.create_key(name="写信", api_key="sk-writing-" + "b" * 24, provider=LLMProvider.DEEPSEEK)
        saved = self.save(search_provider="deepseek", write_model="deepseek-v4-pro").data["data"]["settings"]
        self.assertEqual((saved["search_provider"], saved["write_provider"]), ("deepseek", "openai"))
        channel = search.search_channel()
        self.assertEqual((search.channel_state(channel)[0], search.channel_title(channel)), ("READY", "DeepSeek 联网搜索"))  # 上一家没余额的停用跟着解除
        self.assertEqual(writing.search_config().model, "deepseek-flash")  # 写信选了 V4 Pro，搜的还是 Flash
        self.save(write_effort="max")
        self.assertEqual(writing.search_config().reasoning_effort, "low")  # 写信调高了，搜的不跟着变慢变贵
        SearchChannel.objects.filter(pk=channel.pk).update(paused_at=timezone.now())
        self.save(classify_replies=False)
        self.assertEqual(search.channel_state(search.search_channel())[0], "PAUSED")  # 没换家，不替人解除
        SearchChannel.objects.filter(pk=channel.pk).update(paused_at=None)
        ai.update_key(key=key, data={"is_active": False})
        self.assertEqual(search.channel_state(search.search_channel()), ("NOT_READY", "「AI 模型」里获客还没有 DeepSeek 的 Key"))

    def test_the_model_and_effort_can_be_chosen(self):
        page = self.page()
        self.assertEqual((page["settings"]["write_model"], page["settings"]["write_effort"]), ("deepseek-flash", "low"))
        self.assertEqual(([row["id"] for row in page["deepseek_models"]], page["deepseek_efforts"]), (list(ai.DEEPSEEK_MODELS), ai.DEEPSEEK_EFFORTS))
        ai.create_key(name="写信", api_key="sk-writing-" + "b" * 24, provider=LLMProvider.DEEPSEEK)
        saved = self.save(write_provider="deepseek", write_model="deepseek-v4-pro", write_effort="high").data["data"]["settings"]
        self.assertEqual((saved["write_provider"], saved["write_model"], saved["write_effort"]), ("deepseek", "deepseek-v4-pro", "high"))
        config = writing.config()
        with patch("apps.ai_gateway.services.deepseek_is_peak", return_value=True):
            flash, pro = (ai.deepseek_config(AIModule.OUTREACH, model, "low").output_price_per_m for model in ai.DEEPSEEK_MODELS)
            self.assertEqual((config.model, config.reasoning_effort, writing.config().output_price_per_m), ("deepseek-v4-pro", "high", pro))  # 花费跟着型号算
        self.assertGreater(pro, flash)
        self.assertEqual(AssistantSettings.load().deepseek_model, "deepseek-flash")  # 智能体的不跟着变
        self.assertEqual(self.save(classify_replies=True).data["data"]["settings"]["write_model"], "deepseek-v4-pro")  # 改别的不冲掉
        for wrong in ({"write_model": "gpt-6.2-sol"}, {"write_effort": "medium"}):
            with self.subTest(wrong):
                self.assertEqual(self.save(**wrong).status_code, 400)
        AISettings.objects.update(write_model="deepseek-gone")
        self.assertEqual(writing.config().model, "deepseek-flash")  # 型号停用了也还能写

    def test_the_chosen_model_does_the_writing(self):
        ai.create_key(name="写信", api_key="sk-writing-" + "b" * 24, provider=LLMProvider.DEEPSEEK)
        self.save(write_provider="deepseek", write_model="deepseek-v4-pro", write_effort="high")
        wire = Wire({"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}], "usage": USAGE, "model": "deepseek-v4-pro"})
        with patch(OPEN, wire):
            registry.get_llm_client().complete_json(ask("outreach.fill"))
        sent = json.loads(wire.requests[0].data)
        self.assertEqual((sent["model"], sent["reasoning_effort"]), ("deepseek-v4-pro", "high"))
        log = LLMCallLog.objects.get()
        self.assertEqual((log.provider, log.model), ("deepseek", "deepseek-v4-pro"))

    def test_testing_and_balance_go_to_deepseek(self):
        key = ai.create_key(name="写信", api_key="sk-writing-" + "b" * 24, provider=LLMProvider.DEEPSEEK)
        balance = {"balance_infos": [{"currency": "CNY", "total_balance": "88.80"}]}
        wire = Wire({"data": [{"id": "deepseek-flash"}]}, [chunk(content="Hello."), chunk("stop", USAGE)], balance, balance)
        with patch(OPEN, wire):
            result = self.client.post(f"{self.url}test/", {"key_id": str(key.pk)}, format="json").data["data"]
            balance = self.client.get(f"{self.url}keys/{key.pk}/balance/").data["data"]
        self.assertEqual((result["ok"], result["model"], result["balance"], balance), (True, "deepseek-flash", "¥88.80", {"balance": "¥88.80"}))
        self.assertTrue(all(request.full_url.startswith("https://api.deepseek.com") for request in wire.requests))
