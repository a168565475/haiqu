"""OpenAI Responses 接口的带工具对话（流式）。

不用 Chat Completions：2026-12-24 实测 gpt-6.2-sol 在那边一带工具就报与 reasoning_effort 冲突。
固定 ``store: false``，不让 OpenAI 留存对话；推理内容以加密形式随 ``raw`` 带回，下一轮原样交回去。
"""
import http.client
import json
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .base import QUOTA_CODES, LLMError, LLMFile
from .chat import AssistantMessage, ChatMessage, ChatRequest, ChatResponse, ToolCall, ToolMessage, UserMessage

FINAL_EVENTS = {"response.completed", "response.incomplete", "response.failed"}
_now = time.monotonic


def _input_part(f: LLMFile) -> dict[str, Any]:
    """Responses API 的附件：图片用 input_image，PDF 用 input_file。"""
    if f.mime_type.startswith("image/"):
        return {"type": "input_image", "image_url": f.data_url()}
    return {"type": "input_file", "filename": f.filename, "file_data": f.data_url()}


def _input_items(messages: tuple[ChatMessage, ...]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for message in messages:
        if isinstance(message, UserMessage):
            items.append({"role": "user", "content": [*(_input_part(file) for file in message.files), {"type": "input_text", "text": message.text}]
                          if message.files else message.text})
        elif isinstance(message, ToolMessage):
            items.append({"type": "function_call_output", "call_id": message.call_id, "output": message.output})
        elif message.raw:
            items.extend(message.raw)
        else:
            if message.text:
                items.append({"role": "assistant", "content": message.text})
            items.extend({"type": "function_call", "call_id": call.id, "name": call.name, "arguments": call.arguments}
                         for call in message.tool_calls)
    return items


def build_payload(request: ChatRequest, *, model: str, reasoning_effort: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model, "instructions": request.system, "input": _input_items(request.messages),
        "stream": True, "store": False, "include": ["reasoning.encrypted_content"],
        "max_output_tokens": request.max_tokens,
    }
    if request.tools:
        # 非严格模式：可选参数不用写成“可为空”；参数由工具层自己校验。
        payload["tools"] = [{"type": "function", "name": tool.name, "description": tool.description,
                             "parameters": tool.parameters, "strict": False} for tool in request.tools]
    if reasoning_effort:
        payload["reasoning"] = {"effort": reasoning_effort}
    return payload


def parse_final(event: dict[str, Any], *, model: str) -> tuple[AssistantMessage, dict[str, Any]]:
    body = event.get("response") or {}
    if event["type"] == "response.failed":
        error = body.get("error") or {}
        if error.get("code") in QUOTA_CODES:
            raise LLMError("QUOTA_EXCEEDED", "OpenAI 额度已用完，请到 OpenAI 后台充值。")
        raise LLMError("MODEL_FAILED", f"OpenAI 没有答完：{str(error.get('message') or '原因不明')[:300]}")
    if event["type"] == "response.incomplete":
        reason = (body.get("incomplete_details") or {}).get("reason", "")
        raise LLMError("TRUNCATED" if reason == "max_output_tokens" else "INCOMPLETE", f"回答没有写完：{reason or '原因不明'}")
    texts, calls = [], []
    output = [item for item in body.get("output") or [] if isinstance(item, dict)]
    for item in output:
        if item.get("type") == "function_call":
            calls.append(ToolCall(str(item.get("call_id") or ""), str(item.get("name") or ""), str(item.get("arguments") or "")))
        elif item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "refusal":
                    raise LLMError("REFUSED", "模型拒绝回答。")
                if part.get("type") == "output_text":
                    texts.append(part.get("text") or "")
    return AssistantMessage("".join(texts), tuple(calls), tuple(output)), {**body, "model": body.get("model") or model}


def stream_chat(client, request: ChatRequest, on_text: Callable[[str], None] | None = None) -> ChatResponse:
    """``client`` 是 OpenAIClient。没出文字前遇到临时错误会重试；出过文字就不重试，避免拼出两份回答。"""
    from .openai import RETRY_DELAYS

    payload = build_payload(request, model=client.model_name, reasoning_effort=client.reasoning_effort)
    http_request = urllib.request.Request(
        f"{client.base_url}/responses", data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {client.api_key}", "Content-Type": "application/json"},
    )
    started = _now()
    first_text_ms = None
    last_error = LLMError("UNKNOWN")
    for attempt in range(len(RETRY_DELAYS) + 1):
        if attempt:
            client._sleep(RETRY_DELAYS[attempt - 1])
        try:
            left = request.timeout - (_now() - started)
            if left <= 0:
                raise LLMError("TIMEOUT", "OpenAI 太久没有答完。")
            with urllib.request.urlopen(http_request, timeout=min(client.timeout, left)) as response:
                for line in response:
                    if _now() - started > request.timeout:
                        raise LLMError("TIMEOUT", "OpenAI 太久没有答完。")
                    if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]":
                        continue
                    event = json.loads(line[5:])
                    if event.get("type") == "response.output_text.delta" and event.get("delta"):
                        if first_text_ms is None:
                            first_text_ms = int((_now() - started) * 1000)
                        if on_text:
                            on_text(event["delta"])
                    elif event.get("type") in FINAL_EVENTS:
                        message, body = parse_final(event, model=client.model_name)
                        usage = body.get("usage") or {}
                        return ChatResponse(
                            message=message, model=body["model"], input_tokens=int(usage.get("input_tokens") or 0),
                            output_tokens=int(usage.get("output_tokens") or 0),
                            cached_tokens=int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0),
                            latency_ms=int((_now() - started) * 1000), first_text_ms=first_text_ms,
                            raw={"id": body.get("id", "")},
                        )
            last_error = LLMError("STREAM_INTERRUPTED", "OpenAI 的回答中途断了。")
        except urllib.error.HTTPError as exc:
            last_error, temporary = client._http_error(exc)
            if not temporary:
                raise last_error from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, http.client.HTTPException) as exc:
            reason = getattr(exc, "reason", exc)
            last_error = LLMError("CONNECTION_FAILED", f"连不上 OpenAI（{type(reason).__name__}）。")
        except ValueError:
            raise LLMError("BAD_RESPONSE", "OpenAI 返回的内容不是 JSON。") from None
        if first_text_ms is not None:
            raise LLMError("STREAM_INTERRUPTED", "OpenAI 的回答中途断了。")
    raise last_error
