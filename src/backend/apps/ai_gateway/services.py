"""模型设置：当前生效的配置、多个 Key（按顺序用、自动切换）、页面保存、连通测试、用量与花费估算。

Key 明文只在内存里出现，不写日志、不从接口返回。
"""
from dataclasses import dataclass, field, replace
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Min, Sum
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import ValidationError

from apps.mailer.credentials import CredentialError, decrypt_password, encrypt_password

from .llm.base import LLMError, LLMRequest
from .llm.chat import ChatRequest, UserMessage
from .models import AIKey, AIModule, AISettings, LLMCallLog, LLMProvider
from .money import CNY_PER_USD, deepseek_is_peak, yuan

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
REASONING_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
DEEPSEEK_EFFORTS = ["none", "low", "high", "max"]  # none 是不想，直接答


ASSISTANT_TASKS = "assistant."  # 企业智能体的调用都用这个开头


@dataclass(frozen=True)
class ModelPrice:
    """每百万 token 多少钱，单位看 ``in_yuan``。"""

    name: str
    input: Decimal
    cached_input: Decimal
    output: Decimal
    in_yuan: bool = False

    def per_million(self, *, in_yuan: bool) -> tuple[Decimal, Decimal, Decimal]:
        """（输入，缓存，输出）换成要的那种钱。"""
        rate = Decimal(1) if in_yuan == self.in_yuan else CNY_PER_USD if in_yuan else 1 / CNY_PER_USD
        return self.input * rate, self.cached_input * rate, self.output * rate


# 可选型号和 OpenAI 官方单价（美元 / 百万 token，各推理强度同价）。型号只能从这里选，花费按这张表算。
MODELS = {
    "gpt-6.3-astra": ModelPrice("GPT-6.3 Astra", Decimal("8"), Decimal("0.40"), Decimal("40")),
    "gpt-6.2-astra": ModelPrice("GPT-6.2 Astra", Decimal("8"), Decimal("0.40"), Decimal("40")),
    "gpt-6.2-sol": ModelPrice("GPT-6.2 Sol", Decimal("2"), Decimal("0.10"), Decimal("10")),
    "gpt-6.0-astra": ModelPrice("GPT-6.0 Astra", Decimal("10"), Decimal("1.00"), Decimal("50")),
}
# DeepSeek 的型号和官方人民币价（2026-12-28 查的），企业智能体和获客各选各的。这里写高峰价，不是高峰时减半，见 money.deepseek_is_peak。
DEEPSEEK_MODELS = {
    "deepseek-flash": ModelPrice("DeepSeek Flash（普通）", Decimal("2"), Decimal("0.04"), Decimal("8"), in_yuan=True),
    "deepseek-v4-pro": ModelPrice("DeepSeek V4 Pro（强）", Decimal("9"), Decimal("0.30"), Decimal("27"), in_yuan=True),
}
# 这些错误说明这个 Key 本身不能用了，换下一个 Key 再试；其他错误（网络、请求格式）换 Key 也没用。
SWITCH_KEY_ERRORS = {"QUOTA_EXCEEDED", "AUTH_FAILED", "KEY_DECRYPT_FAILED"}
MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class KeyChoice:
    key: AIKey | None  # None = 服务器环境变量里的 Key
    secret: str = field(repr=False)


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    keys: list[KeyChoice]
    model: str
    base_url: str
    reasoning_effort: str
    input_price_per_m: Decimal | None
    output_price_per_m: Decimal | None
    cached_price_per_m: Decimal | None = None

    @property
    def api_key(self) -> str:
        return self.keys[0].secret if self.keys else ""


@sensitive_variables()
def _decrypt(key: AIKey) -> str:
    try:
        return decrypt_password(key.api_key_encrypted)
    except CredentialError:
        return ""


@sensitive_variables()
def _active_keys(module: str, provider: str = LLMProvider.OPENAI) -> list[KeyChoice]:
    return [KeyChoice(key, _decrypt(key)) for key in AIKey.objects.filter(is_active=True, module=module, provider=provider)]


