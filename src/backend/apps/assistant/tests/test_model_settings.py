import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import override_settings
from django.utils import timezone

from apps.ai_gateway import services as ai
from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import ChatRequest
from apps.ai_gateway.models import AIKey, AIModule, AISettings, LLMCallLog
from apps.ai_gateway.registry import get_chat_client
from apps.assistant.models import AssistantSettings
from apps.assistant.services import model_config
from apps.audit.models import AuditLog

from .test_api import BASE, ApiCase, allow

URL, OUTREACH = BASE + "model-settings/", "/api/v1/outreach/ai-settings/"
OWN, THEIRS = "sk-own-" + "a" * 24, "sk-theirs-" + "b" * 24


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[Fernet.generate_key().decode()], OUTREACH_OPENAI_API_KEY="", OUTREACH_LLM_PROVIDER="openai")
class ModelSettingsCase(ApiCase):
    def setUp(self):
        super().setUp()
        AIKey.objects.all().delete()  # 在开发库里快跑时，库里可能已经有 Key 和用量
        LLMCallLog.objects.all().delete()
        AISettings.load()
        AISettings.objects.update(provider="openai", openai_model="gpt-6.3-astra", openai_base_url="https://proxy.example.com/v1", reasoning_effort="high")
        self.theirs = ai.create_key(name="获客", api_key=THEIRS)

    def page(self, client=None):
        response = (client or self.boss).get(URL)
        self.assertEqual(response.status_code, 200, response.data)
        self.etag = response["ETag"]
        return response.data["data"]

    def change(self, **data):
        self.page()
        return self.boss.patch(URL + "settings/", data, format="json", HTTP_IF_MATCH=self.etag)

    def add_key(self, name="智能体", api_key=OWN):
        response = self.boss.post(URL + "keys/", {"name": name, "api_key": api_key}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return AIKey.objects.get(module=AIModule.ASSISTANT, name=name)

    def used(self):
        config = model_config(AssistantSettings.load())
        return [choice.secret for choice in config.keys], config.base_url


class ConnectionTests(ModelSettingsCase):
    def test_nothing_changes_until_it_is_set_apart(self):
        """上线当天：沿用获客的 Key 和地址，型号和推理强度还是智能体自己的。"""
        page = self.page()["settings"]
        self.assertEqual((page["own_connection"], page["openai_model"], page["reasoning_effort"]), (False, "gpt-6.2-sol", "low"))
        config = model_config(AssistantSettings.load())
        self.assertEqual((config.provider, config.model, config.reasoning_effort), ("openai", "gpt-6.2-sol", "low"))
        self.assertEqual(self.used(), ([THEIRS], "https://proxy.example.com/v1"))
        self.add_key()  # 加了 Key 但没换过去，也不变
        self.assertEqual(self.used(), ([THEIRS], "https://proxy.example.com/v1"))

    def test_set_apart_uses_only_its_own(self):
        self.assertIn("还没有自己的 OpenAI Key", str(self.change(own_connection=True).data))
        key = self.add_key()
        self.assertEqual(self.change(own_connection=True).status_code, 200)
        self.assertEqual(self.used(), ([OWN], ai.DEFAULT_OPENAI_BASE_URL))
        self.assertEqual([choice.secret for choice in ai.current_config().keys], [THEIRS])  # 获客照旧
        self.assertEqual(self.change(openai_base_url="https://own.example.com/v1").status_code, 200)
        self.assertEqual(self.used(), ([OWN], "https://own.example.com/v1"))

        version = self.page()["keys"][0]["version"]
        path, last = f"{URL}keys/{key.pk}/", {"HTTP_IF_MATCH": version}
        for response in (self.boss.patch(path, {"is_active": False}, format="json", **last), self.boss.delete(path, **last)):
            self.assertEqual(response.status_code, 400)
            self.assertIn("最后一个在用的 Key", str(response.data))
        self.assertEqual(self.boss.patch(path, {"name": "改名可以"}, format="json", **last).status_code, 200)
        AIKey.objects.filter(pk=key.pk).update(is_active=False)
        for env in ("", "sk-env-" + "c" * 24):  # 自己的都停了：直接停，不去用获客的，也不用环境变量里的
            with override_settings(OUTREACH_OPENAI_API_KEY=env), self.assertRaisesMessage(LLMError, "还没有可用的 API Key"):
                get_chat_client(config=model_config(AssistantSettings.load()))
        self.assertEqual(self.change(own_connection=False).status_code, 200)
        self.assertEqual(self.used(), ([THEIRS], "https://proxy.example.com/v1"))
        self.assertTrue(AIKey.objects.filter(pk=key.pk).exists())  # 换回去，自己的 Key 留着

    def test_running_out_never_moves_on_to_the_others_key(self):
        self.add_key("一")
        self.add_key("二", OWN + "2")
        self.change(own_connection=True)
        tried = []

        with patch("apps.ai_gateway.registry.OpenAIClient") as openai:
            openai.side_effect = lambda **options: tried.append(options["api_key"]) or _Broken()
            with self.assertRaises(LLMError):
                get_chat_client(config=model_config(AssistantSettings.load())).chat(ChatRequest(task="assistant.chat", system="", messages=()))
        self.assertEqual(tried, [OWN, OWN + "2"])
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.last_error_code, "")

    def test_bad_values(self):
        for data in ({"openai_model": "别的"}, {"openai_base_url": "http://plain.example.com"}, {"reasoning_effort": "很高"}, {}):
            with self.subTest(data=data):
                self.assertEqual(self.change(**data).status_code, 400)
        self.page()
        self.assertEqual(self.change(reasoning_effort="medium").status_code, 200)
        stale = self.boss.patch(URL + "settings/", {"reasoning_effort": "low"}, format="json", HTTP_IF_MATCH=self.etag)
        self.assertIn(stale.status_code, (409, 412))  # 别人刚改过


