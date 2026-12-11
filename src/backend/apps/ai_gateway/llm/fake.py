from collections.abc import Callable
from typing import Any

from .base import LLMError, LLMRequest, LLMResponse, missing_required_keys, WebSearchOptions

Responder = dict[str, Any] | Callable[[LLMRequest], dict[str, Any]]


class FakeLLMClient:
    """按任务名返回预设结果的假模型，不访问网络。

    未预设的任务抛出 ``LLMError("FAKE_NOT_SCRIPTED")``，避免测试悄悄通过。
    """

    model_name = "fake-llm"

    def __init__(self, responses: dict[str, Responder] | None = None):
        self.responses: dict[str, Responder] = dict(responses or {})
        self.calls: list[LLMRequest] = []
        self.search_sources: list[str] | None = None
        self.search_options: list[WebSearchOptions] = []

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

    def search_json(self, request: LLMRequest, options: WebSearchOptions) -> LLMResponse:
        """看过的网址默认 = 结果里所有 website 字段（测试可用 search_sources 指定）。"""
        response = self.complete_json(request)
        sources = self.search_sources if self.search_sources is not None else _websites(response.data)
        self.search_options.append(options)
        return LLMResponse(data=response.data, model=self.model_name, raw={"search_calls": 1, "sources": list(sources)})


def _websites(value) -> list[str]:
    if isinstance(value, dict):
        return [v for k, v in value.items() if k == "website" and isinstance(v, str)] + \
            [url for k, v in value.items() if k != "website" for url in _websites(v)]
    if isinstance(value, list):
        return [url for item in value for url in _websites(item)]
    return []
