"""OpenAI 模型适配器（Chat Completions + JSON Schema 结构化输出）。

- 只用 Python 标准库发请求，不新增依赖。
- 地址可配置（OUTREACH_OPENAI_BASE_URL），以后换成 Azure OpenAI 或代理只改配置。
- 临时错误（限流、服务端 5xx、超时、断网）自动重试 2 次；额度用完、密钥错误、请求格式错误不重试。
- 联网搜索用后台模式：先提交（几秒返回），再每隔几秒问一次结果。连接都很短，代理断长连接也不影响；
  问结果时断线只是再问一次，不会让 OpenAI 重新搜（重新扣费）。
- 错误信息里不包含密钥和提示词内容。
- 带工具的多轮对话在 ``openai_chat.py``。
"""
import http.client
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from django.conf import settings

from .base import QUOTA_CODES, LLMError, LLMFile, LLMRequest, LLMResponse, WebSearchOptions, missing_required_keys
from .chat import ChatRequest, ChatResponse
from .openai_chat import _input_part, stream_chat
from .streaming import RETRY_DELAYS

SEARCH_TIMEOUT = 240.0  # 后台模式不能用时，直接等结果最多等这么久
SEARCH_DEADLINE = 600.0  # 后台搜索最多等 10 分钟，到了就取消（要比 outreach 搜索的 STUCK_AFTER 15 分钟短）
SEARCH_POLL_DELAYS = (2.0, 3.0, 5.0)  # 问结果的间隔，之后一直 5 秒
SEARCH_RUNNING = {"queued", "in_progress"}
TEMPORARY_STATUS = {408, 409, 429, 500, 502, 503, 504}


def _error_code_from_body(body: bytes) -> tuple[str, str]:
    try:
        error = json.loads(body.decode("utf-8", "replace")).get("error") or {}
    except (ValueError, AttributeError):
        return "", ""
    return str(error.get("code") or error.get("type") or ""), str(error.get("message") or "")[:300]


