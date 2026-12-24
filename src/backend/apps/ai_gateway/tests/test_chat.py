import json
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import AssistantMessage, ChatCancelled, ChatRequest, ToolCall, ToolMessage, ToolSpec, UserMessage
from apps.ai_gateway.models import LLMCallLog
from apps.ai_gateway.registry import get_chat_client
from apps.ai_gateway.services import KeyChoice, LLMConfig, chat_config

from .test_openai import client, http_error

TOOL = ToolSpec("find_stock", "查库存", {"type": "object", "properties": {"keyword": {"type": "string"}},
                                        "required": ["keyword"], "additionalProperties": False})


def ask(**overrides):
    values = {"task": "assistant.chat", "system": "sys", "messages": (UserMessage("黑色圆管还有多少？"),),
              "tools": (TOOL,), "prompt_version": "v1"}
    return ChatRequest(**{**values, **overrides})


def text_event(text):
    return {"type": "response.output_text.delta", "delta": text}


def done(*output, status="completed", **extra):
    kind = {"completed": "response.completed", "incomplete": "response.incomplete", "failed": "response.failed"}[status]
    return {"type": kind, "response": {
        "id": "resp_1", "model": "test-model-2026", "status": status, "output": list(output),
        "usage": {"input_tokens": 900, "output_tokens": 40, "input_tokens_details": {"cached_tokens": 512}}, **extra}}


def message(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


CALL = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "find_stock", "arguments": '{"keyword":"圆管"}'}
REASONING = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "gAAA"}


class Stream:
    """替换 urlopen：每次调用按顺序给一组事件；事件里放异常就在那里断线。"""

    def __init__(self, *outcomes):
        self.outcomes, self.requests = list(outcomes), []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return _Body(outcome)

    def payload(self, index=0):
        return json.loads(self.requests[index].data)


class _Body:
    def __init__(self, events):
        self.events = events

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        for event in self.events:
            if isinstance(event, Exception):
                raise event
            yield f"event: {event['type']}\n".encode()
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n".encode()
            yield b"\n"


