"""OpenAI Responses 接口的带工具对话（流式）。

不用 Chat Completions：2026-12-24 实测 gpt-6.2-sol 在那边一带工具就报与 reasoning_effort 冲突。
固定 ``store: false``，不让 OpenAI 留存对话；推理内容以加密形式随 ``raw`` 带回，下一轮原样交回去。
"""
from collections.abc import Callable
from typing import Any

from .base import QUOTA_CODES, LLMError, LLMFile
from .chat import AssistantMessage, ChatMessage, ChatRequest, ChatResponse, ToolCall, ToolMessage, UserMessage
from .streaming import Take, stream

FINAL_EVENTS = {"response.completed", "response.incomplete", "response.failed"}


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


def _reader(model: str) -> Take:
    def take(event: dict[str, Any]) -> str | ChatResponse:
        if event.get("type") == "response.output_text.delta":
            return event.get("delta") or ""
        if event.get("type") not in FINAL_EVENTS:
            return ""
        message, body = parse_final(event, model=model)
        usage = body.get("usage") or {}
        return ChatResponse(
            message=message, model=body["model"], input_tokens=int(usage.get("input_tokens") or 0), output_tokens=int(usage.get("output_tokens") or 0),
            cached_tokens=int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0), raw={"id": body.get("id", "")})

    return take


def stream_chat(client, request: ChatRequest, on_text: Callable[[str], None] | None = None) -> ChatResponse:
    """``client`` 是 OpenAIClient。"""
    payload = build_payload(request, model=client.model_name, reasoning_effort=client.reasoning_effort)
    return stream(client, request, path="/responses", payload=payload, reader=lambda: _reader(client.model_name), on_text=on_text)
