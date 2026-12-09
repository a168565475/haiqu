from collections.abc import Callable
from typing import Any

from .base import LLMError, LLMRequest, LLMResponse, missing_required_keys

Responder = dict[str, Any] | Callable[[LLMRequest], dict[str, Any]]


class FakeLLMClient:
    """按任务名返回预设结果的假模型，不访问网络。

    未预设的任务抛出 ``LLMError("FAKE_NOT_SCRIPTED")``，避免测试悄悄通过。
    """

    model_name = "fake-llm"

    def __init__(self, responses: dict[str, Responder] | None = None):
        self.responses: dict[str, Responder] = dict(responses or {})
        self.calls: list[LLMRequest] = []

    def script(self, task: str, responder: Responder) -> None:
        self.responses[task] = responder

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        responder = self.responses.get(request.task)
        if responder is None:
            raise LLMError("FAKE_NOT_SCRIPTED", f"FakeLLMClient 未预设任务 {request.task}")
        data = responder(request) if callable(responder) else dict(responder)
        if missing_required_keys(request.schema, data):
            raise LLMError("SCHEMA_MISMATCH")
        return LLMResponse(data=data, model=self.model_name)
