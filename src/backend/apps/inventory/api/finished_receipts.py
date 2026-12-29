from django.db.models import Q, Sum, Count, Max
from django.db.models.functions import Coalesce, TruncDate
from ..product_identity import finished_product_selection_key
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.core.api.concurrency import etag_for_instance
from apps.production_scheduling.selectors import schedule_items_for_category
from ..assembly_receipts import (
    assembly_task_context,
    load_context,
    submit_assembly_batch,
    submit_assembly_receipt,
    confirm_pending_assembly_receipt,
    assembly_candidates,
    delete_pending_assembly_receipt,
)
from ..receipt_permissions import DIRECT_FINISHED_PERMISSION, can_delete_pending_receipt, receipt_record_workshops
from ..off_task_receipts import can_delete_off_task_receipt
from ..receipt_color_batches import confirm_finished_batch
from ..models import FinishedGoodsReceipt, FinishedGoodsReceiptStatus
from ..selectors import receipt_batches, require_inventory_overview, scoped_finished_receipts, with_receipt_batch_key
from .serializers import FinishedGoodsReceiptSerializer, FinishedGoodsInventoryScopeSerializer


class DataResponse(serializers.Serializer):
    data = serializers.DictField()


class AssemblyCandidateQuery(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=150, default='')
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=50)
    page_by = serializers.ChoiceField(choices=['product', 'task'], default='product')


class AssemblyInput(serializers.Serializer):
    request_id = serializers.UUIDField()
    schedule_product_id = serializers.UUIDField()
    location_id = serializers.UUIDField(required=False)
    receipt_date = serializers.DateField()
    received_quantity = serializers.IntegerField(min_value=1, max_value=9007199254740991)
    quantity_per_box = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9007199254740991, default=None)
    actual_color = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    remark = serializers.CharField(required=False, allow_blank=True, max_length=3000, default='')


class AssemblyPreviewInput(serializers.Serializer):
    schedule_product_id = serializers.UUIDField()
    include_task = serializers.BooleanField(required=False, default=False, help_text='同时返回该任务可入库的其他装配款色。')


class AssemblyBatchLine(serializers.Serializer):
    schedule_product_id = serializers.UUIDField()
    received_quantity = serializers.IntegerField(min_value=1, max_value=9007199254740991)


class AssemblyBatchInput(serializers.Serializer):
    request_id = serializers.UUIDField()
    schedule_product_id = serializers.UUIDField(help_text='打开整单预览时的排产产品。')
    receipt_date = serializers.DateField()
    lines = AssemblyBatchLine(many=True, allow_empty=False, help_text='仅提交已填写数量的产品行。')

    def validate_lines(self, rows):
        if len({row['schedule_product_id'] for row in rows}) != len(rows):
            raise serializers.ValidationError('同一产品行只能填写一次入库数量。')
        return rows


class AssemblyConfirmation(serializers.Serializer):
    location_id = serializers.UUIDField(required=False)
    quantity_per_box = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9007199254740991)


class WarehouseBatchLine(AssemblyBatchLine, AssemblyConfirmation):
    location_id = serializers.UUIDField()


class WarehouseBatchInput(AssemblyBatchInput):
    lines = WarehouseBatchLine(many=True, allow_empty=False)


class FinishedPlacement(AssemblyConfirmation):
    id = serializers.UUIDField()
    etag = serializers.CharField(max_length=128)
    location_id = serializers.UUIDField()


class FinishedBatchConfirmation(serializers.Serializer):
    items = FinishedPlacement(many=True, min_length=2, allow_empty=False)

    def validate_items(self, items):
        if len({item['id'] for item in items}) != len(items):
            raise serializers.ValidationError('同一成品入库单只能确认一次。')
        return items


