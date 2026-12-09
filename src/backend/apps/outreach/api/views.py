from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.mailer.models import OutboundMessage, OutboundStatus, Suppression, SuppressionReason

from .. import selectors, services
from ..models import CompanyType, LeadCompany, LeadGrade, LeadStatus
from .serializers import (
    LeadCompanyCreateSerializer,
    LeadCompanyDetailSerializer,
    LeadCompanyListSerializer,
    OutboundMessageSerializer,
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


class OutboundMessageViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "mailer.view_outboundmessage",
        "options": "mailer.view_outboundmessage",
    }
    queryset = OutboundMessage.objects.none()
    serializer_class = OutboundMessageSerializer

    def get_queryset(self):
        query = self.request.query_params
        return selectors.outbound_messages(keyword=query.get("q", ""), status=query.get("status", ""))

    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {"statuses": choices(OutboundStatus)}})
