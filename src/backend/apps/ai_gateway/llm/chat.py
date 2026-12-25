"""带工具的多轮对话：中立的消息格式，由各供应商的适配器转换。

``AssistantMessage.raw`` 是供应商原样返回的内容（含加密的推理），只在同一问的几轮之间带回，不入库、不跨问使用。
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from .base import LLMError, LLMFile


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # 模型给的原文，不保证是合法 JSON


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class UserMessage:
    text: str
    files: tuple[LLMFile, ...] = ()  # 原样发给模型的 PDF、图片


@dataclass(frozen=True)
class AssistantMessage:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    raw: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class ToolMessage:
    call_id: str
    output: str


ChatMessage = UserMessage | AssistantMessage | ToolMessage


@dataclass(frozen=True)
class ChatRequest:
    task: str
    system: str
    messages: tuple[ChatMessage, ...]
    tools: tuple[ToolSpec, ...] = ()
    prompt_version: str = ""
    max_tokens: int = 4000
    timeout: float = 60  # 整次调用最多等这么久，不只是单次读取


@dataclass(frozen=True)
class ChatResponse:
    message: AssistantMessage
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    latency_ms: int = 0
    first_text_ms: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class ChatCancelled(Exception):
    """``on_text`` 里抛出它就中断这次回答。供应商不会再给用量，按字数估一个，免得停止的不算钱。"""

    input_tokens = 0
    output_tokens = 0
    cost_usd = None


def estimate_tokens(request: ChatRequest, answered: str) -> tuple[int, int]:
    """中文约 0.7 个 token 一个字，只用来估中断的那次。"""
    sent = len(request.system) + sum(len(str(tool.parameters)) + len(tool.description) for tool in request.tools)
    for message in request.messages:
        sent += len(getattr(message, "text", "")) + len(getattr(message, "output", ""))
        sent += sum(len(call.arguments) for call in getattr(message, "tool_calls", ()))
    return int(sent * 0.7), int(len(answered) * 0.7)


class ChatClient(Protocol):
    def chat(self, request: ChatRequest, on_text: Callable[[str], None] | None = None) -> ChatResponse: ...


class FakeChatClient:
    """按顺序返回预设回答，不访问网络。预设用完时报错，避免测试悄悄通过。"""

    model_name = "fake-chat"

    def __init__(self, responses=()):
        self.responses = list(responses)
        self.calls: list[ChatRequest] = []

    def chat(self, request: ChatRequest, on_text=None) -> ChatResponse:
        self.calls.append(request)
        if not self.responses:
            raise LLMError("FAKE_NOT_SCRIPTED", "FakeChatClient 的预设回答用完了")
        answer = self.responses.pop(0)
        if isinstance(answer, Exception):
            raise answer
        message = answer(request) if callable(answer) else answer
        if message.text and on_text:
            on_text(message.text)
        return ChatResponse(message=message, model=self.model_name, input_tokens=100, output_tokens=20, latency_ms=1)
