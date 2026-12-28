"""DeepSeek 的带工具对话（Chat Completions，流式）。只给企业智能体用，没有接联网搜索和看图。

- 直接连，不走容器里的代理：那个代理只给 OpenAI、Hunter、Snov 用，DeepSeek 在国内。
- 它想的内容（``reasoning_content``）不给员工看，同一问的下一轮原样交回去；隔一问的不入库，交空的。
- 思考强度只有 none、low、high、max。想的字数和答的字数共用一个上限，所以想得多就多给。
"""
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .base import LLMError
from .chat import AssistantMessage, ChatMessage, ChatRequest, ChatResponse, ToolCall, ToolMessage, UserMessage
from .openai import ApiClient
from .streaming import Take, stream

DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
THINKING_ROOM = {"none": 0, "low": 4000, "high": 12_000, "max": 28_000}
BALANCE_SECONDS = 8  # 查余额是给页面看的，查不到就算了，不让人久等
ENDINGS = {"length": ("TRUNCATED", "回答没有写完：太长了。"), "content_filter": ("REFUSED", "模型拒绝回答。")}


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


class DeepSeekClient(ApiClient):
    company = "DeepSeek"

    def _open(self, request, timeout):
        return DIRECT.open(request, timeout=timeout)

    def _http_error(self, exc: urllib.error.HTTPError) -> tuple[LLMError, bool]:
        if exc.code == 402:
            return LLMError("QUOTA_EXCEEDED", "DeepSeek 余额不足，请到 DeepSeek 后台充值。"), False
        error, temporary = super()._http_error(exc)
        if exc.code == 400 and "supported api model" in str(error).lower():
            return LLMError("MODEL_NOT_FOUND", f"型号 {self.model_name!r} 不能用：{error}"), False
        return error, temporary

    def chat(self, request: ChatRequest, on_text: Callable[[str], None] | None = None) -> ChatResponse:
        payload = build_payload(request, model=self.model_name, reasoning_effort=self.reasoning_effort)
        return stream(self, request, path="/chat/completions", payload=payload, reader=lambda: _reader(self.model_name), on_text=on_text)

    def balance(self) -> str:
        """还剩多少钱，写成给人看的；查不到就是空的。"""
        request = urllib.request.Request(f"{self.base_url}/user/balance", headers={"Authorization": f"Bearer {self.api_key}"})
        try:
            with self._open(request, timeout=min(self.timeout, BALANCE_SECONDS)) as response:
                rows = json.loads(response.read().decode("utf-8")).get("balance_infos") or []
        except (OSError, ValueError, AttributeError):  # HTTPError、URLError、超时都是 OSError
            return ""
        return "，".join(f"{'¥' if row.get('currency') == 'CNY' else '$'}{row.get('total_balance')}" for row in rows)
