"""按配置选择模型与知识库实现。

真实供应商：openai（M3）。未实现的供应商名直接报配置错误，
不静默退回 fake，避免生产环境误以为在调用真实模型。
"""
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .kb.base import KnowledgeBaseClient
from .kb.fake import FakeKnowledgeBaseClient
import time

from .llm.base import LLMClient, LLMError, LLMRequest, LLMResponse
from .llm.fake import FakeLLMClient
from .llm.openai import OpenAIClient

LLM_PROVIDERS = {"fake": FakeLLMClient, "openai": OpenAIClient}
KB_PROVIDERS = {"fake": FakeKnowledgeBaseClient}


class LoggedLLMClient:
    """包装任意模型客户端，每次调用写一条调用记录（用量、耗时、成败），不记录提示词内容。"""

    def __init__(self, inner: LLMClient, provider: str):
        self.inner = inner
        self.provider = provider

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        from .models import LLMCallLog

        started = time.monotonic()
        model = getattr(self.inner, "model_name", "")
        try:
            response = self.inner.complete_json(request)
        except LLMError as exc:
            LLMCallLog.objects.create(
                provider=self.provider, model=model, task=request.task, prompt_version=request.prompt_version,
                succeeded=False, error_code=exc.code[:50], latency_ms=int((time.monotonic() - started) * 1000),
            )
            raise
        LLMCallLog.objects.create(
            provider=self.provider, model=response.model[:100], task=request.task, prompt_version=request.prompt_version,
            succeeded=True, input_tokens=response.input_tokens, output_tokens=response.output_tokens,
            latency_ms=response.latency_ms or int((time.monotonic() - started) * 1000),
        )
        return response


def get_llm_client() -> LLMClient:
    """按「AI 模型设置」页面（没填的项用环境变量）创建客户端，每次调用都重新读，页面改了立即生效。"""
    from .services import current_config

    config = current_config()
    if config.provider not in LLM_PROVIDERS:
        raise ImproperlyConfigured(f"模型供应商 {config.provider!r} 尚未实现。")
    if config.provider == "openai":
        inner = OpenAIClient(api_key=config.api_key, model=config.model, base_url=config.base_url)
    else:
        inner = LLM_PROVIDERS[config.provider]()
    return LoggedLLMClient(inner, config.provider)


def get_kb_client() -> KnowledgeBaseClient:
    name = settings.OUTREACH_KB_PROVIDER
    try:
        return KB_PROVIDERS[name]()
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_KB_PROVIDER={name!r} 尚未实现。") from None
