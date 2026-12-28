"""DeepSeek（Chat Completions）：带工具的流式对话给企业智能体用；按格式写（``complete_json``）给获客用，见 ``writing.py``；上网搜在 ``deepseek_search.py``。看图、看 PDF 还没接。

- 直接连，不走容器里的代理：那个代理只给 OpenAI、Hunter、Snov 用，DeepSeek 在国内。
- 它想的内容（``reasoning_content``）不给员工看，同一问的下一轮原样交回去；隔一问的不入库，交空的。
- 思考强度只有 none、low、high、max。想的字数和答的字数共用一个上限，所以想得多就多给。
"""
import json
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from typing import Any

from . import deepseek_search
from .base import LLMError, LLMRequest, LLMResponse, WebSearchOptions
from .chat import AssistantMessage, ChatMessage, ChatRequest, ChatResponse, ToolCall, ToolMessage, UserMessage
from .json_format import example, schema_problems
from .openai import ApiClient
from .streaming import Take, stream

DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
THINKING_ROOM = {"none": 0, "low": 4000, "high": 12_000, "max": 28_000}
BALANCE_SECONDS = 8  # 查余额是给页面看的，查不到就算了，不让人久等
ENDINGS = {"length": ("TRUNCATED", "回答没有写完：太长了。"), "content_filter": ("REFUSED", "模型拒绝回答。")}
JSON_TRIES = 2  # 格式不对只重要一次，两次都不行就报错
JSON_RULES = """

OUTPUT FORMAT
Answer with one JSON object and nothing else: no markdown, no text before or after it. Every required key must be there, no other keys, enum values copied exactly.
JSON Schema:
{schema}
The shape looks like this (placeholder values, never copy them):
{example}"""


def _message(message: ChatMessage) -> dict[str, Any]:
    if isinstance(message, ToolMessage):
        return {"role": "tool", "tool_call_id": message.call_id, "content": message.output}
    if isinstance(message, UserMessage):
        if message.files:
            raise LLMError("FILES_UNSUPPORTED", "现在用的 DeepSeek 还不能看 PDF 和图片。")
        return {"role": "user", "content": message.text}
    return message.raw[0] if message.raw else _assistant(message.text, message.tool_calls)


