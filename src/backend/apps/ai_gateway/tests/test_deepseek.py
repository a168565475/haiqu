"""DeepSeek：请求怎么拼、流式怎么收、错误怎么认、花费怎么算。全部用假数据，不连网。"""
import io
import json
import urllib.error
from decimal import Decimal
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_gateway import services as ai
from apps.ai_gateway.llm.base import LLMError, LLMFile
from apps.ai_gateway.llm.chat import AssistantMessage, ToolCall, ToolMessage, UserMessage
from apps.ai_gateway.llm.deepseek import DeepSeekClient
from apps.ai_gateway.models import AIKey, AIModule, AISettings, LLMCallLog, LLMProvider
from apps.ai_gateway.money import yuan
from apps.ai_gateway.registry import get_chat_client

from .test_chat import TOOL, ask
from .test_openai import http_error

OPEN = "apps.ai_gateway.llm.deepseek.DIRECT.open"
USAGE = {"prompt_tokens": 900, "completion_tokens": 40, "prompt_cache_hit_tokens": 512, "prompt_cache_miss_tokens": 388}


def chunk(finish=None, usage=None, **delta):
    return {"id": "c1", "model": "deepseek-flash", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}], "usage": usage}


def call_chunks(index=0, call_id="call_1", name="find_stock", pieces=('{"keyword"', ':"圆管"}')):
    head = {"index": index, "id": call_id, "type": "function", "function": {"name": name, "arguments": ""}}
    return [chunk(tool_calls=[head]), *(chunk(tool_calls=[{"index": index, "function": {"arguments": piece}}]) for piece in pieces)]


class Wire:
    """替换直连的 open：每次按顺序给一组事件，事件里放异常就在那里断线。"""

    def __init__(self, *outcomes):
        self.outcomes, self.requests = list(outcomes), []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, dict):
            return io.BytesIO(json.dumps(outcome).encode())
        return _Lines(outcome)

    def payload(self, index=0):
        return json.loads(self.requests[index].data)


class _Lines:
    def __init__(self, events):
        self.events = events

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        yield b": keep-alive\n"  # 排队时先发这个占着线
        for event in self.events:
            if isinstance(event, Exception):
                raise event
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n".encode()
        yield b"data: [DONE]\n"


def client(**options):
    return DeepSeekClient(**{"api_key": "sk-test-not-real", "model": "deepseek-flash", "base_url": "https://api.example.test",
                             "timeout": 5, "sleep": lambda seconds: None, **options})


