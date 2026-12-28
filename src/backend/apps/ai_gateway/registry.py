"""按配置选择模型与知识库实现。

真实供应商：openai（M3）；deepseek 给企业智能体用，获客换过去以后除了要上网搜的都用它（writing.py）。未实现的供应商名直接报配置错误，
不静默退回 fake，避免生产环境误以为在调用真实模型。
"""
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .kb.base import KnowledgeBaseClient
from .kb.fake import FakeKnowledgeBaseClient
from .kb.obsidian import ObsidianKnowledgeBaseClient
import time

from .llm.base import LLMClient, LLMError, LLMRequest, LLMResponse, WebSearchOptions
from .llm.chat import ChatCancelled, ChatClient, ChatRequest, ChatResponse, estimate_tokens
from .llm.deepseek import DeepSeekClient
from .llm.fake import FakeLLMClient
from .llm.openai import OpenAIClient

LLM_PROVIDERS = {"fake": FakeLLMClient, "openai": OpenAIClient}
KB_PROVIDERS = {
    "fake": FakeKnowledgeBaseClient,
    "obsidian": lambda: ObsidianKnowledgeBaseClient(settings.OUTREACH_KB_DIR, include_drafts=settings.OUTREACH_KB_INCLUDE_DRAFTS),
}


class LoggedLLMClient:
    """包装任意模型客户端，每次调用写一条调用记录（用量、耗时、成败、用的哪个 Key、估算花费），不记录提示词内容。"""

    def __init__(self, inner: LLMClient, provider: str, *, api_key=None, cost=None):
        self.inner = inner
        self.provider = provider
        self.api_key = api_key
        self._cost = cost or (lambda input_tokens, output_tokens, cached_tokens=0: None)

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        return self._logged(request, lambda: self.inner.complete_json(request))

    def search_json(self, request: LLMRequest, options: WebSearchOptions) -> LLMResponse:
        search = getattr(self.inner, "search_json", None)
        if search is None:
            raise LLMError("SEARCH_UNSUPPORTED", "当前模型供应商不支持联网搜索。")
        # DeepSeek 搜索不另收钱，按次的价只算 OpenAI 的
        return self._logged(request, lambda: search(request, options), price_per_call=None if self.provider == "deepseek" else options.price_per_call)

    def chat(self, request: ChatRequest, on_text=None) -> ChatResponse:
        pieces: list[str] = []

        def collect(piece: str):
            pieces.append(piece)
            if on_text:
                on_text(piece)

        started = time.monotonic()
        try:
            return self._logged(request, lambda: self.inner.chat(request, collect))
        except ChatCancelled as exc:
            from .models import LLMCallLog

            exc.input_tokens, exc.output_tokens = estimate_tokens(request, "".join(pieces))
            exc.cost_usd = self._cost(exc.input_tokens, exc.output_tokens, 0)
            LLMCallLog.objects.create(
                provider=self.provider, model=getattr(self.inner, "model_name", ""), task=request.task, prompt_version=request.prompt_version,
                succeeded=False, error_code="CANCELLED", input_tokens=exc.input_tokens, output_tokens=exc.output_tokens,
                latency_ms=int((time.monotonic() - started) * 1000), api_key=self.api_key, cost_usd=exc.cost_usd)
            raise

    def _logged(self, request: LLMRequest | ChatRequest, call, price_per_call=None):
        from .models import LLMCallLog

        started = time.monotonic()
        model = getattr(self.inner, "model_name", "")
        try:
            response = call()
        except LLMError as exc:
            LLMCallLog.objects.create(
                provider=self.provider, model=model, task=request.task, prompt_version=request.prompt_version,
                succeeded=False, error_code=exc.code[:50], latency_ms=int((time.monotonic() - started) * 1000),
                api_key=self.api_key,
            )
            raise
        search_calls = int(response.raw.get("search_calls") or 0)
        cost = self._cost(response.input_tokens, response.output_tokens, response.cached_tokens)
        if search_calls and price_per_call is not None:
            cost = (cost or 0) + search_calls * price_per_call
        LLMCallLog.objects.create(
            provider=self.provider, model=response.model[:100], task=request.task, prompt_version=request.prompt_version,
            succeeded=True, input_tokens=response.input_tokens, output_tokens=response.output_tokens,
            cached_tokens=response.cached_tokens,
            latency_ms=response.latency_ms or int((time.monotonic() - started) * 1000),
            api_key=self.api_key, cost_usd=cost, search_calls=search_calls,
        )
        response.raw["cost_usd"] = cost
        return response