class ApiClient:
    """各家共用的：Key、地址、错误怎么认、列型号。"""

    company = ""

    def __init__(self, *, api_key: str, model: str, base_url: str, timeout: float | None = None, reasoning_effort: str = "", sleep=time.sleep):
        self.api_key = api_key
        self.model_name = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout or settings.OUTREACH_OPENAI_TIMEOUT
        self.reasoning_effort = (reasoning_effort or "").strip()
        self._sleep = sleep
        if not self.api_key:
            raise LLMError("NOT_CONFIGURED", f"还没有填 API Key：请在「系统配置 → AI 模型」里粘贴 {self.company} 的 Key。")
        if not self.model_name:
            raise LLMError("NOT_CONFIGURED", "还没有选型号：请在「系统配置 → AI 模型」里选择。")

    def _open(self, request, timeout):
        return urllib.request.urlopen(request, timeout=timeout)

    def _unreachable(self, exc: Exception) -> LLMError:
        return LLMError("CONNECTION_FAILED", f"连不上 {self.company}（{type(getattr(exc, 'reason', exc)).__name__}）。")

    def _http_error(self, exc: urllib.error.HTTPError) -> tuple[LLMError, bool]:
        """换成我们的错误码；第二个值表示是不是临时错误（可以重试）。"""
        code, message = _error_code_from_body(exc.read())
        if code in QUOTA_CODES:
            return LLMError("QUOTA_EXCEEDED", f"{self.company} 额度已用完，请到 {self.company} 后台充值。"), False
        if exc.code == 401:
            return LLMError("AUTH_FAILED", f"{self.company} 的 API Key 无效或已被停用。"), False
        if exc.code == 404:
            return LLMError("MODEL_NOT_FOUND", f"模型 {self.model_name!r} 不存在或当前账号不能用：{message}"), False
        if exc.code == 400 and "reasoning" in (code + message).lower():
            return LLMError("REASONING_UNSUPPORTED", f"这个型号不支持当前的推理强度设置：{message}"), False
        return LLMError(f"HTTP_{exc.code}", message or f"{self.company} 返回 {exc.code}"), exc.code in TEMPORARY_STATUS

    def _post(self, path: str, payload: dict[str, Any], timeout: float | None = None, read=lambda response: response.read()) -> dict[str, Any]:
        """``read`` 是怎么收：要等好几分钟的，自己看着时间收。"""
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        last_error = LLMError("UNKNOWN")
        for attempt in range(len(RETRY_DELAYS) + 1):
            if attempt:
                self._sleep(RETRY_DELAYS[attempt - 1])
            try:
                with self._open(request, timeout=timeout or self.timeout) as response:
                    return json.loads(read(response).decode("utf-8"))
            except urllib.error.HTTPError as exc:
                last_error, temporary = self._http_error(exc)
                if not temporary:
                    raise last_error from None
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
                last_error = self._unreachable(exc)
            except ValueError:
                raise LLMError("BAD_RESPONSE", f"{self.company} 返回的内容不是 JSON。") from None
        raise last_error

    def list_models(self) -> list[str]:
        """当前账号能用的模型名（只用于配置时挑选型号）。"""
        request = urllib.request.Request(f"{self.base_url}/models", headers={"Authorization": f"Bearer {self.api_key}"})
        try:
            with self._open(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            error, _ = self._http_error(exc)
            raise (LLMError("HTTP_404", "接口地址不对，没有找到型号列表。") if error.code == "MODEL_NOT_FOUND" else error) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            raise self._unreachable(exc) from None
        return sorted(item.get("id", "") for item in body.get("data", []) if item.get("id"))


class OpenAIClient(ApiClient):
    company = "OpenAI"

    def __init__(self, *, api_key: str | None = None, model: str | None = None, base_url: str | None = None, **options):
        super().__init__(api_key=api_key if api_key is not None else settings.OUTREACH_OPENAI_API_KEY,
                         model=model if model is not None else settings.OUTREACH_OPENAI_MODEL,
                         base_url=base_url or settings.OUTREACH_OPENAI_BASE_URL, **options)

    def chat(self, request: ChatRequest, on_text=None) -> ChatResponse:
        return stream_chat(self, request, on_text)

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        # 严格模式要求 schema 声明 additionalProperties: false；否则用非严格模式，再由下面检查必填字段。
        strict = request.schema.get("additionalProperties") is False
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user if not request.files else [
                    {"type": "text", "text": request.user},
                    *(_chat_part(f) for f in request.files),
                ]},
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
            cached_tokens=int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
            latency_ms=latency_ms, raw={"id": body.get("id", ""), "finish_reason": choice.get("finish_reason", "")},
        )

    def search_json(self, request: LLMRequest, options: WebSearchOptions) -> LLMResponse:
        """Responses API + 联网搜索（web_search 工具），结果按 JSON Schema 输出。

        搜索次数按返回的 web_search_call（动作为 search）计；看过的网址 = 搜索来源 + 引用。
        如果这个型号不接受「必须搜索 + 结构化输出」的组合，退一步：搜索可选、从正文里解析 JSON。
        """
        tool: dict[str, Any] = {"type": "web_search"}
        if options.blocked_domains:
            tool["filters"] = {"blocked_domains": list(options.blocked_domains)[:100]}
        if options.country:
            tool["user_location"] = {"type": "approximate", "country": options.country.upper()}
        payload: dict[str, Any] = {
            "model": self.model_name, "instructions": request.system, "tools": [tool],
            "input": request.user if not request.files else [{"role": "user", "content": [
                {"type": "input_text", "text": request.user},
                *(_input_part(f) for f in request.files),
            ]}],
            "tool_choice": "required", "include": ["web_search_call.action.sources"],
            "max_output_tokens": request.max_tokens,
            "text": {"format": {"type": "json_schema", "name": request.task.replace(".", "_")[:64] or "result",
                                "schema": request.schema, "strict": request.schema.get("additionalProperties") is False}},
        }
        if self.reasoning_effort:
            # 联网搜索要求推理强度高于 minimal
            payload["reasoning"] = {"effort": "low" if self.reasoning_effort in {"none", "minimal"} else self.reasoning_effort}
        started = time.monotonic()
        body = self._start_search({**payload, "background": True})
        if body.get("status") in SEARCH_RUNNING:
            body = self._wait_search(str(body.get("id") or ""), payload["include"], options.seconds or SEARCH_DEADLINE)
        latency_ms = int((time.monotonic() - started) * 1000)
        if body.get("status") == "failed":
            error = body.get("error") or {}
            code, message = str(error.get("code") or ""), str(error.get("message") or "")[:300]
            if code in QUOTA_CODES:
                raise LLMError("QUOTA_EXCEEDED", "OpenAI 额度已用完，请到 OpenAI 后台充值。")
            raise LLMError("SEARCH_FAILED", f"OpenAI 搜索失败：{message or code or '原因不明'}")
        if body.get("status") == "cancelled":
            raise LLMError("CANCELLED", "搜索被取消了。")
        return parse_search_response(body, request, model=self.model_name, latency_ms=latency_ms)

    def _start_search(self, payload: dict[str, Any]) -> dict[str, Any]:
        """提交搜索。这个型号不接受某个设置（400）时退一步再交：
        不支持后台模式就直接等结果；不接受「必须搜索 + 结构化输出」就改成搜索可选、从正文里解析 JSON。"""
        timeout = self.timeout if payload.get("background") else max(self.timeout, SEARCH_TIMEOUT)
        try:
            return self._post("/responses", payload, timeout=timeout)
        except LLMError as exc:
            message = str(exc).lower()
            if exc.code != "HTTP_400" or "reasoning" in message:
                raise
            if payload.get("background") and "background" in message:
                return self._start_search({key: value for key, value in payload.items() if key != "background"})
            if "text" in payload:
                return self._start_search({**{key: value for key, value in payload.items() if key != "text"},
                                           "tool_choice": "auto"})
            raise

    def _wait_search(self, response_id: str, include: list[str], deadline: float) -> dict[str, Any]:
        """每隔几秒问一次后台搜索的结果；问的时候断线、限流就下次再问。超过 ``deadline`` 秒取消。"""
        if not response_id:
            raise LLMError("BAD_RESPONSE", "OpenAI 没有返回搜索编号。")
        path = f"/responses/{urllib.parse.quote(response_id, safe='')}"
        query = urllib.parse.urlencode([("include[]", item) for item in include])
        started, waited, polls = time.monotonic(), 0.0, 0
        while waited < deadline and time.monotonic() - started < deadline:
            delay = SEARCH_POLL_DELAYS[min(polls, len(SEARCH_POLL_DELAYS) - 1)]
            self._sleep(delay)
            waited += delay
            polls += 1
            body = self._poll(f"{path}?{query}" if query else path)
            if body is not None and body.get("status") not in SEARCH_RUNNING:
                return body
        try:
            self._post(f"{path}/cancel", {}, timeout=self.timeout)
        except LLMError:
            pass  # 取消不了也不管：结果不会再用
        raise LLMError("TIMEOUT", f"搜索 {f'{int(deadline // 60)} 分钟' if deadline >= 60 else f'{int(deadline)} 秒'}还没有完成，已取消。")

    def _poll(self, path: str) -> dict[str, Any] | None:
        """问一次结果；连不上、限流、服务端临时出错返回 None（下次再问），密钥错误等直接报错。"""
        request = urllib.request.Request(f"{self.base_url}{path}", headers={"Authorization": f"Bearer {self.api_key}"})
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 30)) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in TEMPORARY_STATUS:
                return None
            code, message = _error_code_from_body(exc.read())
            raise LLMError("AUTH_FAILED" if exc.code == 401 else f"HTTP_{exc.code}",
                           message or f"OpenAI 返回 {exc.code}") from None
        except (OSError, http.client.HTTPException, ValueError):
            return None


