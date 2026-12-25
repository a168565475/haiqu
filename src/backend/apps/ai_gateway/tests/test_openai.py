import io
import json
import ssl
import urllib.error
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_gateway.llm.base import LLMError, LLMRequest, WebSearchOptions
from apps.ai_gateway.llm.openai import OpenAIClient
from apps.ai_gateway.models import LLMCallLog
from apps.ai_gateway.registry import FailoverOpenAIClient, LoggedLLMClient, get_llm_client

SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "brand": {"type": "string"}},
    "required": ["name", "brand"],
    "additionalProperties": False,
}


def request(**overrides):
    values = {"task": "outreach.fill", "system": "sys", "user": "usr", "schema": SCHEMA, "prompt_version": "v1"}
    values.update(overrides)
    return LLMRequest(**values)


def ok_body(content, finish="stop", refusal=None):
    return {
        "id": "chatcmpl-1", "model": "test-model-2026",
        "choices": [{"finish_reason": finish, "message": {"content": json.dumps(content) if not isinstance(content, str) else content, "refusal": refusal}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30},
    }


class FakeHTTP:
    """替换 urllib.request.urlopen：按顺序返回预设响应或抛出预设错误，记录发出的请求。"""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append((req, timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return io.BytesIO(json.dumps(outcome).encode())


def http_error(status, code="", message="boom"):
    body = json.dumps({"error": {"code": code, "message": message}}).encode()
    return urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", status, "err", {}, io.BytesIO(body))


def client(**kwargs):
    return OpenAIClient(api_key="sk-test-not-real", model="test-model", base_url="https://api.example.test/v1",
                        timeout=5, sleep=lambda seconds: None, **kwargs)


class OpenAIClientTests(SimpleTestCase):
    def test_success_sends_structured_request(self):
        http = FakeHTTP(ok_body({"name": "Anna", "brand": "Acme"}))
        with patch("urllib.request.urlopen", http):
            response = client().complete_json(request())
        self.assertEqual(response.data, {"name": "Anna", "brand": "Acme"})
        self.assertEqual((response.model, response.input_tokens, response.output_tokens), ("test-model-2026", 120, 30))
        req, timeout = http.requests[0]
        self.assertEqual(req.full_url, "https://api.example.test/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-test-not-real")
        self.assertEqual(timeout, 5)
        payload = json.loads(req.data)
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["messages"], [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}])
        fmt = payload["response_format"]["json_schema"]
        self.assertEqual((fmt["name"], fmt["strict"], fmt["schema"]), ("outreach_fill", True, SCHEMA))

    def test_non_strict_schema(self):
        loose = {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}
        http = FakeHTTP(ok_body({"name": "A"}))
        with patch("urllib.request.urlopen", http):
            client().complete_json(request(schema=loose))
        self.assertFalse(json.loads(http.requests[0][0].data)["response_format"]["json_schema"]["strict"])

    def test_temporary_errors_are_retried(self):
        http = FakeHTTP(http_error(429, "rate_limit_exceeded"), urllib.error.URLError(TimeoutError()),
                        ok_body({"name": "A", "brand": "B"}))
        with patch("urllib.request.urlopen", http):
            self.assertEqual(client().complete_json(request()).data["name"], "A")
        self.assertEqual(len(http.requests), 3)

    def test_gives_up_after_retries(self):
        http = FakeHTTP(http_error(503), http_error(503), http_error(503))
        with patch("urllib.request.urlopen", http), self.assertRaises(LLMError) as ctx:
            client().complete_json(request())
        self.assertEqual((ctx.exception.code, len(http.requests)), ("HTTP_503", 3))

    def test_permanent_errors_are_not_retried(self):
        cases = [
            (http_error(429, "insufficient_quota"), "QUOTA_EXCEEDED"),
            (http_error(402, "credit_balance_exhausted"), "QUOTA_EXCEEDED"),
            (http_error(401, "invalid_api_key"), "AUTH_FAILED"),
            (http_error(404, "model_not_found"), "MODEL_NOT_FOUND"),
            (http_error(400, "invalid_request_error"), "HTTP_400"),
        ]
        for error, code in cases:
            http = FakeHTTP(error)
            with self.subTest(code=code), patch("urllib.request.urlopen", http), self.assertRaises(LLMError) as ctx:
                client().complete_json(request())
            self.assertEqual((ctx.exception.code, len(http.requests)), (code, 1))
            self.assertNotIn("sk-test-not-real", str(ctx.exception))

    def test_bad_outputs(self):
        cases = [
            (ok_body({"name": "A"}), "SCHEMA_MISMATCH"),
            (ok_body("not json"), "BAD_RESPONSE"),
            (ok_body({"name": "A", "brand": "B"}, finish="length"), "TRUNCATED"),
            (ok_body("", refusal="I can't help"), "REFUSED"),
            ({"unexpected": True}, "BAD_RESPONSE"),
        ]
        for body, code in cases:
            with self.subTest(code=code), patch("urllib.request.urlopen", FakeHTTP(body)), self.assertRaises(LLMError) as ctx:
                client().complete_json(request())
            self.assertEqual(ctx.exception.code, code)

    @override_settings(OUTREACH_OPENAI_API_KEY="", OUTREACH_OPENAI_MODEL="m")
    def test_missing_key(self):
        with self.assertRaises(LLMError) as ctx:
            OpenAIClient()
        self.assertEqual(ctx.exception.code, "NOT_CONFIGURED")


class CallLogTests(TestCase):
    def test_logs_success_and_failure_without_prompt(self):
        http = FakeHTTP(ok_body({"name": "A", "brand": "B"}), http_error(401))
        logged = LoggedLLMClient(client(), "openai")
        with patch("urllib.request.urlopen", http):
            logged.complete_json(request(user="secret customer data"))
            with self.assertRaises(LLMError):
                logged.complete_json(request())
        ok, failed = LLMCallLog.objects.order_by("created_at")
        self.assertEqual((ok.succeeded, ok.model, ok.input_tokens, ok.output_tokens, ok.task), (True, "test-model-2026", 120, 30, "outreach.fill"))
        self.assertEqual((failed.succeeded, failed.error_code), (False, "AUTH_FAILED"))
        stored = json.dumps(list(LLMCallLog.objects.values()), default=str)
        self.assertNotIn("secret customer data", stored)

    @override_settings(OUTREACH_LLM_PROVIDER="openai", OUTREACH_OPENAI_API_KEY="sk-x", OUTREACH_OPENAI_MODEL="m")
    def test_registry_falls_back_to_env_key(self):
        llm = get_llm_client()
        self.assertIsInstance(llm, FailoverOpenAIClient)
        self.assertEqual([(c.key, c.secret) for c in llm.config.keys], [(None, "sk-x")])

    def test_reasoning_effort_sent_only_when_set(self):
        http = FakeHTTP(ok_body({"name": "A", "brand": "B"}), ok_body({"name": "A", "brand": "B"}))
        with patch("urllib.request.urlopen", http):
            client().complete_json(request())
            client(reasoning_effort="low").complete_json(request())
        self.assertNotIn("reasoning_effort", json.loads(http.requests[0][0].data))
        self.assertEqual(json.loads(http.requests[1][0].data)["reasoning_effort"], "low")

    def test_unsupported_reasoning_effort_is_explained(self):
        http = FakeHTTP(http_error(400, "unsupported_value", "Unsupported value: 'reasoning_effort' does not support 'none'"))
        with patch("urllib.request.urlopen", http), self.assertRaises(LLMError) as ctx:
            client(reasoning_effort="none").complete_json(request())
        self.assertEqual(ctx.exception.code, "REASONING_UNSUPPORTED")


def search_done(**overrides):
    body = {
        "id": "resp_1", "status": "completed", "model": "test-model-2026",
        "output": [
            {"type": "web_search_call", "action": {"type": "search", "sources": [{"url": "https://a.example/"}]}},
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps({"name": "A", "brand": "B"}),
                                             "annotations": [{"type": "url_citation", "url": "https://b.example/"}]}]},
        ],
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }
    return {**body, **overrides}


