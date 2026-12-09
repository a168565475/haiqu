from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance, require_matching_etag
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.mailer import queue as send_queue
from apps.mailer import services as mailer_services
from apps.mailer.models import Mailbox, OutboundMessage, OutboundStatus, SendSettings, Suppression, SuppressionReason

from .. import selectors, services
from ..models import CompanyType, LeadCompany, LeadGrade, LeadStatus
from .serializers import (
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