def new_client(config, secret: str):
    """按供应商建一个只用这个 Key 的客户端。"""
    client = {"openai": OpenAIClient, "deepseek": DeepSeekClient}[config.provider]
    return client(api_key=secret, model=config.model, base_url=config.base_url, reasoning_effort=config.reasoning_effort)


class FailoverClient:
    """按顺序用多个 Key：当前 Key 额度用完、失效或解密失败时换下一个，其他错误直接报出。"""

    def __init__(self, config):
        from .services import estimate_cost

        if not config.keys:
            raise LLMError("NOT_CONFIGURED", "还没有可用的 API Key：请在「系统配置 → AI 模型」里添加。")
        self.config = config
        self.model_name = config.model
        self.used_key = None
        self._cost = lambda i, o, c=0: estimate_cost(config, i, o, c)

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        return self._with_keys(lambda client: client.complete_json(request))

    def search_json(self, request: LLMRequest, options: WebSearchOptions) -> LLMResponse:
        return self._with_keys(lambda client: client.search_json(request, options))

    def chat(self, request: ChatRequest, on_text=None) -> ChatResponse:
        return self._with_keys(lambda client: client.chat(request, on_text))

    def _with_keys(self, call):
        from .services import SWITCH_KEY_ERRORS, _mark_key

        last_error = None
        for choice in self.config.keys:
            if not choice.secret:
                _mark_key(choice, error_code="KEY_DECRYPT_FAILED")
                last_error = LLMError("KEY_DECRYPT_FAILED", "Key 无法解密：服务器加密密钥变了，请重新填一次。")
                continue
            client = LoggedLLMClient(new_client(self.config, choice.secret), self.config.provider, api_key=choice.key, cost=self._cost)
            try:
                response = call(client)
            except LLMError as exc:
                if exc.code not in SWITCH_KEY_ERRORS:
                    raise
                _mark_key(choice, error_code=exc.code)
                last_error = exc
                continue
            _mark_key(choice)
            self.used_key = choice.key
            return response
        if last_error and len(self.config.keys) > 1:
            raise LLMError(last_error.code, f"所有 Key 都不能用了（最后一个：{last_error}）")
        raise last_error


def get_llm_client() -> LLMClient:
    """按「AI 模型设置」页面（没填的项用环境变量）创建客户端，每次调用都重新读，页面改了立即生效。"""
    from . import writing

    writer = (lambda: FailoverClient(writing.config())) if writing.on_deepseek() else None
    searcher = (lambda: FailoverClient(writing.search_config())) if writing.searches_on_deepseek() else None
    if writer or searcher:
        return writing.WritingClient(_usual_client, writer, searcher)
    return _usual_client()


def _usual_client() -> LLMClient:
    from .services import current_config

    config = current_config()
    if config.provider not in LLM_PROVIDERS:
        raise ImproperlyConfigured(f"模型供应商 {config.provider!r} 尚未实现。")
    if config.provider == "openai":
        return FailoverClient(config)
    return LoggedLLMClient(LLM_PROVIDERS[config.provider](), config.provider)


def get_chat_client(*, model: str = "", reasoning_effort: str = "", config=None) -> ChatClient:
    """带工具的对话。Key 和「AI 模型设置」共用，型号和推理强度可以另选。"""
    from .services import chat_config

    config = config or chat_config(model=model, reasoning_effort=reasoning_effort)
    if config.provider not in ("openai", "deepseek"):
        raise LLMError("NOT_OPENAI", "当前用的不是 OpenAI，请先把「模型供应商」选成 OpenAI 并保存。")
    return FailoverClient(config)


def get_kb_client() -> KnowledgeBaseClient:
    name = settings.OUTREACH_KB_PROVIDER
    try:
        return KB_PROVIDERS[name]()
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_KB_PROVIDER={name!r} 尚未实现。") from None