class OpenAIChatTests(SimpleTestCase):
    def run_chat(self, stream, request=None, **kwargs):
        pieces = []
        with patch("urllib.request.urlopen", stream):
            response = client(**kwargs).chat(request or ask(), pieces.append)
        return response, pieces

    def test_request_carries_tools_history_and_is_not_stored(self):
        stream = Stream([done(message("320 根"))])
        self.run_chat(stream, ask(messages=(
            UserMessage("黑色圆管还有多少？"),
            AssistantMessage(tool_calls=(ToolCall("call_1", "find_stock", '{"keyword":"圆管"}'),), raw=(REASONING, CALL)),
            ToolMessage("call_1", '{"data":[]}'),
        )), reasoning_effort="medium")
        self.assertEqual(stream.requests[0].full_url, "https://api.example.test/v1/responses")
        payload = stream.payload()
        self.assertEqual((payload["stream"], payload["store"], payload["instructions"]), (True, False, "sys"))
        self.assertEqual(payload["include"], ["reasoning.encrypted_content"])
        self.assertEqual(payload["reasoning"], {"effort": "medium"})
        self.assertEqual(payload["tools"], [{"type": "function", "name": "find_stock", "description": "查库存",
                                             "parameters": TOOL.parameters, "strict": False}])
        self.assertEqual(payload["input"], [
            {"role": "user", "content": "黑色圆管还有多少？"}, REASONING, CALL,
            {"type": "function_call_output", "call_id": "call_1", "output": '{"data":[]}'}])

    def test_history_without_raw_is_rebuilt_from_neutral_messages(self):
        stream = Stream([done(message("好"))])
        self.run_chat(stream, ask(tools=(), messages=(
            UserMessage("问"), AssistantMessage("答", tool_calls=(ToolCall("c", "find_stock", "{}"),)), ToolMessage("c", "{}"))))
        payload = stream.payload()
        self.assertNotIn("tools", payload)
        self.assertEqual(payload["input"][1:3], [
            {"role": "assistant", "content": "答"},
            {"type": "function_call", "call_id": "c", "name": "find_stock", "arguments": "{}"}])

    def test_text_is_streamed_and_result_has_calls_and_usage(self):
        stream = Stream([text_event("我查"), text_event("一下"), done(REASONING, message("我查一下"), CALL)])
        response, pieces = self.run_chat(stream)
        self.assertEqual(pieces, ["我查", "一下"])
        self.assertEqual(response.message.text, "我查一下")
        self.assertEqual(response.message.tool_calls, (ToolCall("call_1", "find_stock", '{"keyword":"圆管"}'),))
        self.assertEqual(response.message.raw, (REASONING, message("我查一下"), CALL))
        self.assertEqual((response.model, response.input_tokens, response.output_tokens, response.cached_tokens),
                         ("test-model-2026", 900, 40, 512))
        self.assertIsNotNone(response.first_text_ms)

    def test_interruption_before_text_is_retried(self):
        stream = Stream([ConnectionResetError()], [{"type": "response.created"}], [text_event("好"), done(message("好"))])
        response, pieces = self.run_chat(stream)
        self.assertEqual((response.message.text, pieces, len(stream.requests)), ("好", ["好"], 3))

    def test_interruption_after_text_is_not_retried(self):
        stream = Stream([text_event("库存还"), ConnectionResetError()])
        with self.assertRaises(LLMError) as caught:
            self.run_chat(stream)
        self.assertEqual((caught.exception.code, len(stream.requests)), ("STREAM_INTERRUPTED", 1))

    def test_final_states_map_to_error_codes(self):
        cases = [
            (done(status="incomplete", incomplete_details={"reason": "max_output_tokens"}), "TRUNCATED"),
            (done(status="failed", error={"code": "insufficient_quota", "message": "x"}), "QUOTA_EXCEEDED"),
            (done(status="failed", error={"code": "credit_balance_exhausted", "message": "You have no credits remaining."}), "QUOTA_EXCEEDED"),
            (done(status="failed", error={"code": "server_error", "message": "x"}), "MODEL_FAILED"),
            (done({"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}), "REFUSED"),
        ]
        for event, code in cases:
            with self.subTest(code=code), self.assertRaises(LLMError) as caught:
                self.run_chat(Stream([event]))
            self.assertEqual(caught.exception.code, code)

    def test_http_errors_match_existing_client(self):
        for error, code, attempts in [
            (http_error(401), "AUTH_FAILED", 1), (http_error(429, "insufficient_quota"), "QUOTA_EXCEEDED", 1),
            (http_error(429, "credit_balance_exhausted"), "QUOTA_EXCEEDED", 1),
            (http_error(404), "MODEL_NOT_FOUND", 1), (http_error(400), "HTTP_400", 1),
        ]:
            stream = Stream(error)
            with self.subTest(code=code), self.assertRaises(LLMError) as caught:
                self.run_chat(stream)
            self.assertEqual((caught.exception.code, len(stream.requests)), (code, attempts))

    def test_rate_limit_is_retried(self):
        response, _ = self.run_chat(Stream(http_error(429, "rate_limit"), [done(message("好"))]))
        self.assertEqual(response.message.text, "好")

    def test_total_time_is_limited(self):
        ticks = iter([0, 0, 31])
        with patch("apps.ai_gateway.llm.openai_chat._now", lambda: next(ticks)), self.assertRaises(LLMError) as caught:
            self.run_chat(Stream([text_event("慢"), done(message("慢"))]), ask(timeout=30))
        self.assertEqual(caught.exception.code, "TIMEOUT")


class ChatRegistryTests(TestCase):
    def config(self, *secrets):
        return LLMConfig(provider="openai", keys=[KeyChoice(None, value) for value in secrets], model="gpt-6.2-sol",
                         base_url="https://api.example.test/v1", reasoning_effort="low", input_price_per_m=Decimal(2),
                         output_price_per_m=Decimal(10), cached_price_per_m=Decimal("0.1"))

    def test_switches_key_and_logs_usage_without_content(self):
        stream = Stream(http_error(429, "insufficient_quota"), [done(message("好"))])
        with patch("urllib.request.urlopen", stream):
            response = get_chat_client(config=self.config("sk-one", "sk-two")).chat(ask())
        self.assertEqual(response.message.text, "好")
        self.assertEqual([r.get_header("Authorization") for r in stream.requests], ["Bearer sk-one", "Bearer sk-two"])
        failed, ok = LLMCallLog.objects.order_by("created_at")
        self.assertEqual((failed.succeeded, failed.error_code), (False, "QUOTA_EXCEEDED"))
        self.assertEqual((ok.task, ok.prompt_version, ok.input_tokens, ok.cached_tokens), ("assistant.chat", "v1", 900, 512))
        # (388 × 2 + 512 × 0.1 + 40 × 10) / 100 万，入库保留 6 位小数
        self.assertEqual(ok.cost_usd, Decimal("0.001227"))
        self.assertNotIn("圆管", str(ok.__dict__))

    def test_cancelled_answer_is_still_counted(self):
        def stop(piece):
            raise ChatCancelled

        with patch("urllib.request.urlopen", Stream([text_event("库存还有"), done(message("库存还有"))])), self.assertRaises(ChatCancelled) as caught:
            get_chat_client(config=self.config("sk-one")).chat(ask(), stop)
        row = LLMCallLog.objects.get()
        self.assertEqual((row.succeeded, row.error_code, row.output_tokens), (False, "CANCELLED", 2))
        self.assertGreater(row.input_tokens, 10)
        self.assertGreater(row.cost_usd, 0)
        self.assertEqual(caught.exception.input_tokens, row.input_tokens)

    def test_chat_config_uses_price_of_chosen_model(self):
        config = chat_config(model="gpt-6.3-astra", reasoning_effort="high")
        self.assertEqual((config.model, config.reasoning_effort, config.input_price_per_m, config.output_price_per_m,
                          config.cached_price_per_m), ("gpt-6.3-astra", "high", Decimal(8), Decimal(40), Decimal("0.40")))

    def test_only_openai_is_supported(self):
        with self.assertRaises(LLMError) as caught:
            get_chat_client(config=chat_config())
        self.assertEqual(caught.exception.code, "NOT_OPENAI")
