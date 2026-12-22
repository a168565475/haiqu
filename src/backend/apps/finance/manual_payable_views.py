from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access_control.sales_policy import has_permission
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from .manual_payable_matching import (
    ReconciliationDecisionSerializer, ReconciliationResponseSerializer, reconciliation_rows, set_decision,
)
from .manual_payable_models import ManualPayable, ManualPayableLine
from .manual_payable_serializers import (
    ManualPayableCreate, ManualPayableOptionsResponse, ManualPayableOutput, ManualPayablePriceChange,
    ManualPayableQuery, ManualPayableResponse,
)
from .manual_payable_services import active_factories, confirm_manual, create_manual, material_suppliers, price_manual
from .payment_status_helper import annotate_payable_payment_progress, manual_covered_subquery
from .services import carry_etag


class ManualPayableViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = ManualPayable.objects.prefetch_related("lines")
    serializer_class = ManualPayableOutput
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    pagination_class = StandardPageNumberPagination
    action_permission_map = {
        "list": "finance.view_purchasepayable", "retrieve": "finance.view_purchasepayable",
        "party_options": "finance.view_purchasepayable", "create": "finance.add_purchasepayable",
        "partial_update": "finance.change_purchasepayable", "confirm": "finance.confirm_purchasepayable",
        "reconciliation": "finance.view_purchasepayable", "reconcile": "finance.confirm_purchasepayable",
    }

    def document(self, payable, *, status=200):
        annotated = annotate_payable_payment_progress(
            ManualPayable.objects.prefetch_related("lines"),
            fk_field="manual_payable_id",
            confirmed_status=ManualPayable.Status.CONFIRMED, covered=manual_covered_subquery(),
        ).get(pk=payable.pk)
        return Response({"data": ManualPayableOutput(annotated).data}, status=status,
                        headers={"ETag": etag_for_instance(annotated)})

    def get_queryset(self):
        queryset = annotate_payable_payment_progress(
            super().get_queryset(),
            fk_field="manual_payable_id",
            confirmed_status=ManualPayable.Status.CONFIRMED, covered=manual_covered_subquery(),
        )
        if self.action != "list" or getattr(self, "swagger_fake_view", False):
            return queryset
        query = ManualPayableQuery(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        party_type = query.validated_data.get("party_type")
        if party_type == "SUPPLIER":
            queryset = queryset.filter(supplier_id__isnull=False)
        elif party_type == "FACTORY":
            queryset = queryset.filter(factory_id__isnull=False)
        req_status = query.validated_data.get("status")
        if req_status in ("WAITING_PAYMENT", "PARTIALLY_PAID", "PAID"):
            queryset = queryset.filter(payment_status=req_status)
        elif req_status:
            queryset = queryset.filter(status=req_status)
        keyword = query.validated_data.get("q")
        if not keyword:
            return queryset
        task_lines = ManualPayableLine.objects.filter(payable_id=OuterRef("pk"), task_number__icontains=keyword)
        return queryset.filter(Q(party_name__icontains=keyword) | Q(document_number__icontains=keyword)
                               | Q(number__icontains=keyword) | Exists(task_lines))

    @extend_schema(parameters=[ManualPayableQuery], responses=ManualPayableOutput(many=True))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(responses=ManualPayableResponse)
    def retrieve(self, request, pk=None):
        return self.document(self.get_object())

    @extend_schema(request=ManualPayableCreate, responses={201: ManualPayableResponse, 200: ManualPayableResponse})
    @transaction.atomic
    def create(self, request):
        serializer = ManualPayableCreate(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        should_confirm = data.pop("confirm", False)
        if should_confirm and not has_permission(request, "finance.confirm_purchasepayable"):
            raise PermissionDenied("没有确认采购应付权限。")
        payable, created = create_manual(request, data)
        if should_confirm and payable.status == ManualPayable.Status.DRAFT:
            carry_etag(request, payable)
            payable = confirm_manual(request, payable.pk)
        return self.document(payable, status=201 if created else 200)

    @extend_schema(request=ManualPayablePriceChange, responses=ManualPayableResponse)
    @transaction.atomic
    def partial_update(self, request, pk=None):
        serializer = ManualPayablePriceChange(data=request.data)
        serializer.is_valid(raise_exception=True)
        should_confirm = serializer.validated_data.get("confirm", False)
        if should_confirm and not has_permission(request, "finance.confirm_purchasepayable"):
            raise PermissionDenied("没有确认采购应付权限。")
        payable = price_manual(request, pk, serializer.validated_data["lines"])
        if should_confirm and payable.status == ManualPayable.Status.DRAFT:
            carry_etag(request, payable)
            payable = confirm_manual(request, payable.pk)
        return self.document(payable)

    @extend_schema(request=None, responses=ManualPayableResponse)
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        return self.document(confirm_manual(request, pk))

    @extend_schema(responses=ManualPayableOptionsResponse)
    @action(detail=False, methods=["get"], url_path="options", url_name="options")
    def party_options(self, request):
        suppliers = material_suppliers().order_by("supplier_name", "supplier_number").values(
            "id", number=F("supplier_number"), name=F("supplier_name"))
        factories = active_factories().order_by("name", "factory_number").values("id", "name", number=F("factory_number"))
        return Response({"data": {"suppliers": list(suppliers), "factories": list(factories)}})

    @extend_schema(responses=ReconciliationResponseSerializer)
    @action(detail=True, methods=["get"])
    def reconciliation(self, request, pk=None):
        payable = self.get_object()
        return Response({"data": reconciliation_rows(manual_id=payable.pk)},
                        headers={"ETag": etag_for_instance(payable)})

    @extend_schema(request=ReconciliationDecisionSerializer, responses=ReconciliationResponseSerializer)
    @action(detail=True, methods=["post"])
    def reconcile(self, request, pk=None):
        serializer = ReconciliationDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rows = set_decision(request, pk, serializer.validated_data)
        return Response({"data": rows}, headers={"ETag": etag_for_instance(self.get_object())})
