import socket
from datetime import datetime, timezone
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_gateway.kb.base import KBItem
from apps.ai_gateway.kb.fake import FakeKnowledgeBaseClient
from apps.ai_gateway.llm.base import LLMError, LLMRequest
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.ai_gateway.registry import get_kb_client, get_llm_client

SCHEMA = {"type": "object", "required": ["name", "brand"]}


def _request(task="fill"):
    return LLMRequest(task=task, system="s", user="u", schema=SCHEMA, prompt_version="v1")


def _no_network(*args, **kwargs):
    raise AssertionError("测试中不允许访问网络")


@patch.object(socket.socket, "connect", _no_network)
class FakeLLMClientTests(SimpleTestCase):
    def test_returns_scripted_result_and_records_call(self):
        client = FakeLLMClient({"fill": {"name": "Anna", "brand": "Acme"}})
        response = client.complete_json(_request())
        self.assertEqual(response.data, {"name": "Anna", "brand": "Acme"})
        self.assertEqual(len(client.calls), 1)

    def test_callable_responder_receives_request(self):
        client = FakeLLMClient({"fill": lambda req: {"name": req.user, "brand": "B"}})
        self.assertEqual(client.complete_json(_request()).data["name"], "u")

    def test_unscripted_task_fails_loudly(self):
        with self.assertRaises(LLMError) as ctx:
            FakeLLMClient().complete_json(_request("unknown"))
        self.assertEqual(ctx.exception.code, "FAKE_NOT_SCRIPTED")

    def test_missing_required_key_is_schema_mismatch(self):
        client = FakeLLMClient({"fill": {"name": "Anna"}})
        with self.assertRaises(LLMError) as ctx:
            client.complete_json(_request())
        self.assertEqual(ctx.exception.code, "SCHEMA_MISMATCH")


@patch.object(socket.socket, "connect", _no_network)
class FakeKnowledgeBaseTests(SimpleTestCase):
    def setUp(self):
        now = datetime(2026, 12, 9, tzinfo=timezone.utc)
        self.client = FakeKnowledgeBaseClient([
            KBItem(id="1", category="product", title="折叠椅", content="铝合金 camping chair", updated_at=now),
            KBItem(id="2", category="pricing", title="内部价", content="FOB", updated_at=now,
                   external_use_allowed=False),
        ])

    def test_list_items_filters_by_category(self):
        self.assertEqual([item.id for item in self.client.list_items(["product"])], ["1"])

    def test_search_matches_terms_within_categories(self):
        self.assertEqual([item.id for item in self.client.search("camping", ["product", "pricing"])], ["1"])
        self.assertEqual(self.client.search("camping", ["pricing"]), [])


class RegistryTests(TestCase):
    @override_settings(OUTREACH_KB_PROVIDER="fake")  # 本机 compose 接了 Obsidian，这里只测默认
    def test_default_configuration_uses_fakes(self):
        self.assertIsInstance(get_llm_client().inner, FakeLLMClient)
        self.assertIsInstance(get_kb_client(), FakeKnowledgeBaseClient)

    @override_settings(OUTREACH_LLM_PROVIDER="deepseek")
    def test_unimplemented_llm_provider_is_configuration_error(self):
        with self.assertRaises(ImproperlyConfigured):
            get_llm_client()

    @override_settings(OUTREACH_KB_PROVIDER="remote")
    def test_unimplemented_kb_provider_is_configuration_error(self):
        with self.assertRaises(ImproperlyConfigured):
            get_kb_client()
