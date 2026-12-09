"""按配置选择模型与知识库实现。

M0 只有 fake 实现；真实供应商在 M3 加入。未实现的供应商名直接报配置错误，
不静默退回 fake，避免生产环境误以为在调用真实模型。
"""
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .kb.base import KnowledgeBaseClient
from .kb.fake import FakeKnowledgeBaseClient
from .llm.base import LLMClient
from .llm.fake import FakeLLMClient

LLM_PROVIDERS = {"fake": FakeLLMClient}
KB_PROVIDERS = {"fake": FakeKnowledgeBaseClient}


def get_llm_client() -> LLMClient:
    name = settings.OUTREACH_LLM_PROVIDER
    try:
        return LLM_PROVIDERS[name]()
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_LLM_PROVIDER={name!r} 尚未实现。") from None


def get_kb_client() -> KnowledgeBaseClient:
    name = settings.OUTREACH_KB_PROVIDER
    try:
        return KB_PROVIDERS[name]()
    except KeyError:
        raise ImproperlyConfigured(f"OUTREACH_KB_PROVIDER={name!r} 尚未实现。") from None