class DeepSeekChatTests(SimpleTestCase):
    def run_chat(self, wire, request=None, **options):
        pieces = []
        with patch(OPEN, wire):
            response = client(**options).chat(request or ask(), pieces.append)
        return response, pieces

    def test_request(self):
        wire = Wire([chunk(content="320 根"), chunk("stop", USAGE)])
        self.run_chat(wire, reasoning_effort="low")
        self.assertEqual(wire.requests[0].full_url, "https://api.example.test/chat/completions")
        payload = wire.payload()
        self.assertEqual((payload["model"], payload["stream"], payload["stream_options"], payload["reasoning_effort"]),
                         ("deepseek-flash", True, {"include_usage": True}, "low"))
        self.assertEqual(payload["messages"], [{"role": "system", "content": "sys"}, {"role": "user", "content": "黑色圆管还有多少？"}])
        self.assertEqual(payload["tools"], [{"type": "function", "function": {"name": "find_stock", "description": "查库存", "parameters": TOOL.parameters}}])

    def test_thinking_gets_room_of_its_own(self):
        """想的字数和答的字数算在同一个上限里：想得多就多给，不能想完了没地方写。"""
        room = {}
        for effort in ("none", "low", "high", "max"):
            wire = Wire([chunk("stop", USAGE, content="好")])
            self.run_chat(wire, reasoning_effort=effort)
            room[effort] = wire.payload()["max_tokens"]
        self.assertEqual(room["none"], ask().max_tokens)
        self.assertLess(room["none"], room["low"])
        self.assertLess(room["low"], room["high"])
        self.assertLess(room["high"], room["max"])

    def test_calls_are_put_together_and_thinking_goes_back_next_round(self):
        wire = Wire([chunk(reasoning_content="先查"), chunk(reasoning_content="库存"), chunk(content="我查一下"), *call_chunks(),
                     *call_chunks(1, "call_2", "find_task", ("{}",)), chunk("tool_calls", USAGE, content="")],
                    [chunk(content="320 根"), chunk("stop", USAGE)])
        response, pieces = self.run_chat(wire)
        self.assertEqual(pieces, ["我查一下"])  # 想的内容不给员工看
        self.assertEqual(response.message.text, "我查一下")
        self.assertEqual(response.message.tool_calls, (ToolCall("call_1", "find_stock", '{"keyword":"圆管"}'), ToolCall("call_2", "find_task", "{}")))
        self.assertEqual((response.model, response.input_tokens, response.output_tokens, response.cached_tokens), ("deepseek-flash", 900, 40, 512))
        self.assertIsNotNone(response.first_text_ms)
        self.run_chat(wire, ask(messages=(UserMessage("问"), response.message, ToolMessage("call_1", "{}"), ToolMessage("call_2", "{}"))))
        back = wire.payload(1)["messages"]
        self.assertEqual((back[2]["role"], back[2]["reasoning_content"], back[2]["content"]), ("assistant", "先查库存", "我查一下"))
        self.assertEqual([call["function"]["name"] for call in back[2]["tool_calls"]], ["find_stock", "find_task"])
        self.assertEqual(back[3:], [{"role": "tool", "tool_call_id": "call_1", "content": "{}"}, {"role": "tool", "tool_call_id": "call_2", "content": "{}"}])

    def test_earlier_questions_have_no_thinking_left(self):
        """隔一问的思考不入库。官网说带工具时要交回，漏了会报错，所以写明是空的。"""
        wire = Wire([chunk("stop", USAGE, content="好")])
        self.run_chat(wire, ask(messages=(
            UserMessage("问"), AssistantMessage("答", (ToolCall("c", "find_stock", "{}"),)), ToolMessage("c", "{}"), AssistantMessage("320 根"), UserMessage("再问"))))
        rows = wire.payload()["messages"][1:]
        self.assertEqual(rows[1], {"role": "assistant", "content": "答", "reasoning_content": "",
                                   "tool_calls": [{"id": "c", "type": "function", "function": {"name": "find_stock", "arguments": "{}"}}]})
        self.assertEqual(rows[3], {"role": "assistant", "content": "320 根", "reasoning_content": ""})

    def test_interruptions(self):
        wire = Wire([ConnectionResetError()], [chunk(reasoning_content="想"), *call_chunks(pieces=('{"key',))], [chunk(content="好"), chunk("stop", USAGE)])
        response, pieces = self.run_chat(wire)
        self.assertEqual((response.message.text, response.message.tool_calls, pieces, len(wire.requests)), ("好", (), ["好"], 3))  # 上一次收到一半的不混进来
        wire = Wire([chunk(content="库存还"), ConnectionResetError()])
        with self.assertRaises(LLMError) as caught:
            self.run_chat(wire)
        self.assertEqual((caught.exception.code, len(wire.requests)), ("STREAM_INTERRUPTED", 1))

    def test_bad_endings(self):
        for event, code in ((chunk("length", USAGE), "TRUNCATED"), (chunk("content_filter", USAGE), "REFUSED"),
                            (chunk("insufficient_system_resource", USAGE), "MODEL_FAILED"), ({"error": {"message": "x"}}, "MODEL_FAILED")):
            with self.subTest(code=code), self.assertRaises(LLMError) as caught:
                self.run_chat(Wire([event]))
            self.assertEqual(caught.exception.code, code)

    def test_http_errors(self):
        for error, code in ((http_error(402), "QUOTA_EXCEEDED"), (http_error(401), "AUTH_FAILED"),
                            (http_error(400, "invalid_request_error", "The supported API model names are deepseek-flash"), "MODEL_NOT_FOUND"),
                            (http_error(422), "HTTP_422")):
            wire = Wire(error)
            with self.subTest(code=code), self.assertRaises(LLMError) as caught:
                self.run_chat(wire)
            self.assertEqual((caught.exception.code, len(wire.requests)), (code, 1))
            self.assertNotIn("OpenAI", str(caught.exception))
        response, _ = self.run_chat(Wire(http_error(503), [chunk("stop", USAGE, content="好")]))
        self.assertEqual(response.message.text, "好")

    def test_files_are_refused_before_anything_is_sent(self):
        wire = Wire()
        with self.assertRaises(LLMError) as caught:
            self.run_chat(wire, ask(messages=(UserMessage("看图", (LLMFile("a.png", "image/png", b"x"),)),)))
        self.assertEqual((caught.exception.code, wire.requests), ("FILES_UNSUPPORTED", []))


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[Fernet.generate_key().decode()], OUTREACH_OPENAI_API_KEY="sk-env-" + "e" * 24)
class DeepSeekConfigTests(TestCase):
    def setUp(self):
        AIKey.objects.all().delete()
        LLMCallLog.objects.all().delete()
        AISettings.load()
        AISettings.objects.update(provider="openai", openai_model="gpt-6.3-astra", openai_base_url="https://proxy.example.com/v1", reasoning_effort="high")

    def key(self, name, provider=LLMProvider.DEEPSEEK, module=AIModule.ASSISTANT):
        return ai.create_key(name=name, api_key=f"sk-{name}-" + "a" * 24, module=module, provider=provider)

    def secrets(self, config):
        return [choice.secret.split("-")[1] for choice in config.keys]

    def test_the_model_decides_whose_key_and_address(self):
        self.key("theirs", LLMProvider.OPENAI, AIModule.OUTREACH)
        self.key("mine", LLMProvider.OPENAI)
        self.key("deep")
        config = ai.chat_config(model="deepseek-v4-pro", reasoning_effort="max")
        self.assertEqual((config.provider, config.base_url, config.reasoning_effort, self.secrets(config)),
                         ("deepseek", "https://api.deepseek.com", "max", ["deep"]))
        prices = [round(yuan(value), 6) for value in (config.input_price_per_m, config.cached_price_per_m, config.output_price_per_m)]
        self.assertIn(prices, ([9, Decimal("0.3"), 27], [Decimal("4.5"), Decimal("0.15"), Decimal("13.5")]))  # 官方人民币价，不是高峰时半价
        for own, keys in ((None, ["theirs"]), ("", ["mine"])):  # 原来的 OpenAI 不受影响，也不会拿到 DeepSeek 的 Key
            config = ai.chat_config(model="gpt-6.2-sol", reasoning_effort="low", own_base_url=own)
            self.assertEqual((config.provider, self.secrets(config)), ("openai", keys))
        self.assertEqual(self.secrets(ai.current_config()), ["theirs"])

    def test_without_its_own_key_it_stops(self):
        self.key("theirs", LLMProvider.OPENAI, AIModule.OUTREACH)
        self.key("mine", LLMProvider.OPENAI)
        with self.assertRaisesMessage(LLMError, "还没有可用的 API Key"):
            get_chat_client(config=ai.chat_config(model="deepseek-flash"))

    def test_an_effort_it_does_not_know_falls_back(self):
        """从 OpenAI 换过来时，“中”“很高”它不认。"""
        self.assertEqual([ai.chat_config(model="deepseek-flash", reasoning_effort=value).reasoning_effort for value in ("medium", "xhigh", "", "none")],
                         ["low", "low", "low", "none"])

    def test_moves_to_the_next_key_and_logs_who_and_how_much(self):
        first, second = self.key("one"), self.key("two")
        wire = Wire(http_error(402), [chunk(content="好"), chunk("stop", USAGE)])
        with patch(OPEN, wire), patch("apps.ai_gateway.services.deepseek_is_peak", return_value=True):
            get_chat_client(config=ai.chat_config(model="deepseek-flash")).chat(ask())
        self.assertEqual([r.get_header("Authorization")[7:13] for r in wire.requests], ["sk-one", "sk-two"])
        failed, ok = LLMCallLog.objects.order_by("created_at")
        self.assertEqual((failed.provider, failed.error_code, failed.api_key), ("deepseek", "QUOTA_EXCEEDED", first))
        # (388 × 2 + 512 × 0.04 + 40 × 8) / 100 万 = 0.001116 元，除以 6.71 记成美元
        self.assertEqual((ok.provider, ok.api_key, ok.cost_usd), ("deepseek", second, Decimal("0.000166")))

    def test_connection_check_says_what_is_left(self):
        key = self.key("deep")
        balance = {"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "99.93"}]}
        wire = Wire({"data": [{"id": "deepseek-flash"}, {"id": "deepseek-v4-pro"}]}, [chunk(content="Hello."), chunk("stop", USAGE)], balance)
        with patch(OPEN, wire):
            result = ai.test_connection(resolved=ai.chat_config(model="deepseek-flash", only_key=key), task="assistant.connection_check")
        self.assertEqual((result["ok"], result["reply"], result["model"], result["balance"], result["key_name"], result["models"]),
                         (True, "Hello.", "deepseek-flash", "¥99.93", "deep", ["deepseek-flash", "deepseek-v4-pro"]))
        with patch(OPEN, Wire({"data": []}, [chunk("stop", USAGE, content="Hello.")], http_error(500))):  # 查不到余额不算没连上
            result = ai.test_connection(resolved=ai.chat_config(model="deepseek-flash", only_key=key))
        self.assertEqual((result["ok"], result["balance"]), (True, ""))
        with patch(OPEN, Wire(http_error(401))):
            result = ai.test_connection(only_key=key, resolved=ai.chat_config(model="deepseek-flash", only_key=key))
        key.refresh_from_db()
        self.assertEqual((result["ok"], result["error"], key.last_error_code), (False, "DeepSeek 的 API Key 无效或已被停用。", "AUTH_FAILED"))


class DirectTests(SimpleTestCase):
    def test_it_does_not_go_through_the_proxy(self):
        """容器里的代理只给 OpenAI、Hunter、Snov 用；DeepSeek 在国内，直接连。"""
        from apps.ai_gateway.llm.deepseek import DIRECT

        self.assertFalse(any(type(handler).__name__ == "ProxyHandler" and handler.proxies for handler in DIRECT.handlers))
        with patch("urllib.request.urlopen", side_effect=AssertionError("走了读环境变量代理的那条路")), patch(OPEN, Wire(urllib.error.URLError("x"), urllib.error.URLError("x"), urllib.error.URLError("x"))):
            with self.assertRaisesMessage(LLMError, "连不上 DeepSeek"):
                client().chat(ask())