@sensitive_variables()
def current_config(config: AISettings | None = None, only_key: AIKey | None = None) -> LLMConfig:
    """获客用的。页面上填了的用页面的，没填的用环境变量。Key：页面上启用的按顺序；一个都没有时用环境变量里的。"""
    config = config or AISettings.load()
    if only_key is not None:
        keys = [KeyChoice(only_key, _decrypt(only_key))]
    else:
        keys = _active_keys(AIModule.OUTREACH)
        if not keys and settings.OUTREACH_OPENAI_API_KEY:
            keys = [KeyChoice(None, settings.OUTREACH_OPENAI_API_KEY)]
    model = config.openai_model or settings.OUTREACH_OPENAI_MODEL
    price = MODELS.get(model)
    return LLMConfig(
        provider=config.provider or settings.OUTREACH_LLM_PROVIDER,
        keys=keys,
        model=model,
        base_url=config.openai_base_url or settings.OUTREACH_OPENAI_BASE_URL or DEFAULT_OPENAI_BASE_URL,
        reasoning_effort=config.reasoning_effort if config.reasoning_effort in REASONING_EFFORTS else "",
        input_price_per_m=price.input if price else config.input_price_per_m,
        output_price_per_m=price.output if price else config.output_price_per_m,
        cached_price_per_m=price.cached_input if price else None,
    )


@sensitive_variables()
def deepseek_config(module: str, model: str, reasoning_effort: str, only_key: AIKey | None = None) -> LLMConfig:
    price = DEEPSEEK_MODELS[model].per_million(in_yuan=False)
    now_input, now_cached, now_output = price if deepseek_is_peak() else (value / 2 for value in price)
    return LLMConfig(
        provider=LLMProvider.DEEPSEEK.value, model=model, base_url=DEEPSEEK_BASE_URL,
        keys=[KeyChoice(only_key, _decrypt(only_key))] if only_key is not None else _active_keys(module, LLMProvider.DEEPSEEK),
        reasoning_effort=reasoning_effort if reasoning_effort in DEEPSEEK_EFFORTS else "low",
        input_price_per_m=now_input, output_price_per_m=now_output, cached_price_per_m=now_cached)


@sensitive_variables()
def chat_config(*, model: str = "", reasoning_effort: str = "", own_base_url: str | None = None, only_key: AIKey | None = None) -> LLMConfig:
    """智能体用的配置：型号、推理强度可以另选，单价跟着型号换。

    ``own_base_url`` 不给时，Key 和地址沿用获客的；给了（空字符串是默认地址）就只用智能体自己的 Key，
    一个都没有也不去用获客的或环境变量里的，花的是谁的钱要分清。
    选了 DeepSeek 的型号就用智能体自己的 DeepSeek Key，和上面这些都不相干。
    """
    if model in DEEPSEEK_MODELS:
        return deepseek_config(AIModule.ASSISTANT, model, reasoning_effort, only_key)
    config = current_config()
    if own_base_url is not None:
        config = replace(config, provider=LLMProvider.OPENAI.value, keys=_active_keys(AIModule.ASSISTANT), base_url=own_base_url or DEFAULT_OPENAI_BASE_URL,
                         reasoning_effort="")
    if only_key is not None:
        config = replace(config, keys=[KeyChoice(only_key, _decrypt(only_key))])
    if model and model != config.model:
        price = MODELS.get(model)
        config = replace(config, model=model, input_price_per_m=price and price.input,
                         output_price_per_m=price and price.output, cached_price_per_m=price and price.cached_input)
    return replace(config, reasoning_effort=reasoning_effort) if reasoning_effort else config


def estimate_cost(config: LLMConfig, input_tokens: int, output_tokens: int, cached_tokens: int = 0) -> Decimal | None:
    """输入里命中缓存的部分按缓存价，其余按输入价；没有缓存价时全部按输入价。"""
    if config.input_price_per_m is None or config.output_price_per_m is None:
        return None
    cached = min(max(cached_tokens, 0), input_tokens) if config.cached_price_per_m is not None else 0
    total = (Decimal(input_tokens - cached) * config.input_price_per_m + Decimal(output_tokens) * config.output_price_per_m
             + Decimal(cached) * (config.cached_price_per_m or 0))
    return total / MILLION


def key_hint(api_key: str) -> str:
    return f"{api_key[:3]}…{api_key[-4:]}" if len(api_key) > 10 else "已填写"


# ── 设置 ──