QUEUED = {"id": "resp_1", "status": "queued"}
RUNNING = {"id": "resp_1", "status": "in_progress"}


def calls(http):
    return [(req.get_method(), req.full_url.removeprefix("https://api.example.test/v1")) for req, _ in http.requests]


class SearchBackgroundTests(SimpleTestCase):
    """联网搜索：后台提交，再隔几秒问结果；问的时候断线不会重新搜。"""

    def search(self, http, **options):
        with patch("urllib.request.urlopen", http):
            return client().search_json(request(task="outreach.search"), WebSearchOptions(country="mx", **options))

    def test_submits_in_background_and_polls_until_done(self):
        http = FakeHTTP(QUEUED, RUNNING, search_done())
        response = self.search(http)
        self.assertEqual(response.data, {"name": "A", "brand": "B"})
        self.assertEqual((response.raw["search_calls"], response.raw["sources"]), (1, ["https://a.example/", "https://b.example/"]))
        poll = "/responses/resp_1?include%5B%5D=web_search_call.action.sources"
        self.assertEqual(calls(http), [("POST", "/responses"), ("GET", poll), ("GET", poll)])
        payload = json.loads(http.requests[0][0].data)
        self.assertTrue(payload["background"])
        self.assertEqual((payload["tool_choice"], payload["tools"][0]["user_location"]["country"]), ("required", "MX"))
        self.assertEqual(http.requests[0][1], 5)

    def test_dropped_poll_is_asked_again_without_searching_again(self):
        dropped = urllib.error.URLError(ssl.SSLEOFError(8, "EOF occurred in violation of protocol"))
        http = FakeHTTP(QUEUED, dropped, http_error(502), TimeoutError(), RUNNING, search_done())
        self.assertEqual(self.search(http).data["name"], "A")
        self.assertEqual([method for method, _ in calls(http)].count("POST"), 1)

    def test_gives_up_and_cancels_after_the_deadline(self):
        http = FakeHTTP(QUEUED, RUNNING, RUNNING, RUNNING, {"id": "resp_1", "status": "cancelled"})
        with patch("apps.ai_gateway.llm.openai.SEARCH_DEADLINE", 10.0), self.assertRaises(LLMError) as ctx:
            self.search(http)
        self.assertEqual(ctx.exception.code, "TIMEOUT")
        self.assertEqual(calls(http)[-1], ("POST", "/responses/resp_1/cancel"))
        self.assertEqual(len(http.requests), 5)

    def test_a_caller_in_a_hurry_waits_less(self):
        """企业智能体一问只有两分钟，不能等满 10 分钟。"""
        http = FakeHTTP(QUEUED, RUNNING, RUNNING, RUNNING, {"id": "resp_1", "status": "cancelled"})
        with self.assertRaises(LLMError) as ctx:
            self.search(http, seconds=10.0)
        self.assertIn("10 秒", str(ctx.exception))
        self.assertEqual(calls(http)[-1], ("POST", "/responses/resp_1/cancel"))

    def test_failed_search_reports_the_reason(self):
        cases = [
            ({"code": "insufficient_quota", "message": "quota"}, "QUOTA_EXCEEDED"),
            ({"code": "credit_balance_exhausted", "message": "no credits"}, "QUOTA_EXCEEDED"),
            ({"code": "server_error", "message": "The server had an error"}, "SEARCH_FAILED"),
        ]
        for error, code in cases:
            http = FakeHTTP(QUEUED, {"id": "resp_1", "status": "failed", "error": error})
            with self.subTest(code=code), self.assertRaises(LLMError) as ctx:
                self.search(http)
            self.assertEqual(ctx.exception.code, code)
        self.assertIn("The server had an error", str(ctx.exception))

    def test_incomplete_and_auth_errors_while_polling(self):
        http = FakeHTTP(QUEUED, search_done(status="incomplete", incomplete_details={"reason": "max_output_tokens"}))
        with self.assertRaises(LLMError) as ctx:
            self.search(http)
        self.assertEqual(ctx.exception.code, "TRUNCATED")
        with self.assertRaises(LLMError) as ctx:
            self.search(FakeHTTP(QUEUED, http_error(401, "invalid_api_key")))
        self.assertEqual(ctx.exception.code, "AUTH_FAILED")

    def test_falls_back_when_background_or_structured_output_is_refused(self):
        http = FakeHTTP(http_error(400, "invalid_request", "background mode is not supported"), search_done())
        self.assertEqual(self.search(http).data["name"], "A")
        self.assertNotIn("background", json.loads(http.requests[1][0].data))
        self.assertEqual(http.requests[1][1], 240.0)

        http = FakeHTTP(http_error(400, "invalid_request", "json_schema is not supported with web_search"), QUEUED, search_done())
        self.assertEqual(self.search(http).data["name"], "A")
        retry = json.loads(http.requests[1][0].data)
        self.assertEqual((retry["background"], retry["tool_choice"], "text" in retry), (True, "auto", False))
