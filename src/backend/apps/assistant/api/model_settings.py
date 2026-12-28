"""「系统配置 → AI 模型」里企业智能体那一块：OpenAI（沿用获客的，或者用自己的 Key 和地址）或 DeepSeek，两家的设置各存各的。只看得到、只改得了智能体自己的 Key。"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.ai_gateway import services as ai_services
from apps.ai_gateway.api.common import find_key, key_rows, model_options
from apps.ai_gateway.api.serializers import (
    AIConnectionTestRequestSerializer,
    AIConnectionTestResponseSerializer,
    AIKeyCreateSerializer,
    AIKeySerializer,
    AIKeyUpdateSerializer,
    AIModelOptionSerializer,
    AIUsageSerializer,
)
from apps.ai_gateway.models import AIKey, AIModule, LLMProvider
from apps.core.api.concurrency import etag_for_instance, require_matching_etag
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee

from .. import services
from ..models import AssistantSettings
from ..permissions import MANAGE

MODULE = AIModule.ASSISTANT
PROVIDERS = [LLMProvider.OPENAI.value, LLMProvider.DEEPSEEK.value]
CHECK_TASK = ai_services.ASSISTANT_TASKS + "connection_check"


class AssistantModelReadSerializer(serializers.Serializer):
    provider = serializers.CharField()
    own_connection = serializers.BooleanField(help_text="关着时 Key 和地址沿用获客的")
    openai_model = serializers.CharField()
    openai_base_url = serializers.CharField(help_text="单独设置时用的地址")
    reasoning_effort = serializers.CharField()
    deepseek_model = serializers.CharField()
    deepseek_effort = serializers.CharField()
    env_key_available = serializers.BooleanField()
    updated_at = serializers.DateTimeField(allow_null=True)
    updated_by_name = serializers.CharField()


class AssistantModelPageSerializer(serializers.Serializer):
    settings = AssistantModelReadSerializer()
    keys = AIKeySerializer(many=True)
    reasoning_choices = serializers.ListField(child=serializers.CharField())
    models = AIModelOptionSerializer(many=True)
    deepseek_efforts = serializers.ListField(child=serializers.CharField())
    deepseek_models = AIModelOptionSerializer(many=True)
    usage_today = AIUsageSerializer()
    usage_30d = AIUsageSerializer()


class AssistantModelPageResponseSerializer(serializers.Serializer):
    data = AssistantModelPageSerializer()


class KeyBalanceSerializer(serializers.Serializer):
    balance = serializers.CharField(help_text="像 ¥366.02；不是 DeepSeek 的、查不到的是空的")


class KeyBalanceResponseSerializer(serializers.Serializer):
    data = KeyBalanceSerializer()


class AssistantKeyCreateSerializer(AIKeyCreateSerializer):
    provider = serializers.ChoiceField(choices=PROVIDERS, default=LLMProvider.OPENAI.value)


class AssistantModelUpdateSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=PROVIDERS, required=False)
    own_connection = serializers.BooleanField(required=False)
    openai_model = serializers.ChoiceField(choices=list(ai_services.MODELS), required=False)
    openai_base_url = serializers.URLField(max_length=250, required=False, allow_blank=True)
    reasoning_effort = serializers.ChoiceField(choices=ai_services.REASONING_EFFORTS, required=False, allow_blank=True)
    deepseek_model = serializers.ChoiceField(choices=list(ai_services.DEEPSEEK_MODELS), required=False)
    deepseek_effort = serializers.ChoiceField(choices=ai_services.DEEPSEEK_EFFORTS, required=False)

    def validate_openai_base_url(self, value):
        if value and not value.startswith("https://"):
            raise serializers.ValidationError("接口地址必须是 https。")
        return value


class ModelSettingsViewSet(viewsets.GenericViewSet):
    """样子和获客那块一样，页面共用一套组件。"""

    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    action_permission_map = dict.fromkeys(("list", "update_settings", "create_key", "update_key", "delete_key", "test_connection", "key_balance"), MANAGE)
    serializer_class = AssistantModelPageSerializer
    queryset = AIKey.objects.none()

    def _respond(self, response_status=status.HTTP_200_OK):
        config, now = AssistantSettings.load(), timezone.now()
        today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        response = Response({"data": {
            "settings": {
                "provider": config.provider,
                "own_connection": config.own_connection,
                "openai_model": config.model_name,
                "openai_base_url": config.llm_base_url or ai_services.DEFAULT_OPENAI_BASE_URL,
                "reasoning_effort": config.reasoning_effort,
                "deepseek_model": config.deepseek_model,
                "deepseek_effort": config.deepseek_effort,
                "env_key_available": False,  # 单独设置后不用服务器环境变量里的 Key
                "updated_at": config.updated_at if config.updated_by_employee_id else None,
                "updated_by_name": getattr(config.updated_by_employee, "display_name", "") or "",
            },
            "keys": key_rows(MODULE),
            "reasoning_choices": ai_services.REASONING_EFFORTS,
            "models": model_options(),
            "deepseek_efforts": ai_services.DEEPSEEK_EFFORTS,
            "deepseek_models": model_options(ai_services.DEEPSEEK_MODELS),
            "usage_today": ai_services.module_usage(MODULE, today),
            "usage_30d": ai_services.module_usage(MODULE, now - timedelta(days=30)),
        }}, status=response_status)
        response["ETag"] = etag_for_instance(config)
        return response

    @staticmethod
    def _checked(serializer_class, data) -> dict:
        serializer = serializer_class(data=data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        return serializer.validated_data

    @extend_schema(responses=AssistantModelPageResponseSerializer)
    def list(self, request):
        return self._respond()

    @extend_schema(request=AssistantModelUpdateSerializer, responses=AssistantModelPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path="settings")
    def update_settings(self, request):
        require_matching_etag(request, AssistantSettings.load())
        data = self._checked(AssistantModelUpdateSerializer, request.data)
        names = {"openai_model": "model_name", "openai_base_url": "llm_base_url"}
        services.update_settings(data={names.get(name, name): value for name, value in data.items()}, employee=request.employee, request=request)
        return self._respond()

    @extend_schema(request=AssistantKeyCreateSerializer, responses=AssistantModelPageResponseSerializer)
    @action(detail=False, methods=["post"], url_path="keys")
    @transaction.atomic
    def create_key(self, request):
        key = ai_services.create_key(**self._checked(AssistantKeyCreateSerializer, request.data), employee=request.employee, module=MODULE)
        services.log_key(key, "CREATED", employee=request.employee, request=request)
        return self._respond(status.HTTP_201_CREATED)

    @extend_schema(request=AIKeyUpdateSerializer, responses=AssistantModelPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path=r"keys/(?P<key_id>[0-9a-fA-F-]{36})")
    @transaction.atomic
    def update_key(self, request, key_id=None):
        key = find_key(MODULE, key_id, request)
        before, data = services.key_summary(key), self._checked(AIKeyUpdateSerializer, request.data)
        if data.get("is_active") is False:
            services.keep_one_key(key)
        key = ai_services.update_key(key=key, data=data)
        services.log_key(key, "UPDATED", employee=request.employee, request=request, before=before)
        return self._respond()

    @extend_schema(request=None, responses=AssistantModelPageResponseSerializer)
    @update_key.mapping.delete
    @transaction.atomic
    def delete_key(self, request, key_id=None):
        key = find_key(MODULE, key_id, request)
        services.keep_one_key(key)
        services.log_key(key, "DELETED", employee=request.employee, request=request, before=services.key_summary(key))
        ai_services.delete_key(key=key)
        return self._respond()

    @extend_schema(responses=KeyBalanceResponseSerializer)
    @action(detail=False, methods=["get"], url_path=r"keys/(?P<key_id>[0-9a-fA-F-]{36})/balance")
    def key_balance(self, request, key_id=None):
        """当场去 DeepSeek 查这个 Key 的账号还剩多少。单独一个接口，查得慢也不拖住整页。"""
        return Response({"data": {"balance": ai_services.key_balance(find_key(MODULE, key_id))}})

    @extend_schema(request=AIConnectionTestRequestSerializer, responses=AIConnectionTestResponseSerializer)
    @action(detail=False, methods=["post"], url_path="test")
    def test_connection(self, request):
        """测整套设置用的是现在生效的连接；给了 Key 就只测这个 Key。"""
        serializer = AIConnectionTestRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key_id = serializer.validated_data.get("key_id")
        key = find_key(MODULE, key_id) if key_id else None
        config = AssistantSettings.load()
        result = ai_services.test_connection(only_key=key, resolved=services.model_config(config, only_key=key), task=CHECK_TASK)
        if key is None and config.provider == LLMProvider.OPENAI and not config.own_connection:
            result["key_name"] = ""  # 用的是获客的 Key，管智能体的人不该看到它叫什么
        return Response({"data": result})
