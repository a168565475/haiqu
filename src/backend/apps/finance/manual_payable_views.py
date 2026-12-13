from django.db.models import Exists, F, OuterRef, Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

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
        return Response({"data": ManualPayableOutput(payable).data}, status=status,
                        headers={"ETag": etag_for_instance(payable)})

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != "list" or getattr(self, "swagger_fake_view", False):
            return queryset
        query = ManualPayableQuery(data=self.request.query_params)
        query.is_valid(raise_exception=True)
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
    def create(self, request):
        serializer = ManualPayableCreate(data=request.data)
        serializer.is_valid(raise_exception=True)
        payable, created = create_manual(request, serializer.validated_data)
        return self.document(payable, status=201 if created else 200)

    @extend_schema(request=ManualPayablePriceChange, responses=ManualPayableResponse)
    def partial_update(self, request, pk=None):
        serializer = ManualPayablePriceChange(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.document(price_manual(request, pk, serializer.validated_data["lines"]))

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
