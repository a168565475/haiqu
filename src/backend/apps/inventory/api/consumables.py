from decimal import Decimal

from django.db.models.functions import Coalesce, TruncDate
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_serializer, extend_schema_view
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access_control.module_operations import ACTION_OVERRIDES
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee

from ..consumable_selectors import consumable_stock, consumable_supplier_names
from ..consumable_services import issue_consumable, receive_consumable
from ..models import Consumable, ConsumableMovement, MaterialStockDirection


class ConsumableOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Consumable
        fields = ("id", "name", "specification", "unit")


class ConsumableStockSerializer(ConsumableOptionSerializer):
    total_in = serializers.DecimalField(max_digits=None, decimal_places=4, read_only=True)
    total_out = serializers.DecimalField(max_digits=None, decimal_places=4, read_only=True)
    available_quantity = serializers.DecimalField(max_digits=None, decimal_places=4, read_only=True)

    class Meta(ConsumableOptionSerializer.Meta):
        fields = (*ConsumableOptionSerializer.Meta.fields, "total_in", "total_out", "available_quantity")


class ConsumableMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsumableMovement
        fields = ("id", "direction", "quantity", "supplier_name", "unit_price", "recipient_name", "actor_name", "created_at", "source_reference", "source_date")


class ConsumableQuantitySerializer(serializers.Serializer):
    client_request_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0001"))


class ConsumableInboundSerializer(ConsumableQuantitySerializer):
    name = serializers.CharField(max_length=200)
    specification = serializers.CharField(max_length=200)
    unit = serializers.CharField(max_length=30)
    supplier_name = serializers.CharField(max_length=255)
    unit_price = serializers.DecimalField(
        max_digits=18, decimal_places=4, min_value=Decimal("0"), required=False, allow_null=True,
    )


class ConsumableOutboundSerializer(ConsumableQuantitySerializer):
    consumable_id = serializers.UUIDField()
    recipient_name = serializers.CharField(max_length=150)


class ConsumableOptionsResponse(serializers.Serializer):
    data = ConsumableOptionSerializer(many=True)
    supplier_names = serializers.ListField(child=serializers.CharField())


class ConsumableMovementResponse(serializers.Serializer):
    data = ConsumableMovementSerializer()


class ConsumablePageMeta(serializers.Serializer):
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    total = serializers.IntegerField()
    total_pages = serializers.IntegerField()


@extend_schema_serializer(many=False)
class ConsumableStockPage(serializers.Serializer):
    data = ConsumableStockSerializer(many=True)
    meta = ConsumablePageMeta()


@extend_schema_serializer(many=False)
class ConsumableMovementPage(serializers.Serializer):
    data = ConsumableMovementSerializer(many=True)
    meta = ConsumablePageMeta()


class ConsumableMovementFilterSerializer(serializers.Serializer):
    direction = serializers.ChoiceField(choices=MaterialStockDirection.choices, required=False)


PAGE_PARAMETERS = [OpenApiParameter("page", int), OpenApiParameter("page_size", int)]
MOVEMENT_PARAMETERS = [*PAGE_PARAMETERS, OpenApiParameter("direction", str, enum=list(MaterialStockDirection.values))]


@extend_schema_view(list=extend_schema(responses=ConsumableStockPage, parameters=PAGE_PARAMETERS))
class ConsumableViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Consumable.objects.all()
    serializer_class = ConsumableStockSerializer
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    action_permission_map = ACTION_OVERRIDES["ConsumableViewSet"]

    def get_queryset(self):
        if self.action == "list":
            return consumable_stock()
        return super().get_queryset()

    @extend_schema(responses=ConsumableOptionsResponse, filters=False)
    @action(detail=False)
    def options(self, request):
        return Response({
            "data": ConsumableOptionSerializer(self.get_queryset(), many=True).data,
            "supplier_names": list(consumable_supplier_names()),
        })

    @extend_schema(responses=ConsumableMovementPage, parameters=MOVEMENT_PARAMETERS, filters=False)
    @action(detail=True)
    def movements(self, request, pk=None):
        consumable = self.get_object()
        filters = ConsumableMovementFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        queryset = consumable.movements.order_by(
            Coalesce("source_date", TruncDate("created_at")).desc(), "-created_at", "-id",
        )
        if filters.validated_data.get("direction"):
            queryset = queryset.filter(direction=filters.validated_data["direction"])
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(ConsumableMovementSerializer(page, many=True).data)

    @extend_schema(request=ConsumableInboundSerializer, responses={200: ConsumableMovementResponse, 201: ConsumableMovementResponse})
    @action(detail=False, methods=["post"])
    def inbound(self, request):
        serializer = ConsumableInboundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        movement, created = receive_consumable(**serializer.validated_data, actor=request.employee, request=request)
        return self._movement_response(movement, created)

    @extend_schema(request=ConsumableOutboundSerializer, responses={200: ConsumableMovementResponse, 201: ConsumableMovementResponse})
    @action(detail=False, methods=["post"])
    def outbound(self, request):
        serializer = ConsumableOutboundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        movement, created = issue_consumable(**serializer.validated_data, actor=request.employee, request=request)
        return self._movement_response(movement, created)

    def _movement_response(self, movement, created):
        return Response(
            {"data": ConsumableMovementSerializer(movement).data},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
