"""跟单丝印只注册经任务归属过滤的读接口和建总单入口。"""
from django.urls import path
from django.db.models import CharField, Value
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes, PolymorphicProxySerializer
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from ..pickup_selectors import pickup_permission, pickup_result, pickup_targets
from ..plan_services import plan_source_context
from ..printing_todos import unordered_printing_tasks
from ..tube_selectors import (printing_source, product_display, product_summary, saved_orders_for_permission,
                              source_factory_options, tube_options)
from ..unified_selectors import UnifiedOrderFilters, _tube_candidates, order_fields, unified_order_rows
from .sewing_workbench import SewingUnordered
from .tube_serializers import SewingGroupWriteSerializer, TubeOrderWriteSerializer
from .tube_views import TubeOutsourcingOrderViewSet


def require_print_product(attrs):
    if not attrs.get('product_line_id') and not attrs.get('schedule_product_id'):
        raise serializers.ValidationError({'product_line_id': '请选择生产任务中的产品。'})
    if not attrs.get('is_plan'):
        raise serializers.ValidationError('跟单入口仅支持裁片丝印总单。')
    return attrs


class CutPiecePrintingSourceSerializer(serializers.Serializer):
    product_line_id = serializers.UUIDField(required=False)
    schedule_product_id = serializers.UUIDField(required=False, allow_null=True)
    craft_id = serializers.UUIDField()
    source_kind = serializers.ChoiceField(choices=['CUTTING'], default='CUTTING')
    is_plan = serializers.BooleanField(default=True)
    category = serializers.ChoiceField(choices=['screen_printing'], required=False)

    def validate(self, attrs):
        if 'plan_id' in self.initial_data or 'zone_id' in self.initial_data:
            raise serializers.ValidationError('裁片丝印建单不选择库存来源。')
        return require_print_product(attrs)


class CutPiecePrintingWriteSerializer(TubeOrderWriteSerializer):
    product_line_id = serializers.UUIDField(required=False)
    schedule_product_id = serializers.UUIDField(required=False, allow_null=True)
    source_kind = serializers.ChoiceField(choices=['CUTTING'])

    def validate(self, attrs):
        return require_print_product(super().validate(attrs))


class PrintingUnordered(SewingUnordered):
    as_of = serializers.DateField()


class CutPiecePrintingViewSet(TubeOutsourcingOrderViewSet):
    printing = True
    write_serializer = CutPiecePrintingWriteSerializer

    @extend_schema(parameters=[CutPiecePrintingSourceSerializer], responses=OpenApiTypes.OBJECT)
    def source_context(self, request):
        serializer = CutPiecePrintingSourceSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        line, product, craft = printing_source(request, serializer.validated_data)
        context = plan_source_context(schedule_product=product, printing_line=line, source_kind='CUTTING',
                                      zone=None, craft=craft, for_plan=True)
        context['rows'] = [{key: value for key, value in row.items() if key not in {'input_identity', 'snapshot'}}
                           for row in context['rows']]
        units = {row['unit'] for row in context['rows']}
        return Response({'data': {**tube_options(request, category='screen_printing', permission=CUT_PIECE_PRINTING),
            **context, **product_summary(product, product_line=line), **product_display(product, printing=True, product_line=line),
            'craft_name': craft.name, 'output_unit': units.pop() if len(units) == 1 else '',
            'material_rows': [], 'material_category': '辅料', 'zone_id': None,
            'factories': source_factory_options(request, craft, CUT_PIECE_PRINTING)}})

    @extend_schema(responses=PrintingUnordered)
    def unordered(self, request):
        """该开还没开的丝印单。"""
        today = timezone.localdate()
        return Response({'data': PrintingUnordered({**unordered_printing_tasks(request, today), 'as_of': today}).data})

    @extend_schema(request=PolymorphicProxySerializer(component_name='PrintingPlanCreate',
        serializers=[CutPiecePrintingWriteSerializer, SewingGroupWriteSerializer], resource_type_field_name=None),
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT})
    def create(self, request):
        return super().create(request)

    @extend_schema(parameters=[UnifiedOrderFilters], responses=OpenApiTypes.OBJECT)
    def list(self, request):
        serializer = UnifiedOrderFilters(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        filters.pop('warehouse_stage', None)
        orders = saved_orders_for_permission(request, CUT_PIECE_PRINTING)
        candidates = _tube_candidates(request, filters, queryset=orders,
            detail_access=Value('CUT_PIECE_PRINTING', output_field=CharField())).order_by(*order_fields(filters))
        page = list(self.paginate_queryset(candidates.values('id', 'record_type', 'unified_source', 'unified_access')))
        return self.get_paginated_response(unified_order_rows(request, page, filters))

    def _require_pickup(self, request):
        permission = pickup_permission(request)
        if permission is None:
            raise PermissionDenied('当前账号不能登记拉货。')
        return permission

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT, parameters=[
        OpenApiParameter('id', OpenApiTypes.UUID, location=OpenApiParameter.PATH)])
    def pickup_targets(self, request, pk=None):
        """登记拉货能送到哪些车缝单、每种裁片能拉多少；不能送的也列出来，写原因。"""
        permission = self._require_pickup(request)
        order = self._get_detail_order(request, pk)
        if not order.is_plan:
            raise Http404
        return Response({'data': pickup_targets(order, request, permission)})

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT, parameters=[
        OpenApiParameter('request_id', OpenApiTypes.UUID, location=OpenApiParameter.PATH)])
    def pickup_result(self, request, request_id=None):
        """上一笔没收到结果时来问：本人用这个编号登记的拉货在不在。"""
        self._require_pickup(request)
        return Response({'data': {'registered': pickup_result(request, request_id)}})


printing = CutPiecePrintingViewSet.as_view
urlpatterns = [
    path('cut-piece-printing-orders/', printing({'get': 'list', 'post': 'create'}), name='cut-piece-printing-list'),
    path('cut-piece-printing-orders/options/', printing({'get': 'options'}), name='cut-piece-printing-options'),
    path('cut-piece-printing-orders/unordered/', printing({'get': 'unordered'}), name='cut-piece-printing-unordered'),
    path('cut-piece-printing-orders/source-context/', printing({'get': 'source_context'}), name='cut-piece-printing-source-context'),
    path('cut-piece-printing-orders/product-images/<uuid:schedule_product_id>/<uuid:file_id>/', printing({'get': 'product_image'}), name='cut-piece-printing-product-image'),
    path('cut-piece-printing-orders/product-lines/<uuid:product_line_id>/images/<uuid:file_id>/', printing({'get': 'product_image'}), name='cut-piece-printing-line-image'),
    path('cut-piece-printing-orders/by-request/<uuid:request_id>/', printing({'get': 'by_request'}), name='cut-piece-printing-by-request'),
    path('cut-piece-printing-orders/pickup-result/<uuid:request_id>/', printing({'get': 'pickup_result'}), name='cut-piece-printing-pickup-result'),
    path('cut-piece-printing-orders/<uuid:pk>/pickup-targets/', printing({'get': 'pickup_targets'}), name='cut-piece-printing-pickup-targets'),
    path('cut-piece-printing-orders/<uuid:pk>/', printing({'get': 'retrieve'}), name='cut-piece-printing-detail'),
]