def _chat_part(f: LLMFile) -> dict[str, Any]:
    """Chat Completions 的附件：图片用 image_url，PDF 用 file。"""
    if f.mime_type.startswith("image/"):
        return {"type": "image_url", "image_url": {"url": f.data_url()}}
    return {"type": "file", "file": {"filename": f.filename, "file_data": f.data_url()}}


def parse_search_response(body: dict[str, Any], request: LLMRequest, *, model: str, latency_ms: int = 0) -> LLMResponse:
    if body.get("status") == "incomplete":
        reason = (body.get("incomplete_details") or {}).get("reason", "")
        raise LLMError("TRUNCATED" if reason == "max_output_tokens" else "INCOMPLETE", f"搜索没有完成：{reason or '原因不明'}")
    calls, sources, texts = 0, [], []
    for item in body.get("output") or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "web_search_call":
            action = item.get("action") or {}
            if action.get("type", "search") == "search":
                calls += 1
            for source in action.get("sources") or []:
                url = source.get("url") if isinstance(source, dict) else None
                if isinstance(url, str):
                    sources.append(url)
        elif item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "refusal":
                    raise LLMError("REFUSED", "模型拒绝回答。")
                if part.get("type") != "output_text":
                    continue
                texts.append(part.get("text") or "")
                for note in part.get("annotations") or []:
                    if note.get("type") == "url_citation" and isinstance(note.get("url"), str):
                        sources.append(note["url"])
    text = "".join(texts).strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        data = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        try:
            data = json.loads(text[start:end + 1]) if start >= 0 < end else None
        except ValueError:
            data = None
    if not isinstance(data, dict):
        raise LLMError("BAD_RESPONSE", "搜索结果不是 JSON 对象。")
    missing = missing_required_keys(request.schema, data)
    if missing:
        raise LLMError("SCHEMA_MISMATCH", f"模型输出缺少字段：{', '.join(missing)}")
    usage = body.get("usage") or {}
    return LLMResponse(
        data=data, model=body.get("model") or model, input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        cached_tokens=int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0), latency_ms=latency_ms,
        raw={"id": body.get("id", ""), "search_calls": calls, "sources": list(dict.fromkeys(sources))},
    )
