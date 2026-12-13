from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Q, Sum
from drf_spectacular.utils import extend_schema, extend_schema_serializer
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from apps.access_control.module_operations import ACTION_OVERRIDES
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from .historical_payable_models import HistoricalPurchasePayableLine
from .purchase_payable_serializers import PurchasePayablePageMetaSerializer


class HistoricalPayableQuery(serializers.Serializer):
    q = serializers.CharField(max_length=200, required=False, allow_blank=True)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


class HistoricalPayableOutput(serializers.ModelSerializer):
    price_basis = serializers.CharField(source="source_data.balance_basis", read_only=True, allow_null=True)
    quantity = serializers.CharField(source="source_data.quantity", read_only=True, allow_null=True)
    unit_price = serializers.CharField(source="source_data.unit_price", read_only=True, allow_null=True)

    class Meta:
        model = HistoricalPurchasePayableLine
        fields = ("id", "party_name", "business_date", "document_number", "task_number", "item_name",
                  "specification", "amount", "source_row", "price_basis", "quantity", "unit_price")


class HistoricalPayableMeta(PurchasePayablePageMetaSerializer):
    party_count = serializers.IntegerField()
    amount_total = serializers.CharField()


@extend_schema_serializer(many=False)
class HistoricalPayablePage(serializers.Serializer):
    data = HistoricalPayableOutput(many=True)
    meta = HistoricalPayableMeta()


class HistoricalPayableViewSet(viewsets.GenericViewSet):
    queryset = HistoricalPurchasePayableLine.objects.all()
    serializer_class = HistoricalPayableOutput
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    action_permission_map = ACTION_OVERRIDES["HistoricalPayableViewSet"]
    pagination_class = StandardPageNumberPagination

    @extend_schema(parameters=[HistoricalPayableQuery], responses=HistoricalPayablePage)
    def list(self, request):
        return self._page(request, self.get_queryset())

    @extend_schema(parameters=[HistoricalPayableQuery], responses=HistoricalPayablePage)
    @action(detail=False, methods=["get"])
    def factories(self, request):
        return self._page(request, self.get_queryset().filter(factory_id__isnull=False))

    def _page(self, request, rows):
        query = HistoricalPayableQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        keyword = query.validated_data.get("q")
        if keyword:
            rows = rows.filter(Q(party_name__icontains=keyword) | Q(task_number__icontains=keyword)
                               | Q(document_number__icontains=keyword))
        totals = rows.aggregate(suppliers=Count("supplier", distinct=True), factories=Count("factory", distinct=True),
                                amount=Sum("amount", default=Decimal(0)))
        response = self.get_paginated_response(self.get_serializer(self.paginate_queryset(rows), many=True).data)
        response.data["meta"].update(
            party_count=totals["suppliers"] + totals["factories"],
            amount_total=format(totals["amount"].quantize(Decimal(".01"), rounding=ROUND_HALF_UP), "f"),
        )
        response["Cache-Control"] = "private, no-store"
        return response