class _Broken:
    model_name = "x"

    def chat(self, request, on_text=None):
        raise LLMError("QUOTA_EXCEEDED", "额度用完")


class DeepSeekTests(ModelSettingsCase):
    """两家的设置各存各的，来回换不用重填。"""

    DEEP = "sk-deep-" + "d" * 24

    def add_deep_key(self, name="深"):
        response = self.boss.post(URL + "keys/", {"name": name, "api_key": self.DEEP, "provider": "deepseek"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return AIKey.objects.get(name=name)

    def test_there_and_back_again(self):
        self.add_key()
        self.change(own_connection=True, openai_model="gpt-6.2-astra", reasoning_effort="high", openai_base_url="https://own.example.com/v1")
        before = model_config(AssistantSettings.load())
        self.assertIn("还没有 DeepSeek 的 Key", str(self.change(provider="deepseek").data))
        self.assertEqual(AssistantSettings.load().provider, "openai")
        self.add_deep_key()
        self.assertEqual(model_config(AssistantSettings.load()), before)  # 只加了 Key，还没换
        self.assertEqual(self.change(provider="deepseek", deepseek_model="deepseek-v4-pro", deepseek_effort="max").status_code, 200)
        config = model_config(AssistantSettings.load())
        self.assertEqual((config.provider, config.model, config.reasoning_effort, [choice.secret for choice in config.keys], config.base_url),
                         ("deepseek", "deepseek-v4-pro", "max", [self.DEEP], ai.DEEPSEEK_BASE_URL))
        self.assertEqual([choice.secret for choice in ai.current_config().keys], [THEIRS])  # 获客和上网查照旧用 OpenAI
        page = self.page()
        self.assertEqual({row["name"]: row["provider"] for row in page["keys"]}, {"智能体": "openai", "深": "deepseek"})
        self.assertEqual([row["id"] for row in page["deepseek_models"]], ["deepseek-flash", "deepseek-v4-pro"])
        self.assertEqual((page["settings"]["openai_model"], page["settings"]["deepseek_effort"]), ("gpt-6.2-astra", "max"))
        self.assertEqual(self.change(provider="openai").status_code, 200)
        self.assertEqual(model_config(AssistantSettings.load()), before)

    def test_from_following_outreach_and_back(self):
        """正式站现在就是沿用获客的：换过去、换回来，都不用先给自己加 OpenAI 的 Key。"""
        self.add_deep_key()
        self.assertEqual(self.change(provider="deepseek").status_code, 200)
        self.assertEqual(self.change(provider="openai").status_code, 200)
        self.assertEqual(self.used(), ([THEIRS], "https://proxy.example.com/v1"))

    def test_the_last_key_in_use_stays(self):
        mine, deep = self.add_key(), self.add_deep_key()
        self.change(provider="deepseek")
        rows = {row["name"]: row["version"] for row in self.page()["keys"]}
        refused = self.boss.delete(f"{URL}keys/{deep.pk}/", HTTP_IF_MATCH=rows["深"])
        self.assertEqual(refused.status_code, 400)
        self.assertIn("换回 OpenAI", str(refused.data))
        self.assertEqual(self.boss.delete(f"{URL}keys/{mine.pk}/", HTTP_IF_MATCH=rows["智能体"]).status_code, 200)  # OpenAI 的没在用，可以删
        self.change(provider="openai")
        self.assertEqual(self.boss.delete(f"{URL}keys/{deep.pk}/", HTTP_IF_MATCH=rows["深"]).status_code, 200)

    def test_trying_a_key_uses_that_companys_settings(self):
        deep = self.add_deep_key()
        with patch("apps.assistant.api.model_settings.ai_services.test_connection", side_effect=lambda **options: {"ok": True, "key_name": "深"}) as check:
            self.boss.post(URL + "test/", {"key_id": str(deep.pk)}, format="json")
            tried = check.call_args.kwargs["resolved"]
            self.change(provider="deepseek")
            whole = self.boss.post(URL + "test/", {}, format="json").data["data"]["key_name"]
        self.assertEqual((tried.provider, tried.model, [choice.secret for choice in tried.keys]), ("deepseek", "deepseek-flash", [self.DEEP]))
        self.assertEqual(whole, "深")  # 用的是自己的 Key，可以说名字

    def test_bad_choices(self):
        self.add_deep_key()
        for data in ({"provider": "fake"}, {"deepseek_model": "gpt-6.2-sol"}, {"deepseek_effort": "medium"}, {"openai_model": "deepseek-flash"}):
            with self.subTest(data=data):
                self.assertEqual(self.change(**data).status_code, 400)

    def test_outreach_does_not_offer_it(self):
        response = self.boss.get(OUTREACH)
        self.assertNotIn("deepseek", json.dumps(response.data["data"]["models"], default=str))
        self.assertEqual(self.boss.patch(OUTREACH + "settings/", {"provider": "deepseek"}, format="json", HTTP_IF_MATCH=response["ETag"]).status_code, 400)

    def test_originals_are_not_taken(self):
        """PDF 和图片还没有接 DeepSeek：开关开着也不收，不能传上来了才说看不了。"""
        from apps.assistant.files import reads_originals

        config = AssistantSettings(raw_files_enabled=True)
        self.assertTrue(reads_originals(config))
        config.provider = "deepseek"
        self.assertFalse(reads_originals(config))


class SeparationTests(ModelSettingsCase):
    def test_neither_side_sees_or_touches_the_others_keys(self):
        mine = self.add_key()
        self.assertEqual([row["name"] for row in self.page()["keys"]], ["智能体"])
        outreach = self.boss.get(OUTREACH).data["data"]
        self.assertEqual([row["name"] for row in outreach["keys"]], ["获客"])
        for url, key in ((URL, self.theirs), (OUTREACH, mine)):
            path, version = f"{url}keys/{key.pk}/", {"HTTP_IF_MATCH": '"x"'}
            with self.subTest(url):
                self.assertEqual(self.boss.patch(path, {"name": "改"}, format="json", **version).status_code, 404)
                self.assertEqual(self.boss.delete(path, **version).status_code, 404)
                self.assertEqual(self.boss.post(url + "test/", {"key_id": str(key.pk)}, format="json").status_code, 404)
        self.assertEqual(AIKey.objects.count(), 2)

    def test_with_a_spare_key_one_can_go(self):
        first, second = self.add_key("一"), self.add_key("二", OWN + "2")
        self.change(own_connection=True)
        rows = {row["name"]: row["version"] for row in self.page()["keys"]}
        self.assertEqual(self.boss.patch(f"{URL}keys/{first.pk}/", {"is_active": False}, format="json", HTTP_IF_MATCH=rows["一"]).status_code, 200)
        self.assertEqual(self.boss.delete(f"{URL}keys/{second.pk}/", HTTP_IF_MATCH=rows["二"]).status_code, 400)
        self.assertEqual(self.boss.delete(f"{URL}keys/{first.pk}/", HTTP_IF_MATCH=self.page()["keys"][0]["version"]).status_code, 200)  # 本来就停着的可以删
        self.change(own_connection=False)
        self.assertEqual(self.boss.delete(f"{URL}keys/{second.pk}/", HTTP_IF_MATCH=self.page()["keys"][0]["version"]).status_code, 200)

    def test_order_is_kept_per_module(self):
        first, second = self.add_key("一"), self.add_key("二", OWN + "2")
        self.assertEqual((first.priority, second.priority, self.theirs.priority), (0, 1, 0))
        row = next(row for row in self.page()["keys"] if row["name"] == "二")
        self.boss.patch(f"{URL}keys/{second.pk}/", {"make_primary": True}, format="json", HTTP_IF_MATCH=row["version"])
        self.assertEqual([row["name"] for row in self.page()["keys"]], ["二", "一"])
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.priority, 0)

    def test_usage_is_counted_apart(self):
        for task, cost in (("assistant.chat", 1), ("assistant.connection_check", 2), ("outreach.assistant", 4), ("connection_check", 8)):
            LLMCallLog.objects.create(provider="openai", task=task, succeeded=True, cost_usd=Decimal(cost))
        old = LLMCallLog.objects.create(provider="openai", task="assistant.chat", cost_usd=Decimal(16))
        LLMCallLog.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(Decimal(self.page()["usage_30d"]["cost_cny"]), Decimal("20.13"))
        self.assertEqual(Decimal(self.boss.get(OUTREACH).data["data"]["usage_30d"]["cost_usd"]), 12)

    def test_balance_of_one_key(self):
        """页面上每个 Key 当场查余额；别的模块的 Key 查不到。"""
        key = self.add_key("一")
        with patch("apps.ai_gateway.services.key_balance", return_value="¥366.02") as asked:
            self.assertEqual(self.boss.get(f"{URL}keys/{key.pk}/balance/").data["data"], {"balance": "¥366.02"})
            self.assertEqual(self.boss.get(f"{URL}keys/{self.theirs.pk}/balance/").status_code, 404)
        asked.assert_called_once_with(key)

    def test_only_who_manages_the_assistant(self):
        client = self.client_for(self.follower)
        allow(self.follower, "use_assistant")
        self.assertEqual(client.get(f"{URL}keys/{self.add_key().pk}/balance/").status_code, 403)
        self.assertEqual(client.get(URL).status_code, 403)
        self.assertEqual(client.post(URL + "keys/", {"name": "x", "api_key": OWN}, format="json").status_code, 403)

    def test_the_key_itself_is_never_shown_or_logged(self):
        key = self.add_key()
        version = self.page()["keys"][0]["version"]
        self.boss.patch(f"{URL}keys/{key.pk}/", {"api_key": OWN + "new"}, format="json", HTTP_IF_MATCH=version)
        version = self.page()["keys"][0]["version"]
        self.assertEqual(self.boss.delete(f"{URL}keys/{key.pk}/", HTTP_IF_MATCH=version).status_code, 200)
        logs = AuditLog.objects.filter(object_type="ASSISTANT_AI_KEY")
        self.assertEqual(sorted(logs.values_list("action", flat=True)), ["CREATED", "DELETED", "UPDATED"])
        seen = json.dumps([self.page(), *[[row.before_data, row.after_data] for row in logs]], default=str, ensure_ascii=False)
        self.assertNotIn("a" * 24, seen)


class TryOutTests(ModelSettingsCase):
    def test_a_key_can_be_tried_before_moving_over(self):
        key = self.add_key()
        AssistantSettings.objects.update(llm_base_url="https://own.example.com/v1")
        with patch("apps.assistant.api.model_settings.ai_services.test_connection", side_effect=lambda **options: {"ok": True, "key_name": "某个 Key"}) as check:
            self.assertEqual(self.boss.post(URL + "test/", {"key_id": str(key.pk)}, format="json").data["data"]["key_name"], "某个 Key")
            one = check.call_args.kwargs
            self.assertEqual(self.boss.post(URL + "test/", {}, format="json").data["data"]["key_name"], "")  # 获客的 Key 叫什么不说
            whole = check.call_args.kwargs
        self.assertEqual(([choice.secret for choice in one["resolved"].keys], one["resolved"].base_url, one["task"]),
                         ([OWN], "https://own.example.com/v1", "assistant.connection_check"))
        self.assertEqual([choice.secret for choice in whole["resolved"].keys], [THEIRS])  # 还在沿用获客的
