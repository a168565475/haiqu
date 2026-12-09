from datetime import timedelta

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance, require_matching_etag
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.ai_gateway import services as ai_services
from apps.ai_gateway.models import AIKey, AISettings, LLMCallLog
from apps.mailer import queue as send_queue
from apps.mailer import services as mailer_services
from apps.mailer.models import Mailbox, OutboundMessage, OutboundStatus, SendSettings, Suppression, SuppressionReason

from .. import selectors, services
from .. import templates as template_rules
from ..models import CompanyType, LeadCompany, LeadGrade, LeadStatus, TemplateSet
from .serializers import (
    TemplateCopySerializer,
    TemplateLetterWriteSerializer,
    TemplateOptionsResponseSerializer,
    TemplateSetDetailSerializer,
    TemplateSetListSerializer,
    TemplateSetResponseSerializer,
    TemplateSetUpdateSerializer,
    TemplateSetWriteSerializer,
    AIConnectionTestRequestSerializer,
    AIConnectionTestResponseSerializer,
    AIKeyCreateSerializer,
    AIKeyUpdateSerializer,
    AISettingsPageResponseSerializer,
    AISettingsPageSerializer,
    AISettingsUpdateSerializer,
    LeadCompanyCreateSerializer,
    LeadCompanyDetailSerializer,
    LeadCompanyListSerializer,
    MailboxSummarySerializer,
    MailboxUpdateSerializer,
    OutboundMessageDetailSerializer,
    OutboundMessageSerializer,
    SendSettingsPageResponseSerializer,
    SendSettingsPageSerializer,
    SendSettingsSerializer,
    SuppressionCreateSerializer,
    SuppressionSerializer,
)

UUID_URL_REGEX = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
PERMISSIONS = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]


def choices(enum):
    return [{"value": value, "label": label} for value, label in enum.choices]


class LeadCompanyViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.view_leadcompany",
        "retrieve": "outreach.view_leadcompany",
        "options": "outreach.view_leadcompany",
        "create": "outreach.add_leadcompany",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = LeadCompany.objects.none()
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        query = self.request.query_params
        return selectors.lead_companies(
            keyword=query.get("q", ""), grade=query.get("grade", ""),
            status=query.get("status", ""), country_code=query.get("country_code", ""),
        )

    def get_serializer_class(self):
        if self.action == "create":
            return LeadCompanyCreateSerializer
        if self.action == "retrieve":
            return LeadCompanyDetailSerializer
        return LeadCompanyListSerializer

    def retrieve(self, request, *args, **kwargs):
        return Response({"data": LeadCompanyDetailSerializer(self.get_object()).data})

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = services.create_lead_company(data=serializer.validated_data, actor_employee=request.employee)
        company = selectors.lead_companies().get(pk=company.pk)
        return Response({"data": LeadCompanyDetailSerializer(company).data}, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {
            "company_types": choices(CompanyType),
            "grades": choices(LeadGrade),
            "statuses": choices(LeadStatus),
        }})


class SuppressionViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """禁止发送名单：只能新增，不能修改和删除。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "mailer.view_suppression",
        "options": "mailer.view_suppression",
        "create": "mailer.add_suppression",
    }
    queryset = Suppression.objects.none()
    serializer_class = SuppressionSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        query = self.request.query_params
        return selectors.suppressions(keyword=query.get("q", ""), reason=query.get("reason", ""))

    def create(self, request, *args, **kwargs):
        serializer = SuppressionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = services.add_suppression(**serializer.validated_data)
        return Response({"data": SuppressionSerializer(row).data}, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {"reasons": choices(SuppressionReason)}})


def _versioned(data, instance, response_status=status.HTTP_200_OK):
    response = Response({"data": data}, status=response_status)
    response["ETag"] = etag_for_instance(instance)
    return response


class OutboundMessageViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "mailer.view_outboundmessage",
        "retrieve": "mailer.view_outboundmessage",
        "options": "mailer.view_outboundmessage",
        "cancel": "mailer.change_outboundmessage",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = OutboundMessage.objects.none()
    serializer_class = OutboundMessageSerializer
    http_method_names = ["get", "post", "head", "options"]

    def retrieve(self, request, *args, **kwargs):
        message = self.get_object()
        return _versioned(OutboundMessageDetailSerializer(message).data, message)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        message = self.get_object()
        require_matching_etag(request, message)
        try:
            message = send_queue.cancel_message(message.pk)
        except ValueError as exc:
            raise ValidationError({"detail": [str(exc)]}) from None
        return _versioned(OutboundMessageDetailSerializer(message).data, message)

    def get_queryset(self):
        query = self.request.query_params
        return selectors.outbound_messages(keyword=query.get("q", ""), status=query.get("status", ""))

    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {"statuses": choices(OutboundStatus)}})


class SendSettingsViewSet(viewsets.GenericViewSet):
    """发信设置：全系统每日上限、发送时间、间隔；今日用量；各发件地址的启用和上限。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "mailer.view_sendsettings",
        "update_settings": "mailer.change_sendsettings",
        "update_mailbox": "mailer.change_mailbox",
    }
    serializer_class = SendSettingsPageSerializer
    queryset = SendSettings.objects.none()

    def _payload(self):
        config = SendSettings.load()
        now = timezone.now()
        sent = send_queue.sent_today(now)
        mailboxes = list(Mailbox.objects.order_by("email_address"))
        for mailbox in mailboxes:
            mailbox.sent_today = send_queue.sent_today(now, mailbox)
        return config, {
            "settings": SendSettingsSerializer(config).data,
            "today": {"sent": sent, "limit": config.daily_limit, "remaining": max(config.daily_limit - sent, 0)},
            "queued": OutboundMessage.objects.filter(status=OutboundStatus.QUEUED).count(),
            "mailboxes": MailboxSummarySerializer(mailboxes, many=True).data,
        }

    @extend_schema(responses=SendSettingsPageResponseSerializer)
    def list(self, request):
        config, data = self._payload()
        return _versioned(data, config)

    @extend_schema(request=SendSettingsSerializer, responses=SendSettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path="settings")
    def update_settings(self, request):
        config = SendSettings.load()
        require_matching_etag(request, config)
        serializer = SendSettingsSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        mailer_services.update_send_settings(data=serializer.validated_data)
        config, data = self._payload()
        return _versioned(data, config)

    @extend_schema(request=MailboxUpdateSerializer, responses=SendSettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path=r"mailboxes/(?P<mailbox_id>[0-9a-fA-F-]{36})")
    def update_mailbox(self, request, mailbox_id=None):
        mailbox = Mailbox.objects.filter(pk=mailbox_id).first()
        if mailbox is None:
            raise NotFound()
        require_matching_etag(request, mailbox)
        serializer = MailboxUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        allowed = serializer.validated_data
        if not allowed:
            raise ValidationError({"detail": ["只能修改启用状态和每日上限。"]})
        mailer_services.update_mailbox(mailbox=mailbox, data=allowed)
        config, data = self._payload()
        return _versioned(data, config)