def _assistant(text: str, calls: tuple[ToolCall, ...], thinking: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {"role": "assistant", "content": text, "reasoning_content": thinking}
    if calls:
        row["tool_calls"] = [{"id": call.id, "type": "function", "function": {"name": call.name, "arguments": call.arguments}} for call in calls]
    return row


def build_payload(request: ChatRequest, *, model: str, reasoning_effort: str) -> dict[str, Any]:
    effort = reasoning_effort or "low"
    payload: dict[str, Any] = {
        "model": model, "messages": [{"role": "system", "content": request.system}, *map(_message, request.messages)],
        "stream": True, "stream_options": {"include_usage": True}, "reasoning_effort": effort,
        "max_tokens": request.max_tokens + THINKING_ROOM.get(effort, 0),
    }
    if request.tools:
        payload["tools"] = [{"type": "function", "function": {"name": tool.name, "description": tool.description, "parameters": tool.parameters}}
                            for tool in request.tools]
    return payload


def _reader(model: str) -> Take:
    """一段一段地收；同一个工具调用分成很多条来，按 ``index`` 拼起来。"""
    thinking, texts, calls = [], [], {}

    def take(event: dict[str, Any]) -> str | ChatResponse:
        if event.get("error"):
            raise LLMError("MODEL_FAILED", f"DeepSeek 没有答完：{str(event['error'].get('message') or '原因不明')[:300]}")
        choice = (event.get("choices") or [{}])[0]
        delta = choice.get("delta") or {}
        text = delta.get("content") or ""
        texts.append(text)
        thinking.append(delta.get("reasoning_content") or "")
        for part in delta.get("tool_calls") or []:
            call, function = calls.setdefault(part.get("index", 0), {"id": "", "name": "", "arguments": ""}), part.get("function") or {}
            call["id"] = part.get("id") or call["id"]
            call["name"] = function.get("name") or call["name"]
            call["arguments"] += function.get("arguments") or ""
        ending = choice.get("finish_reason")
        if not ending:
            return text
        if ending not in ("stop", "tool_calls"):
            raise LLMError(*ENDINGS.get(ending, ("MODEL_FAILED", f"DeepSeek 没有答完：{ending}")))
        made = tuple(ToolCall(call["id"], call["name"], call["arguments"]) for _, call in sorted(calls.items()))
        whole, usage = "".join(texts), event.get("usage") or {}
        return ChatResponse(
            message=AssistantMessage(whole, made, (_assistant(whole, made, "".join(thinking)),)), model=event.get("model") or model,
            input_tokens=int(usage.get("prompt_tokens") or 0), output_tokens=int(usage.get("completion_tokens") or 0),
            cached_tokens=int(usage.get("prompt_cache_hit_tokens") or 0), raw={"id": event.get("id", "")})

    return take


def _shape(schema: dict[str, Any]) -> dict[str, str]:
    return {"schema": json.dumps(schema, ensure_ascii=False), "example": json.dumps(example(schema), ensure_ascii=False)}


def _read_json(text: str, schema: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    try:
        data = json.loads(text)
    except ValueError:
        return None, ["the answer is empty" if not text else "it is not valid JSON"]
    return data, schema_problems(schema, data)


class DeepSeekClient(ApiClient):
    company = "DeepSeek"

    def _open(self, request, timeout):
        return DIRECT.open(request, timeout=timeout)

    def _http_error(self, exc: urllib.error.HTTPError) -> tuple[LLMError, bool]:
        if exc.code == 402:
            return LLMError("QUOTA_EXCEEDED", "DeepSeek 余额不足，请到 DeepSeek 后台充值。"), False
        error, temporary = super()._http_error(exc)
        if exc.code == 400 and "content exists risk" in str(error).lower():
            return LLMError("REFUSED", "DeepSeek 的内容审核没放行，换个问法再试。"), False
        if exc.code == 400 and "supported api model" in str(error).lower():
            return LLMError("MODEL_NOT_FOUND", f"型号 {self.model_name!r} 不能用：{error}"), False
        return error, temporary

    def chat(self, request: ChatRequest, on_text: Callable[[str], None] | None = None) -> ChatResponse:
        payload = build_payload(request, model=self.model_name, reasoning_effort=self.reasoning_effort)
        return stream(self, request, path="/chat/completions", payload=payload, reader=lambda: _reader(self.model_name), on_text=on_text)

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        """按格式写。DeepSeek 只保证回的是 JSON，不照 Schema 卡字段，官方还写明有时会回空白；所以自己核对，不对就带着哪里不对再要一次。"""
        if request.files:
            raise LLMError("FILES_UNSUPPORTED", "现在用的 DeepSeek 还不能看 PDF 和图片。")
        messages = [{"role": "system", "content": request.system + JSON_RULES.format(**_shape(request.schema))}, {"role": "user", "content": request.user}]
        effort = self.reasoning_effort or "low"
        started, used, blank = time.monotonic(), Counter(), 0
        for tried in range(JSON_TRIES):
            body = self._post("/chat/completions", {
                "model": self.model_name, "messages": messages, "stream": False, "response_format": {"type": "json_object"},
                "reasoning_effort": effort, "max_tokens": request.max_tokens + THINKING_ROOM.get(effort, 0)})
            choice, usage = (body.get("choices") or [{}])[0], body.get("usage") or {}
            used.update({name: int(usage.get(name) or 0) for name in ("prompt_tokens", "completion_tokens", "prompt_cache_hit_tokens")})
            ending = choice.get("finish_reason")
            if ending != "stop":
                raise LLMError(*ENDINGS.get(ending, ("MODEL_FAILED", f"DeepSeek 没有答完：{ending}")))
            text = ((choice.get("message") or {}).get("content") or "").strip()
            blank += not text
            data, wrong = _read_json(text, request.schema)
            if not wrong:
                return LLMResponse(data=data, model=body.get("model") or self.model_name, input_tokens=used["prompt_tokens"],
                                   output_tokens=used["completion_tokens"], cached_tokens=used["prompt_cache_hit_tokens"],
                                   latency_ms=int((time.monotonic() - started) * 1000),
                                   raw={"id": body.get("id", ""), "finish_reason": ending, "format_retries": tried, "blank_answers": blank})
            if text:  # 回空白的，没有可改的，原样再问一次
                messages = [*messages[:2], {"role": "assistant", "content": text},
                            {"role": "user", "content": "That answer does not match the JSON Schema: " + "; ".join(wrong[:10]) + ". Send the whole JSON object again."}]
        error = LLMError("SCHEMA_MISMATCH" if data is not None else "BAD_RESPONSE", f"DeepSeek 两次都没按格式回答：{'；'.join(wrong[:3])}")
        error.blank_answers = blank  # 试做时单独数
        raise error

    def search_json(self, request: LLMRequest, options: WebSearchOptions) -> LLMResponse:
        if request.files:
            raise LLMError("FILES_UNSUPPORTED", "现在用的 DeepSeek 还不能看 PDF 和图片。")
        return deepseek_search.search_json(self, request, options, rules=JSON_RULES.format(**_shape(request.schema)), read_json=_read_json, endings=ENDINGS, room=THINKING_ROOM)

    def balance(self) -> str:
        """还剩多少钱，写成给人看的；查不到就是空的。"""
        request = urllib.request.Request(f"{self.base_url}/user/balance", headers={"Authorization": f"Bearer {self.api_key}"})
        try:
            with self._open(request, timeout=min(self.timeout, BALANCE_SECONDS)) as response:
                rows = json.loads(response.read().decode("utf-8")).get("balance_infos") or []
        except (OSError, ValueError, AttributeError):  # HTTPError、URLError、超时都是 OSError
            return ""
        return "，".join(f"{'¥' if row.get('currency') == 'CNY' else '$'}{row.get('total_balance')}" for row in rows)
