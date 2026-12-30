"""成品概况和旧单资料。"""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access_control.module_operations import ACTION_OVERRIDES
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee

from ..finished_overview import finished_overview, legacy_data, legacy_order, update_legacy_order
from .finished_receipts import DataResponse


class LegacyFinishedOrderInput(serializers.Serializer):
    order_quantity = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=9007199254740991)
    ship_date = serializers.DateField(required=False, allow_null=True)
    closed = serializers.BooleanField(required=False)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({name: '不允许修改该字段。' for name in unknown})
        if not attrs:
            raise serializers.ValidationError('请至少填写一项要修改的资料。')
        return attrs


class FinishedOverviewViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    action_permission_map = ACTION_OVERRIDES['FinishedOverviewViewSet']

    @extend_schema(responses={200: DataResponse, 403: OpenApiTypes.OBJECT})
    def overview(self, request):
        return Response({'data': finished_overview(request)})


ETAG = OpenApiParameter('ETag', str, location='header', response=[200])


class LegacyFinishedOrderViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    action_permission_map = ACTION_OVERRIDES['LegacyFinishedOrderViewSet']

    @staticmethod
    def _response(row):
        return Response({'data': legacy_data(row)}, headers={'ETag': etag_for_instance(row)})

    @extend_schema(parameters=[ETAG], responses={200: DataResponse, 403: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def retrieve(self, request, pk=None):
        return self._response(legacy_order(request, pk))

    @extend_schema(
        parameters=[ETAG, OpenApiParameter('If-Match', str, location='header', required=True)],
        request=LegacyFinishedOrderInput,
        responses={200: DataResponse, **{status: OpenApiTypes.OBJECT for status in (400, 403, 404, 412, 428)}},
    )
    def partial_update(self, request, pk=None):
        serializer = LegacyFinishedOrderInput(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return self._response(update_legacy_order(request, pk, serializer.validated_data))