class AISettingsViewSet(viewsets.GenericViewSet):
    """AI 模型设置：供应商、型号、推理强度、单价；多个 API Key（只写不读，加密保存）及各自用量、余额估算；测试连接。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "ai_gateway.view_aisettings",
        "update_settings": "ai_gateway.change_aisettings",
        "create_key": "ai_gateway.change_aisettings",
        "update_key": "ai_gateway.change_aisettings",
        "delete_key": "ai_gateway.change_aisettings",
        "test_connection": "ai_gateway.change_aisettings",
    }
    serializer_class = AISettingsPageSerializer
    queryset = AISettings.objects.none()

    @staticmethod
    def _usage(since):
        rows = LLMCallLog.objects.filter(created_at__gte=since)
        totals = rows.aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("cost_usd"))
        return {"calls": rows.count(), "failed": rows.filter(succeeded=False).count(),
                "input_tokens": totals["i"] or 0, "output_tokens": totals["o"] or 0, "cost_usd": totals["c"]}

    def _payload(self, config):
        resolved = ai_services.current_config(config)
        employee = config.updated_by_employee
        now = timezone.now()
        today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        keys = []
        for key in AIKey.objects.all():
            keys.append({
                "id": key.pk, "name": key.name, "hint": key.api_key_hint, "is_active": key.is_active,
                "priority": key.priority, "last_used_at": key.last_used_at, "last_error_code": key.last_error_code,
                "last_error_at": key.last_error_at, "balance_usd": key.balance_usd,
                "balance_recorded_at": key.balance_recorded_at, "version": etag_for_instance(key),
                **ai_services.key_usage(key),
            })
        return {
            "settings": {
                "provider": resolved.provider,
                "provider_source": "page" if config.provider else "env",
                "openai_model": resolved.model,
                "openai_base_url": resolved.base_url,
                "reasoning_effort": config.reasoning_effort,
                "input_price_per_m": config.input_price_per_m,
                "output_price_per_m": config.output_price_per_m,
                "env_key_available": bool(settings.OUTREACH_OPENAI_API_KEY),
                "updated_at": config.updated_at if config.updated_by_employee_id else None,
                "updated_by_name": getattr(employee, "display_name", "") or "",
            },
            "keys": keys,
            "reasoning_choices": ai_services.REASONING_EFFORTS,
            "usage_today": self._usage(today),
            "usage_30d": self._usage(now - timedelta(days=30)),
        }

    def _respond(self, response_status=status.HTTP_200_OK):
        config = AISettings.load()
        return _versioned(self._payload(config), config, response_status)

    def _key(self, request, key_id):
        key = AIKey.objects.filter(pk=key_id).first()
        if key is None:
            raise NotFound()
        require_matching_etag(request, key)
        return key

    @extend_schema(responses=AISettingsPageResponseSerializer)
    def list(self, request):
        return self._respond()

    @extend_schema(request=AISettingsUpdateSerializer, responses=AISettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path="settings")
    def update_settings(self, request):
        config = AISettings.load()
        require_matching_etag(request, config)
        serializer = AISettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        ai_services.update_ai_settings(data=serializer.validated_data, employee=request.employee)
        return self._respond()

    @extend_schema(request=AIKeyCreateSerializer, responses=AISettingsPageResponseSerializer)
    @action(detail=False, methods=["post"], url_path="keys")
    def create_key(self, request):
        serializer = AIKeyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ai_services.create_key(**serializer.validated_data, employee=request.employee)
        return self._respond(status.HTTP_201_CREATED)

    @extend_schema(request=AIKeyUpdateSerializer, responses=AISettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path=r"keys/(?P<key_id>[0-9a-fA-F-]{36})")
    def update_key(self, request, key_id=None):
        key = self._key(request, key_id)
        serializer = AIKeyUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        ai_services.update_key(key=key, data=serializer.validated_data)
        return self._respond()

    @extend_schema(request=None, responses=AISettingsPageResponseSerializer)
    @update_key.mapping.delete
    def delete_key(self, request, key_id=None):
        ai_services.delete_key(key=self._key(request, key_id))
        return self._respond()

    @extend_schema(request=AIConnectionTestRequestSerializer, responses=AIConnectionTestResponseSerializer)
    @action(detail=False, methods=["post"], url_path="test")
    def test_connection(self, request):
        serializer = AIConnectionTestRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = None
        if serializer.validated_data.get("key_id"):
            key = AIKey.objects.filter(pk=serializer.validated_data["key_id"]).first()
            if key is None:
                raise NotFound()
        return Response({"data": ai_services.test_connection(only_key=key)})


class TemplateSetViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """开发信模板：版本列表、编辑（未审定时）、审定、启用、复制为新版本。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.view_templateset",
        "retrieve": "outreach.view_templateset",
        "options": "outreach.view_templateset",
        "create": "outreach.add_templateset",
        "partial_update": "outreach.change_templateset",
        "save_letter": "outreach.change_templateset",
        "delete_letter": "outreach.change_templateset",
        "copy": "outreach.add_templateset",
        "approve": "outreach.approve_templateset",
        "activate": "outreach.approve_templateset",
        "deactivate": "outreach.approve_templateset",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = TemplateSet.objects.none()
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return (TemplateSet.objects.select_related("approved_by_employee").prefetch_related("letters")
                .order_by("-is_active", "-created_at"))

    def get_serializer_class(self):
        return TemplateSetListSerializer if self.action == "list" else TemplateSetDetailSerializer

    def _detail(self, pk, response_status=status.HTTP_200_OK):
        template_set = self.get_queryset().get(pk=pk)
        return _versioned(TemplateSetDetailSerializer(template_set).data, template_set, response_status)

    def _locked_target(self, request):
        template_set = self.get_object()
        require_matching_etag(request, template_set)
        return template_set

    @extend_schema(responses=TemplateSetResponseSerializer)
    def retrieve(self, request, *args, **kwargs):
        return self._detail(self.get_object().pk)

    @extend_schema(responses=TemplateOptionsResponseSerializer)
    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {
            "placeholders": [vars(item) for item in template_rules.PLACEHOLDERS],
            "required_language": template_rules.REQUIRED_LANGUAGE,
            "max_steps": template_rules.MAX_STEPS,
        }})

    @extend_schema(request=TemplateSetWriteSerializer, responses=TemplateSetResponseSerializer)
    def create(self, request):
        serializer = TemplateSetWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        template_set = services.create_template_set(data=serializer.validated_data)
        return self._detail(template_set.pk, status.HTTP_201_CREATED)

    @extend_schema(request=TemplateSetUpdateSerializer, responses=TemplateSetResponseSerializer)
    def partial_update(self, request, *args, **kwargs):
        template_set = self._locked_target(request)
        serializer = TemplateSetUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        services.update_template_set(template_set=template_set, data=serializer.validated_data)
        return self._detail(template_set.pk)

    @extend_schema(request=TemplateLetterWriteSerializer, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"], url_path="letters")
    def save_letter(self, request, pk=None):
        template_set = self._locked_target(request)
        serializer = TemplateLetterWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.save_template_letter(template_set=template_set, data=serializer.validated_data)
        return self._detail(template_set.pk)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["delete"], url_path=r"letters/(?P<letter_id>[0-9a-fA-F-]{36})")
    def delete_letter(self, request, pk=None, letter_id=None):
        template_set = self._locked_target(request)
        services.delete_template_letter(template_set=template_set, letter_id=letter_id)
        return self._detail(template_set.pk)

    @extend_schema(request=TemplateCopySerializer, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def copy(self, request, pk=None):
        source = self.get_object()
        serializer = TemplateCopySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        copy = services.copy_template_set(template_set=source, **serializer.validated_data)
        return self._detail(copy.pk, status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        template_set = self._locked_target(request)
        services.approve_template_set(template_set=template_set, actor_employee=request.employee)
        return self._detail(template_set.pk)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        template_set = self._locked_target(request)
        services.activate_template_set(template_set=template_set)
        return self._detail(template_set.pk)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        template_set = self._locked_target(request)
        services.deactivate_template_set(template_set=template_set)
        return self._detail(template_set.pk)