class Filters(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=150, default='')
    source = serializers.ChoiceField(choices=['','ASSEMBLY','WAREHOUSE_DIRECT','PRODUCTION_ORDER','SAMPLE_INVENTORY','OFF_TASK'], default='')
    exclude_sample = serializers.BooleanField(default=False)
    status = serializers.ChoiceField(choices=FinishedGoodsReceiptStatus.values, required=False)
    warehouse_history = serializers.BooleanField(default=False)
    group_pending = serializers.BooleanField(default=False, help_text='仓库待入库按一次装配提交分页，保留原单明细。')
    group_by_submission = serializers.BooleanField(default=False, help_text='同次提交且状态相同的入库记录合成一行，保留每款原单及库位。')
    warehouse_id = serializers.UUIDField(required=False)
    zone_id = serializers.UUIDField(required=False)
    schedule_product_id = serializers.UUIDField(required=False)
    product_line_id = serializers.UUIDField(required=False)
    production_task_id = serializers.UUIDField(required=False)
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=50)


def read_data(serializer_class, data):
    serializer=serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def record_queryset(request):
    return scoped_finished_receipts(receipt_batches(), request).select_related('assembly_source').annotate(
        business_date=Coalesce('assembly_source__receipt_date', 'off_task_source__receipt_date', TruncDate('received_at')))


def record_payload(row, request=None):
    result = dict(FinishedGoodsReceiptSerializer(row).data)
    source = getattr(row,'assembly_source',None)
    result.update(etag=etag_for_instance(row), can_delete=(can_delete_off_task_receipt(request, row) if row.source_type == 'OFF_TASK'
                    else bool(source and can_delete_pending_receipt(request, row, 'ASSEMBLY'))),
        receipt_date=str(row.business_date), schedule_number='', received_before=None, received_after=None,
        maximum_receivable=None, source_type_display='生产入库' if row.source_type=='PRODUCTION_ORDER' else row.get_source_type_display())
    if source:
        result.update(source_type='ASSEMBLY',source_type_display='仓库直入' if source.snapshot.get('warehouse_direct') else '装配入库',
            schedule_number=source.snapshot.get('schedule_number',''),
            received_before=source.snapshot.get('received_total'),received_after=source.snapshot.get('received_after'),
            maximum_receivable=source.snapshot.get('maximum_receivable'))
    return result


def grouped_receipt_records(rows, matches, request, filters):
    # 装配整批申请的 payload_hash 包含原始 request_id。按它分页，先命中原单号再展开整批。
    rows = with_receipt_batch_key(rows)
    matches = with_receipt_batch_key(matches)
    if filters['q']:
        matches = matches.filter(receipt_query(filters['q']))
    keys = matches.order_by().values('batch_key', 'status').annotate(
        date=Max('business_date'), submitted=Max('received_at')).order_by('-date', '-submitted', 'batch_key', 'status')
    total = keys.count()
    start = (filters['page'] - 1) * filters['page_size']
    members = {(row['batch_key'], row['status']): [] for row in keys[start:start + filters['page_size']]}
    for row in rows.filter(batch_key__in={key for key, _ in members}).order_by(
            'assembly_source__schedule_product__line_number', 'receipt_number', 'pk'):
        batch = members.get((row.batch_key, row.status))
        if batch is not None:
            batch.append(record_payload(row, request))
    items = []
    for batch in members.values():
        if not batch:
            continue
        if len(batch) == 1:
            items.append(batch[0])
            continue
        totals = {}
        for part in batch:
            unit = part['unit_name']
            totals[unit] = totals.get(unit, 0) + int(part['received_quantity'])
        summary = {**batch[0], 'batch_items': batch, 'can_delete': False, 'quantity_totals': totals,
                   'received_quantity': next(iter(totals.values())) if len(totals) == 1 else None,
                   'unit_name': next(iter(totals)) if len(totals) == 1 else ''}
        for name in ('item_number_snapshot', 'product_code_snapshot', 'product_name_snapshot', 'specification_snapshot',
                     'warehouse_name', 'zone_name', 'location_number'):
            values = list(dict.fromkeys(part[name] for part in batch))
            summary[name] = values[0] if len(values) == 1 else '、'.join(str(value or '—') for value in values)
        items.append(summary)
    return {'items': items, 'total': total}


