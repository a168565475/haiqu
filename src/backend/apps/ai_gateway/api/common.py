"""模型设置里各模块共用的读取。每次都要写明是哪个模块，互相看不到、改不到对方的 Key。"""
from rest_framework.exceptions import NotFound

from apps.core.api.concurrency import etag_for_instance, require_matching_etag

from .. import services
from ..models import AIKey


def key_rows(module: str) -> list[dict]:
    return [{
        "id": key.pk, "provider": key.provider, "name": key.name, "hint": key.api_key_hint, "is_active": key.is_active,
        "priority": key.priority, "last_used_at": key.last_used_at, "last_error_code": key.last_error_code,
        "last_error_at": key.last_error_at, "balance_usd": key.balance_usd,
        "balance_recorded_at": key.balance_recorded_at, "version": etag_for_instance(key),
        **services.key_usage(key),
    } for key in AIKey.objects.filter(module=module)]


def model_options(models=services.MODELS) -> list[dict]:
    return [{"id": key, "name": row.name, "input_price_per_m": row.input, "cached_price_per_m": row.cached_input,
             "output_price_per_m": row.output} for key, row in models.items()]


def find_key(module: str, key_id, request=None) -> AIKey:
    """给了 ``request`` 就核对版本号，改和删都要给。"""
    key = AIKey.objects.filter(pk=key_id, module=module).first()
    if key is None:
        raise NotFound()
    if request is not None:
        require_matching_etag(request, key)
    return key