@transaction.atomic
def update_ai_settings(*, data: dict, employee=None) -> AISettings:
    config = AISettings.objects.select_for_update().get(pk=AISettings.load().pk)
    for name in ("provider", "openai_model", "openai_base_url", "reasoning_effort"):
        if name in data:
            setattr(config, name, (data[name] or "").strip())
    if data.get("write_provider") == LLMProvider.DEEPSEEK and config.write_provider != LLMProvider.DEEPSEEK and not outreach_deepseek_keys().exists():
        raise ValidationError({"write_provider": ["获客还没有 DeepSeek 的 Key。请先添加一个，再换成 DeepSeek。"]})
    config.write_provider = data.get("write_provider") or config.write_provider
    if data.get("search_provider") == LLMProvider.DEEPSEEK and config.search_provider != LLMProvider.DEEPSEEK and not outreach_deepseek_keys().exists():
        raise ValidationError({"search_provider": ["获客还没有 DeepSeek 的 Key。请先添加一个，再换成 DeepSeek。"]})
    config.search_provider = data.get("search_provider") or config.search_provider
    if data.get("write_model", config.write_model) not in DEEPSEEK_MODELS:
        raise ValidationError({"write_model": ["请从列表里选型号。"]})
    if data.get("write_effort", config.write_effort) not in DEEPSEEK_EFFORTS:
        raise ValidationError({"write_effort": ["思考强度不对。"]})
    config.write_model, config.write_effort = data.get("write_model", config.write_model), data.get("write_effort", config.write_effort)
    if "classify_replies" in data:
        config.classify_replies = bool(data["classify_replies"])
    if "grading_rules" in data:
        config.grading_rules = (data["grading_rules"] or "").strip()
    price = MODELS.get(config.openai_model)
    if price:
        config.input_price_per_m, config.output_price_per_m = price.input, price.output
    config.updated_by_employee = employee
    config.save()
    return config


# ── Key ──


@sensitive_variables("api_key")
@transaction.atomic
def create_key(*, name: str, api_key: str, employee=None, module: str = AIModule.OUTREACH, provider: str = LLMProvider.OPENAI) -> AIKey:
    api_key = api_key.strip()
    try:
        encrypted = encrypt_password(api_key)
    except CredentialError:
        raise ValidationError({"api_key": ["服务器没有配置加密密钥（OUTREACH_MAILBOX_FERNET_KEYS），暂时不能保存 Key。"]}) from None
    last = AIKey.objects.select_for_update().filter(module=module).order_by("-priority").first()
    return AIKey.objects.create(
        module=module, provider=provider, name=name.strip() or "Key", api_key_encrypted=encrypted, api_key_hint=key_hint(api_key),
        priority=(last.priority + 1) if last else 0, created_by_employee=employee,
    )


@sensitive_variables("api_key")
@transaction.atomic
def update_key(*, key: AIKey, data: dict) -> AIKey:
    key = AIKey.objects.select_for_update().get(pk=key.pk)
    if "name" in data:
        key.name = data["name"].strip() or key.name
    if "is_active" in data:
        key.is_active = data["is_active"]
    api_key = (data.get("api_key") or "").strip()
    if api_key:
        try:
            key.api_key_encrypted = encrypt_password(api_key)
        except CredentialError:
            raise ValidationError({"api_key": ["服务器没有配置加密密钥，暂时不能保存 Key。"]}) from None
        key.api_key_hint = key_hint(api_key)
        key.last_error_code, key.last_error_at = "", None
    if "balance_usd" in data:
        key.balance_usd = data["balance_usd"]
        key.balance_recorded_at = timezone.now() if data["balance_usd"] is not None else None
    if data.get("make_primary"):
        first = AIKey.objects.select_for_update().filter(module=key.module).exclude(pk=key.pk).aggregate(m=Min("priority"))["m"]
        key.priority = (first - 1) if first is not None else 0
    key.save()
    return key


def outreach_deepseek_keys():
    return AIKey.objects.filter(module=AIModule.OUTREACH, provider=LLMProvider.DEEPSEEK, is_active=True)


@transaction.atomic
def delete_key(*, key: AIKey) -> None:
    AIKey.objects.select_for_update().filter(pk=key.pk).delete()


def _mark_key(choice: KeyChoice, *, error_code: str = ""):
    if choice.key is None:
        return
    now = timezone.now()
    if error_code:
        AIKey.objects.filter(pk=choice.key.pk).update(last_error_code=error_code[:50], last_error_at=now)
    else:
        AIKey.objects.filter(pk=choice.key.pk).update(last_used_at=now, last_error_code="", last_error_at=None)


