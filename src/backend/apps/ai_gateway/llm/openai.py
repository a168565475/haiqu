"""OpenAI 模型适配器（Chat Completions + JSON Schema 结构化输出）。

- 只用 Python 标准库发请求，不新增依赖。
- 地址可配置（OUTREACH_OPENAI_BASE_URL），以后换成 Azure OpenAI 或代理只改配置。
- 临时错误（限流、服务端 5xx、超时、断网）自动重试 2 次；额度用完、密钥错误、请求格式错误不重试。
- 错误信息里不包含密钥和提示词内容。
"""
import json
import socket
import time
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings

from .base import LLMError, LLMRequest, LLMResponse, missing_required_keys

RETRY_DELAYS = (1.0, 4.0)
TEMPORARY_STATUS = {408, 409, 429, 500, 502, 503, 504}


def _error_code_from_body(body: bytes) -> tuple[str, str]:
    try:
        error = json.loads(body.decode("utf-8", "replace")).get("error") or {}
    except (ValueError, AttributeError):
        return "", ""
    return str(error.get("code") or error.get("type") or ""), str(error.get("message") or "")[:300]


class OpenAIClient:
    def __init__(self, *, api_key: str | None = None, model: str | None = None, base_url: str | None = None,
                 timeout: float | None = None, reasoning_effort: str = "", sleep=time.sleep):
        self.api_key = api_key if api_key is not None else settings.OUTREACH_OPENAI_API_KEY
        self.model_name = model if model is not None else settings.OUTREACH_OPENAI_MODEL
        self.base_url = (base_url or settings.OUTREACH_OPENAI_BASE_URL).rstrip("/")
        self.timeout = timeout or settings.OUTREACH_OPENAI_TIMEOUT
        self.reasoning_effort = (reasoning_effort or "").strip()
        self._sleep = sleep
        if not self.api_key:
            raise LLMError("NOT_CONFIGURED", "还没有填 API Key：请在「获客 → AI 模型设置」里粘贴 OpenAI 的 Key。")
        if not self.model_name:
            raise LLMError("NOT_CONFIGURED", "还没有选型号：请在「获客 → AI 模型设置」里选择。")

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        last_error = LLMError("UNKNOWN")
        for attempt in range(len(RETRY_DELAYS) + 1):
            if attempt:
                self._sleep(RETRY_DELAYS[attempt - 1])
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                code, message = _error_code_from_body(exc.read())
                if code == "insufficient_quota":
                    raise LLMError("QUOTA_EXCEEDED", "OpenAI 额度已用完，请到 OpenAI 后台充值。") from None
                if exc.code == 401:
                    raise LLMError("AUTH_FAILED", "OpenAI API Key 无效或已被停用。") from None
                if exc.code == 404:
                    raise LLMError("MODEL_NOT_FOUND", f"模型 {self.model_name!r} 不存在或当前账号不能用：{message}") from None
                if exc.code == 400 and "reasoning" in (code + message).lower():
                    raise LLMError("REASONING_UNSUPPORTED", f"这个型号不支持当前的推理强度设置：{message}") from None
                if exc.code not in TEMPORARY_STATUS:
                    raise LLMError(f"HTTP_{exc.code}", message or f"OpenAI 返回 {exc.code}") from None
                last_error = LLMError(f"HTTP_{exc.code}", message or f"OpenAI 返回 {exc.code}")
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
                reason = getattr(exc, "reason", exc)
                last_error = LLMError("CONNECTION_FAILED", f"连不上 OpenAI（{type(reason).__name__}）。")
            except ValueError:
                raise LLMError("BAD_RESPONSE", "OpenAI 返回的内容不是 JSON。") from None
        raise last_error

    def list_models(self) -> list[str]:
        """当前账号能用的模型名（只用于配置时挑选型号）。"""
        request = urllib.request.Request(f"{self.base_url}/models", headers={"Authorization": f"Bearer {self.api_key}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            code, message = _error_code_from_body(exc.read())
            raise LLMError("AUTH_FAILED" if exc.code == 401 else f"HTTP_{exc.code}", message or f"OpenAI 返回 {exc.code}") from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            raise LLMError("CONNECTION_FAILED", f"连不上 OpenAI（{type(getattr(exc, 'reason', exc)).__name__}）。") from None
        return sorted(item.get("id", "") for item in body.get("data", []) if item.get("id"))

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        # 严格模式要求 schema 声明 additionalProperties: false；否则用非严格模式，再由下面检查必填字段。
        strict = request.schema.get("additionalProperties") is False
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": request.task.replace(".", "_")[:64] or "result", "schema": request.schema, "strict": strict},
            },
            "max_completion_tokens": request.max_tokens,
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        started = time.monotonic()
        body = self._post("/chat/completions", payload)
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            choice = body["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError):
            raise LLMError("BAD_RESPONSE", "OpenAI 返回格式不符合预期。") from None
        if message.get("refusal"):
            raise LLMError("REFUSED", "模型拒绝回答。")
        if choice.get("finish_reason") == "length":
            raise LLMError("TRUNCATED", "输出超过长度上限被截断，请调大 max_tokens。")
        try:
            data = json.loads(message.get("content") or "")
        except ValueError:
            raise LLMError("BAD_RESPONSE", "模型输出不是合法 JSON。") from None
        if not isinstance(data, dict):
            raise LLMError("SCHEMA_MISMATCH", "模型输出不是 JSON 对象。")
        missing = missing_required_keys(request.schema, data)
        if missing:
            raise LLMError("SCHEMA_MISMATCH", f"模型输出缺少字段：{', '.join(missing)}")
        usage = body.get("usage") or {}
        return LLMResponse(
            data=data, model=body.get("model") or self.model_name,
            input_tokens=int(usage.get("prompt_tokens") or 0), output_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=latency_ms, raw={"id": body.get("id", ""), "finish_reason": choice.get("finish_reason", "")},
        )
