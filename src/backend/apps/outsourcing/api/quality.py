from decimal import Decimal

from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field, extend_schema_serializer
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.access_control import module_policy
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.permissions import HasActiveEmployee
from ..quality_models import OutsourcingQualityLine, OutsourcingQualityReceipt
from ..quality_services import (QUALITY_CONFIRM, QUALITY_VIEW, confirm_quality, disposition_zones,
                               filter_quality_receipts, quality_receipts_for_read, reopen_quality, require_quality_schema)


class QualityAccess(BasePermission):
    def has_permission(self, request, view):
        codes = (QUALITY_CONFIRM,) if view.action in ('confirm', 'reopen') else (QUALITY_VIEW, QUALITY_CONFIRM)
        return any(module_policy.has_permission(request, code) for code in codes)


class QualityFilters(serializers.Serializer):
    quality = serializers.ChoiceField(choices=['PENDING', 'CHECKED'], default='PENDING')
    q = serializers.CharField(max_length=200, allow_blank=True, default='')


class QualityLineResult(serializers.ModelSerializer):
    zone_name = serializers.CharField(source='zone.zone_name', default='')
    target_zone_name = serializers.CharField(source='target_zone.zone_name', default='')
    target_zone_id = serializers.UUIDField(allow_null=True)

    class Meta:
        model = OutsourcingQualityLine
        fields = ['id', 'source_line_id', 'product_name', 'part_name', 'unit', 'factory_name', 'zone_name',
                  'received_quantity', 'initial_defective_quantity', 'initial_defect_reason', 'accepted_quantity',
                  'defective_quantity', 'defect_reason', 'target_zone_id', 'target_zone_name']


class QualityReceiptRow(serializers.ModelSerializer):
    production_task_number = serializers.CharField(source='production_task.task_number', default='')
    received_by_name = serializers.CharField(source='received_by.display_name', default='')
    checked_by_name = serializers.CharField(source='checked_by.display_name', default='')
    factory_names = serializers.SerializerMethodField()
    can_confirm = serializers.BooleanField()
    can_reopen = serializers.BooleanField()

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_factory_names(self, obj):
        return sorted({line.factory_name for line in obj.lines.all() if line.factory_name})

    class Meta:
        model = OutsourcingQualityReceipt
        fields = ['id', 'source_kind', 'source_id', 'order_id', 'order_number', 'receipt_number', 'receipt_date',
                  'production_task_number', 'craft_name', 'factory_names', 'received_by_name', 'status',
                  'checked_by_name', 'checked_at', 'can_confirm', 'can_reopen']


@extend_schema_serializer(many=False)
class QualityReceiptPage(serializers.Serializer):
    data = QualityReceiptRow(many=True)
    meta = serializers.DictField(child=serializers.IntegerField())


class QualityZone(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class QualityReceiptDetail(QualityReceiptRow):
    lines = QualityLineResult(many=True)
    etag = serializers.SerializerMethodField()
    disposition_zones = serializers.SerializerMethodField()

    def get_etag(self, obj) -> str:
        return etag_for_instance(obj)

    @extend_schema_field(serializers.DictField(child=QualityZone(many=True)))
    def get_disposition_zones(self, obj):
        return disposition_zones() if obj.can_confirm else {'DEFECTIVE': [], 'AVAILABLE': []}

    class Meta(QualityReceiptRow.Meta):
        fields = [*QualityReceiptRow.Meta.fields, 'etag', 'lines', 'disposition_zones']


class QualityReceiptResponse(serializers.Serializer):
    data = QualityReceiptDetail()


class QualityLineInput(serializers.Serializer):
    id = serializers.UUIDField()
    accepted_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal(0))
    defective_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal(0))
    defect_reason = serializers.CharField(max_length=2000, allow_blank=True, default='')
    target_zone_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        for field in ('accepted_quantity', 'defective_quantity'):
            if attrs[field] != attrs[field].to_integral_value():
                raise serializers.ValidationError({field: '外发加工件按整数收货，检验数量须填写整数。'})
        if attrs['defective_quantity'] and not attrs['defect_reason']:
            raise serializers.ValidationError({'defect_reason': '有不良数量时须填写原因。'})
        return attrs


class QualityConfirmation(serializers.Serializer):
    lines = QualityLineInput(many=True, allow_empty=False)

    def validate_lines(self, lines):
        if len({row['id'] for row in lines}) != len(lines):
            raise serializers.ValidationError('检验明细重复，请每行只提交一次。')
        return lines


class OutsourcingQualityReceiptViewSet(viewsets.GenericViewSet):
    permission_classes = [HasActiveEmployee, QualityAccess]
    serializer_class = QualityReceiptRow
    queryset = OutsourcingQualityReceipt.objects.none()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_quality_schema()

    @extend_schema(parameters=[QualityFilters], responses=QualityReceiptPage)
    def list(self, request):
        query = QualityFilters(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = filter_quality_receipts(quality_receipts_for_read(request), query.validated_data['quality'],
                                       query.validated_data['q']).prefetch_related(
            Prefetch('lines', queryset=OutsourcingQualityLine.objects.only('receipt_id', 'factory_name')))
        return self.get_paginated_response(QualityReceiptRow(self.paginate_queryset(rows), many=True).data)

    @extend_schema(responses=QualityReceiptResponse)
    def retrieve(self, request, pk=None):
        rows = quality_receipts_for_read(request).prefetch_related(
            Prefetch('lines', queryset=OutsourcingQualityLine.objects.select_related('zone', 'target_zone')))
        receipt = get_object_or_404(rows, pk=pk)
        return Response({'data': QualityReceiptDetail(receipt).data}, headers={'ETag': etag_for_instance(receipt)})

    @extend_schema(parameters=[OpenApiParameter(name='If-Match', location=OpenApiParameter.HEADER, required=True)],
                   request=QualityConfirmation, responses=QualityReceiptResponse)
    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        submitted = QualityConfirmation(data=request.data)
        submitted.is_valid(raise_exception=True)
        confirm_quality(request, pk, submitted.validated_data['lines'])
        return self.retrieve(request, pk)

    @extend_schema(parameters=[OpenApiParameter(name='If-Match', location=OpenApiParameter.HEADER, required=True)],
                   request=None, responses=QualityReceiptResponse)
    @action(detail=True, methods=['post'])
    def reopen(self, request, pk=None):
        reopen_quality(request, pk)
        return self.retrieve(request, pk)
