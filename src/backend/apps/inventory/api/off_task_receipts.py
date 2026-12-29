"""不在生产任务单里的成品入库接口。"""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee

from ..off_task_receipts import delete_off_task_receipt, off_task_options, submit_off_task_receipts
from ..receipt_permissions import DIRECT_FINISHED_PERMISSION
from .finished_receipts import DataResponse, read_data

MAX_QUANTITY = 9007199254740991


class OffTaskLine(serializers.Serializer):
    order_number = serializers.CharField(max_length=50, help_text='旧系统里的单号。')
    product_catalog_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    product_name = serializers.CharField(max_length=200)
    specification = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')
    actual_color = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    unit_id = serializers.UUIDField()
    received_quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY)
    quantity_per_box = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=MAX_QUANTITY, default=None)
    location_id = serializers.UUIDField()
    remark = serializers.CharField(max_length=3000, required=False, allow_blank=True, default='')


class OffTaskInput(serializers.Serializer):
    request_id = serializers.UUIDField()
    receipt_date = serializers.DateField()
    lines = OffTaskLine(many=True, allow_empty=False, max_length=100)


class OffTaskReceiptViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    serializer_class = DataResponse
    action_permission_map = {
        'create': DIRECT_FINISHED_PERMISSION, 'form_options': DIRECT_FINISHED_PERMISSION,
        'destroy': 'inventory.delete_finishedgoodsreceipt',
    }

    @extend_schema(request=OffTaskInput, responses={
        201: DataResponse, 200: DataResponse, **{code: OpenApiTypes.OBJECT for code in (400, 403, 409)}})
    def create(self, request):
        receipts, replayed = submit_off_task_receipts(request, read_data(OffTaskInput, request.data))
        items = [{'id': str(row.pk), 'receipt_number': row.receipt_number, 'status': row.status} for row in receipts]
        return Response({'data': {'items': items, 'replayed': replayed}}, status=200 if replayed else 201)

    @extend_schema(responses=DataResponse)
    @action(detail=False, methods=['get'], url_path='options')
    def form_options(self, request):
        return Response({'data': off_task_options(request)})

    @extend_schema(request=None, responses={204: None},
                   parameters=[OpenApiParameter('If-Match', str, location='header', required=True)])
    def destroy(self, request, pk=None):
        delete_off_task_receipt(request, serializers.UUIDField().run_validation(pk))
        return Response(status=204)
