"""模型设置里各模块共用的字段：Key 只写不读。获客和企业智能体的接口都用这里的。"""
from rest_framework import serializers

from ..models import LLMProvider


class AIKeySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    provider = serializers.CharField()
    name = serializers.CharField()
    hint = serializers.CharField()
    is_active = serializers.BooleanField()
    priority = serializers.IntegerField()
    last_used_at = serializers.DateTimeField(allow_null=True)
    last_error_code = serializers.CharField()
    last_error_at = serializers.DateTimeField(allow_null=True)
    calls_30d = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()
    cost_usd = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)
    cost_cny = serializers.DecimalField(max_digits=16, decimal_places=4, allow_null=True)
    balance_usd = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    balance_cny = serializers.DecimalField(max_digits=14, decimal_places=2, allow_null=True)
    balance_recorded_at = serializers.DateTimeField(allow_null=True)
    spent_since_balance = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)
    spent_since_balance_cny = serializers.DecimalField(max_digits=16, decimal_places=4, allow_null=True)
    remaining_usd = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)
    remaining_cny = serializers.DecimalField(max_digits=16, decimal_places=4, allow_null=True)
    version = serializers.CharField()


class AIUsageSerializer(serializers.Serializer):
    calls = serializers.IntegerField()
    failed = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()
    cost_usd = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)
    cost_cny = serializers.DecimalField(max_digits=16, decimal_places=4, allow_null=True)


class AIModelOptionSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    input_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4)
    cached_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4)
    output_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4)
    input_price_cny = serializers.DecimalField(max_digits=10, decimal_places=4, help_text="DeepSeek 是高峰价，其他时候半价")
    cached_price_cny = serializers.DecimalField(max_digits=10, decimal_places=4)
    output_price_cny = serializers.DecimalField(max_digits=10, decimal_places=4)


def _validate_api_key(value):
    if value and (len(value) < 20 or any(ch.isspace() for ch in value)):
        raise serializers.ValidationError("API Key 格式不对，请完整复制后台给的 Key。")
    return value


class AIKeyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    api_key = serializers.CharField(max_length=500, write_only=True)
    provider = serializers.ChoiceField(choices=[LLMProvider.OPENAI.value, LLMProvider.DEEPSEEK.value], default=LLMProvider.OPENAI.value)

    def validate_api_key(self, value):
        return _validate_api_key(value)


class AIKeyUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    is_active = serializers.BooleanField(required=False)
    api_key = serializers.CharField(max_length=500, required=False, allow_blank=True, write_only=True)
    balance_usd = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, allow_null=True, required=False)
    make_primary = serializers.BooleanField(required=False)

    def validate_api_key(self, value):
        return _validate_api_key(value)


class KeyBalanceSerializer(serializers.Serializer):
    balance = serializers.CharField(help_text="像 ¥366.02；不是 DeepSeek 的、查不到的是空的")


class KeyBalanceResponseSerializer(serializers.Serializer):
    data = KeyBalanceSerializer()


class AIConnectionTestRequestSerializer(serializers.Serializer):
    key_id = serializers.UUIDField(required=False, allow_null=True)


class AIConnectionTestSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    models = serializers.ListField(child=serializers.CharField())
    error_code = serializers.CharField()
    error = serializers.CharField()
    reply = serializers.CharField()
    model = serializers.CharField()
    key_name = serializers.CharField()
    latency_ms = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()
    balance = serializers.CharField(help_text="账号还剩多少钱；只有 DeepSeek 查得到，查不到是空的")


class AIConnectionTestResponseSerializer(serializers.Serializer):
    data = AIConnectionTestSerializer()