def receipt_query(value):
    return (Q(receipt_number__icontains=value) | Q(task_number_snapshot__icontains=value) |
            Q(order_number_snapshot__icontains=value) | Q(product_number_snapshot__icontains=value) |
            Q(product_name_snapshot__icontains=value) | Q(product_code_snapshot__icontains=value) |
            Q(actual_color__icontains=value))


class AssemblyReceiptViewSet(viewsets.ViewSet):
    permission_classes=[IsAuthenticated,HasActiveEmployee,BusinessActionPermission]
    serializer_class=DataResponse
    action_permission_map={key:'inventory.add_finishedgoodsreceipt' for key in ['preview','create','batch','candidates']}
    action_permission_map['confirm'] = 'inventory.confirm_finishedgoodsreceipt'
    action_permission_map['confirm_batch'] = action_permission_map['confirm']
    action_permission_map['destroy'] = 'inventory.delete_finishedgoodsreceipt'
    action_permission_map.update(dict.fromkeys(('warehouse_candidates', 'warehouse_preview', 'warehouse_batch'),
                                               DIRECT_FINISHED_PERMISSION))

    @extend_schema(request=None, parameters=[OpenApiParameter('If-Match', str, location='header', required=True)], responses={204: None})
    def destroy(self, request, pk=None):
        pk = serializers.UUIDField().run_validation(pk)
        delete_pending_assembly_receipt(request, pk)
        return Response(status=204)

    @extend_schema(parameters=[AssemblyPreviewInput], responses=DataResponse)
    @action(detail=False,methods=['get'])
    def preview(self,request):
        return self._preview(request, warehouse_direct=False)

    @extend_schema(parameters=[AssemblyPreviewInput, OpenApiParameter('ETag', str, location='header', response=True)],
                   responses={200: DataResponse, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT,
                              404: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT})
    @action(detail=False, methods=['get'], url_path='warehouse-preview')
    def warehouse_preview(self, request):
        return self._preview(request, warehouse_direct=True)

    def _preview(self, request, *, warehouse_direct):
        data = read_data(AssemblyPreviewInput, request.query_params)
        plan_id = data['schedule_product_id']
        if data['include_task'] or warehouse_direct:
            contexts, etag = assembly_task_context(request, plan_id, warehouse_direct=warehouse_direct)
            plan, _, result, _ = contexts.pop(plan_id)
            result['production_task_id'] = str(plan.schedule.production_task_id)
            result['other_products'] = [dict(values, etag=version) for _, _, values, version in contexts.values()]
        else:
            _, _, result, etag = load_context(request, plan_id)
        result['etag']=etag
        return Response({'data':result},headers={'ETag':etag})

    @extend_schema(request=AssemblyBatchInput, responses={201: DataResponse, 200: DataResponse},
                   parameters=[OpenApiParameter('If-Match', str, location='header', required=True)])
    @action(detail=False, methods=['post'])
    def batch(self, request):
        values = read_data(AssemblyBatchInput, request.data)
        return self._batch(request, values, warehouse_direct=False)

    @extend_schema(request=WarehouseBatchInput, responses={201: DataResponse, 200: DataResponse, 400: OpenApiTypes.OBJECT,
                   403: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT,
                   412: OpenApiTypes.OBJECT, 428: OpenApiTypes.OBJECT},
                   parameters=[OpenApiParameter('If-Match', str, location='header', required=True)])
    @action(detail=False, methods=['post'], url_path='warehouse-batch')
    def warehouse_batch(self, request):
        return self._batch(request, read_data(WarehouseBatchInput, request.data), warehouse_direct=True)

    def _batch(self, request, values, *, warehouse_direct):
        receipts, replayed = submit_assembly_batch(request, values, warehouse_direct=warehouse_direct)
        items = [{'id': str(row.pk), 'receipt_number': row.receipt_number, 'status': row.status,
                  'schedule_product_id': str(line['schedule_product_id'])}
                 for line, row in zip(values['lines'], receipts)]
        return Response({'data': {'items': items, 'replayed': replayed}}, status=200 if replayed else 201)

    @extend_schema(parameters=[AssemblyCandidateQuery], responses=DataResponse)
    @action(detail=False, methods=['get'])
    def candidates(self, request):
        data = read_data(AssemblyCandidateQuery, request.query_params)
        result = assembly_candidates(request, **data)
        return Response({'data': result})

    @extend_schema(parameters=[AssemblyCandidateQuery], responses={200: DataResponse, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT})
    @action(detail=False, methods=['get'], url_path='warehouse-candidates')
    def warehouse_candidates(self, request):
        data = read_data(AssemblyCandidateQuery, request.query_params)
        return Response({'data': assembly_candidates(request, warehouse_direct=True, **data)})

    @extend_schema(request=AssemblyInput,responses={201:DataResponse,200:DataResponse})
    def create(self,request):
        data=read_data(AssemblyInput,request.data)
        receipt,replayed=submit_assembly_receipt(request,data)
        return Response({'data':{'id':str(receipt.pk),'receipt_number':receipt.receipt_number,
                                 'status':receipt.status,'replayed':replayed}},status=200 if replayed else 201,
                        headers={'ETag': etag_for_instance(receipt)})

    @extend_schema(request=AssemblyConfirmation, responses=DataResponse,
                   parameters=[OpenApiParameter('If-Match', str, location='header')])
    @action(detail=True, methods=['post'], url_path='confirm')
    def confirm(self, request, pk=None):
        pk = serializers.UUIDField().run_validation(pk)
        receipt, replayed = confirm_pending_assembly_receipt(request, pk, read_data(AssemblyConfirmation, request.data))
        return Response({'data': {'id': str(receipt.pk), 'receipt_number': receipt.receipt_number,
                                  'status': receipt.status, 'replayed': replayed}})

    @extend_schema(request=FinishedBatchConfirmation,
                   responses={200: DataResponse, **{code: OpenApiTypes.OBJECT for code in (400, 403, 404, 409, 412, 428)}},
                   parameters=[OpenApiParameter('If-Match', str, location='header', required=True)])
    @action(detail=False, methods=['post'], url_path='confirm-batch')
    def confirm_batch(self, request):
        results = confirm_finished_batch(request, read_data(FinishedBatchConfirmation, request.data)['items'])
        return Response({'data': {'items': [{'id': str(row.pk), 'receipt_number': row.receipt_number,
            'status': row.status} for row, _ in results], 'replayed': all(replay for _, replay in results)}})