def key_usage(key: AIKey) -> dict:
    calls = LLMCallLog.objects.filter(api_key=key)
    totals = calls.aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("cost_usd"))
    since_month = timezone.now() - timezone.timedelta(days=30)
    result = {
        "calls_30d": calls.filter(created_at__gte=since_month).count(),
        "input_tokens": totals["i"] or 0,
        "output_tokens": totals["o"] or 0,
        "cost_usd": totals["c"], "cost_cny": yuan(totals["c"]),
        "spent_since_balance": None, "spent_since_balance_cny": None,
        "remaining_usd": None, "remaining_cny": None,
    }
    if key.balance_usd is not None and key.balance_recorded_at:
        spent = calls.filter(created_at__gte=key.balance_recorded_at).aggregate(c=Sum("cost_usd"))["c"] or Decimal(0)
        result["spent_since_balance"] = spent
        result["remaining_usd"] = key.balance_usd - spent
        result["spent_since_balance_cny"], result["remaining_cny"] = yuan(spent), yuan(result["remaining_usd"])
    return result


@sensitive_variables("secret")
def key_balance(key: AIKey) -> str:
    """账号里还剩多少钱。只有 DeepSeek 查得到；OpenAI 没有这个接口，靠手工记。"""
    from .registry import new_client

    secret = _decrypt(key) if key.provider == LLMProvider.DEEPSEEK else ""
    return new_client(chat_config(model=next(iter(DEEPSEEK_MODELS)), only_key=key), secret).balance() if secret else ""


def module_usage(module: str, since) -> dict:
    """按任务名分：``assistant.`` 开头的是企业智能体，其余都是获客。"""
    rows = LLMCallLog.objects.filter(created_at__gte=since)
    rows = rows.filter(task__startswith=ASSISTANT_TASKS) if module == AIModule.ASSISTANT else rows.exclude(task__startswith=ASSISTANT_TASKS)
    totals = rows.aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("cost_usd"))
    return {"calls": rows.count(), "failed": rows.filter(succeeded=False).count(),
            "input_tokens": totals["i"] or 0, "output_tokens": totals["o"] or 0, "cost_usd": totals["c"], "cost_cny": yuan(totals["c"])}


# ── 连通测试 ──


def test_connection(config: AISettings | None = None, only_key: AIKey | None = None, *, resolved: LLMConfig | None = None,
                    task: str = "connection_check") -> dict:
    """列出可用型号；已选型号时再发一句不含客户资料的测试。失败不抛异常，返回原因。智能体用 ``resolved`` 给自己的配置。"""
    from .registry import FailoverClient, new_client

    result = {"ok": False, "models": [], "error_code": "", "error": "", "reply": "", "model": "", "balance": "",
              "latency_ms": 0, "input_tokens": 0, "output_tokens": 0, "key_name": ""}
    try:
        resolved = resolved or current_config(config, only_key)
        if resolved.provider not in (LLMProvider.OPENAI, LLMProvider.DEEPSEEK):
            raise LLMError("NOT_OPENAI", "当前用的不是 OpenAI，请先把「模型供应商」选成 OpenAI 并保存。")
        if not resolved.keys:
            raise LLMError("NOT_CONFIGURED", "还没有可用的 API Key：请先添加一个 Key 并启用。")
        if not resolved.keys[0].secret:
            raise LLMError("KEY_DECRYPT_FAILED", "这个 Key 无法解密：服务器加密密钥变了，请重新填一次。")
        lister = new_client(replace(resolved, model=resolved.model or "unset"), resolved.keys[0].secret)
        try:
            result["models"] = lister.list_models()
        except LLMError as exc:
            if only_key is not None:
                _mark_key(resolved.keys[0], error_code=exc.code)
            raise
        if not resolved.model:
            raise LLMError("MODEL_NOT_SET", "Key 可用。请从下拉框选一个型号保存后再测试。")
        client = FailoverClient(resolved)
        if resolved.provider == LLMProvider.DEEPSEEK:
            response = client.chat(ChatRequest(task=task, system="You are a connectivity test.", prompt_version="check-1", max_tokens=400,
                                               messages=(UserMessage("Say hello in one short sentence."),)))
            reply, result["balance"] = response.message.text, lister.balance()
        else:
            response = client.complete_json(LLMRequest(
                task=task, system="You are a connectivity test. Reply in JSON.",
                user="Say hello in one short sentence.", prompt_version="check-1", max_tokens=400,
                schema={"type": "object", "properties": {"greeting": {"type": "string"}},
                        "required": ["greeting"], "additionalProperties": False},
            ))
            reply = response.data["greeting"]
        result["key_name"] = client.used_key.name if client.used_key else "服务器环境变量"
    except LLMError as exc:
        result.update(error_code=exc.code, error=str(exc))
        return result
    result.update(ok=True, reply=reply, model=response.model, latency_ms=response.latency_ms,
                  input_tokens=response.input_tokens, output_tokens=response.output_tokens)
    return result
