"""模型设置：解析当前生效的配置、页面保存、连通测试。Key 明文只在内存里出现。"""
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from apps.mailer.credentials import CredentialError, decrypt_password, encrypt_password

from .llm.base import LLMError, LLMRequest
from .models import AISettings, LLMProvider

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    api_key: str
    model: str
    base_url: str
    key_source: str  # page / env / ""


@sensitive_variables()
def current_config(config: AISettings | None = None) -> LLMConfig:
    """页面上填了的用页面的，没填的用环境变量。"""
    config = config or AISettings.load()
    api_key, key_source = "", ""
    if config.openai_api_key_encrypted:
        try:
            api_key, key_source = decrypt_password(config.openai_api_key_encrypted), "page"
        except CredentialError as exc:
            raise LLMError("KEY_DECRYPT_FAILED", "保存的 API Key 无法解密：服务器加密密钥变了，请在页面上重新填一次。") from exc
    elif settings.OUTREACH_OPENAI_API_KEY:
        api_key, key_source = settings.OUTREACH_OPENAI_API_KEY, "env"
    return LLMConfig(
        provider=config.provider or settings.OUTREACH_LLM_PROVIDER,
        api_key=api_key,
        model=config.openai_model or settings.OUTREACH_OPENAI_MODEL,
        base_url=config.openai_base_url or settings.OUTREACH_OPENAI_BASE_URL or DEFAULT_OPENAI_BASE_URL,
        key_source=key_source,
    )


def key_hint(api_key: str) -> str:
    return f"{api_key[:3]}…{api_key[-4:]}" if len(api_key) > 10 else "已填写"


@sensitive_variables("api_key")
@transaction.atomic
def update_ai_settings(*, data: dict, employee=None) -> AISettings:
    config = AISettings.objects.select_for_update().get(pk=AISettings.load().pk)
    for field in ("provider", "openai_model", "openai_base_url"):
        if field in data:
            setattr(config, field, (data[field] or "").strip())
    if data.get("clear_api_key"):
        config.openai_api_key_encrypted, config.openai_api_key_hint = "", ""
    api_key = (data.get("api_key") or "").strip()
    if api_key:
        config.openai_api_key_encrypted = encrypt_password(api_key)
        config.openai_api_key_hint = key_hint(api_key)
    config.updated_by_employee = employee
    config.save()
    return config


def test_connection(config: AISettings | None = None) -> dict:
    """列出账号可用型号；已选型号时再发一句不含客户资料的测试。失败不抛异常，返回原因。"""
    from .llm.openai import OpenAIClient
    from .registry import LoggedLLMClient

    result = {"ok": False, "models": [], "error_code": "", "error": "", "reply": "", "model": "",
              "latency_ms": 0, "input_tokens": 0, "output_tokens": 0}
    try:
        resolved = current_config(config)
        if resolved.provider != LLMProvider.OPENAI:
            raise LLMError("NOT_OPENAI", "当前用的不是 OpenAI，请先把「模型供应商」选成 OpenAI 并保存。")
        client = OpenAIClient(api_key=resolved.api_key or "", model=resolved.model or "unset", base_url=resolved.base_url)
        result["models"] = client.list_models()
        if not resolved.model:
            raise LLMError("MODEL_NOT_SET", "Key 可用。请从下拉框选一个型号保存后再测试。")
        response = LoggedLLMClient(client, "openai").complete_json(LLMRequest(
            task="connection_check", system="You are a connectivity test. Reply in JSON.",
            user="Say hello in one short sentence.", prompt_version="check-1", max_tokens=200,
            schema={"type": "object", "properties": {"greeting": {"type": "string"}},
                    "required": ["greeting"], "additionalProperties": False},
        ))
    except LLMError as exc:
        result.update(error_code=exc.code, error=str(exc))
        return result
    result.update(ok=True, reply=response.data["greeting"], model=response.model, latency_ms=response.latency_ms,
                  input_tokens=response.input_tokens, output_tokens=response.output_tokens)
    return result