class FinishedRecordViewSet(viewsets.ViewSet):
    permission_classes=[IsAuthenticated,HasActiveEmployee,BusinessActionPermission]
    serializer_class=DataResponse
    action_permission_map={key:'inventory.view_finishedgoodsreceipt' for key in ['list','retrieve','locations']}

    @extend_schema(parameters=[Filters])
    def list(self,request):
        data=read_data(Filters,request.query_params)
        if data['warehouse_history']:
            require_inventory_overview(request, 'inventory.view_finishedgoodsreceipt')
        rows=record_queryset(request)
        if 'status' in data:
            rows=rows.filter(status=data['status'])
        if data['exclude_sample']:rows=rows.exclude(source_type='SAMPLE_INVENTORY')
        if data['source']=='ASSEMBLY':
            rows = rows.filter(assembly_source__isnull=False)
            if data['warehouse_history']:
                rows = rows.exclude(assembly_source__snapshot__contains={'warehouse_direct': True})
        elif data['source']=='WAREHOUSE_DIRECT':
            rows = rows.filter(assembly_source__snapshot__contains={'warehouse_direct': True})
        elif data['source']:rows=rows.filter(source_type=data['source'],assembly_source__isnull=True)
        # 原单号或某款只用来找批次，展开仍受上面的权限、状态和来源约束。
        batch_rows = rows
        for field,lookup in [('warehouse_id','location__zone__warehouse_id'),('zone_id','location__zone_id')]:
            if field in data:rows=rows.filter(**{lookup:data[field]})
        if 'schedule_product_id' in data:
            plan=get_object_or_404(schedule_items_for_category(request,'ASSEMBLY'),pk=data['schedule_product_id'])
            rows=rows.filter(production_task_product_id=plan.product_line_id)
        if 'product_line_id' in data:
            rows=rows.filter(production_task_product_id=data['product_line_id'])
        if 'production_task_id' in data:
            rows=rows.filter(production_task_product__production_task_id=data['production_task_id'])
        if data['group_by_submission'] or (data['group_pending'] and data.get('status') == 'PENDING'):
            return Response({'data': grouped_receipt_records(batch_rows, rows, request, data)})
        if data['q']:
            rows = rows.filter(receipt_query(data['q']))
        total=rows.count();start=(data['page']-1)*data['page_size']
        return Response({'data':{'items':[record_payload(r, request) for r in rows.order_by('-business_date','-received_at','-id')[start:start+data['page_size']]],'total':total}})

    def retrieve(self,request,pk=None):
        class Input(serializers.Serializer):
            id=serializers.UUIDField()
        data=read_data(Input,{'id':pk})
        return Response({'data':record_payload(get_object_or_404(record_queryset(request),pk=data['id']), request)})

    @extend_schema(parameters=[FinishedGoodsInventoryScopeSerializer])
    @action(detail=False,methods=['get'])
    def locations(self,request):
        permission = 'inventory.view_finishedgoodsreceipt'
        if receipt_record_workshops(request, permission) is not None:
            require_inventory_overview(request, permission)
        class Input(FinishedGoodsInventoryScopeSerializer):
            product_id=serializers.UUIDField(required=False,allow_null=True)
            product_catalog_id=serializers.UUIDField(required=False,allow_null=True)
            product_selection_key=serializers.RegexField(r"^[a-f0-9]{32}$", required=False)
            unit_id=serializers.UUIDField()
            zone_id=serializers.UUIDField()
            product_number=serializers.CharField(allow_blank=True,max_length=100)
            product_code=serializers.CharField(allow_blank=True,max_length=100)
            product_name=serializers.CharField(allow_blank=True,max_length=200)
            item_number=serializers.CharField(allow_blank=True,max_length=100)
            category=serializers.CharField(allow_blank=True,max_length=150)
            specification=serializers.CharField(allow_blank=True,max_length=300)
            actual_color=serializers.CharField(allow_blank=True,max_length=200)
            task_number=serializers.CharField(required=False,allow_blank=True,max_length=50)
        data=read_data(Input,request.query_params)
        filters={f'{key}_snapshot':data[key] for key in ['product_number','product_code','product_name','item_number','specification','category']}
        rows=FinishedGoodsReceipt.objects.filter(**filters,production_task_product__product_id=data.get('product_id'),
            production_task_product__product_catalog_id=data.get('product_catalog_id'),
            unit_id=data['unit_id'],actual_color=data['actual_color'],location__zone_id=data['zone_id'],
            status='CONFIRMED', remaining_quantity__gt=0)
        rows=scoped_finished_receipts(rows, request)
        if data['exclude_sample']:rows=rows.exclude(source_type='SAMPLE_INVENTORY')
        if data.get('product_catalog_id'):
            if not data.get('product_selection_key'):
                raise serializers.ValidationError({'product_selection_key': '请从库存列表选择产品。'})
            rows=rows.annotate(product_selection_key=finished_product_selection_key()).filter(product_selection_key=data['product_selection_key'])
        if 'task_number' in data:rows=rows.filter(task_number_snapshot=data['task_number'])
        locations=rows.values('location_id','location__location_number').annotate(quantity=Sum('remaining_quantity'),slots=Sum('remaining_box_slots'),
            unknown_packaging=Count('pk',filter=Q(remaining_box_slots__isnull=True))).order_by('location__location_number','location_id')
        return Response({'data':{'items':[{'location_id':str(r['location_id']),'location_number':r['location__location_number'],
            'quantity':r['quantity'],'slots':r['slots'],'unknown_packaging':r['unknown_packaging']} for r in locations]}})
