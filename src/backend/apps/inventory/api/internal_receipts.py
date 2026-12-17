from decimal import Decimal

from django.db.models import Q, F, Case, When, DateField, CharField, OuterRef, Subquery
from django.db.models.fields.json import KeyTextTransform
import re
from django.db.models.functions import Coalesce, TruncDate, Cast
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_serializer, OpenApiParameter
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access_control.module_policy import has_permission
from apps.core.api.permissions import HasActiveEmployee, BusinessActionPermission
from apps.production_tasks.selectors import accessible_production_tasks
from apps.outsourcing.plan_correction_stock import CORRECTION_SOURCES
from apps.outsourcing.tube_models import TubeOutsourcingAction
from ..outbound_documents import (DOCUMENT_SOURCES, KEY, distinct_text, document_key, document_page,
    outbound_number_matches, semi_documents, semi_summary, with_outbound_document)
from .outbound_documents import OutboundDocumentSerializer
from ..internal_receipt_quantities import ReceiptQuantityError
from ..receipt_color_batches import confirm_semi_batch, submit_color_batch
from ..internal_receipt_services import (load_receipt_context, preview_data, submit_receipt, confirm_receipt,
    delete_pending_receipt, semi_receipt_zone_options)
from ..receipt_permissions import DIRECT_SEMI_PERMISSION, can_delete_pending_receipt, receipt_record_workshops
from ..direct_semi_receipts import direct_semi_options, direct_semi_result
from ..selectors import with_receipt_batch_key
from ..task_tube_receipts import merge_receipt_rows
from ..models import InternalReceiptStatus, PublicStockMovement, InternalSemiFinishedReceipt


class ReceiptLineInput(serializers.Serializer):
    bom_line_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=0, min_value=1)


class PreviewInput(serializers.Serializer):
    schedule_product_id = serializers.UUIDField(required=False)
    production_task_id = serializers.UUIDField(required=False)
    plan_category = serializers.ChoiceField(choices=['METAL','CUTTING','SEWING'])

    def validate(self, attrs):
        if ('schedule_product_id' in attrs) == ('production_task_id' in attrs):
            raise serializers.ValidationError('请选择一个排产产品或一张金工生产任务单。')
        if 'production_task_id' in attrs and attrs['plan_category'] != 'METAL':
            raise serializers.ValidationError('只有金工管材支持整单入库。')
        return attrs


class ReceiptInput(PreviewInput):
    request_id = serializers.UUIDField()
    zone_id = serializers.UUIDField(required=False, help_text='车间申请可留空，由仓库确认时分配。')
    receipt_date = serializers.DateField()
    remark = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = ReceiptLineInput(many=True, allow_empty=False, max_length=300)

class ReceiptConfirmationInput(serializers.Serializer):
    zone_id = serializers.UUIDField(required=False, help_text='未分配库区的入库单须指定有效半成品库区。')


class OtherReceiptProduct(serializers.Serializer):
    schedule_product_id = serializers.UUIDField()
    remark = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    etag = serializers.CharField(max_length=128, help_text='该款入库预览返回的 ETag，第一款通过 If-Match 提交。')
    lines = ReceiptLineInput(many=True, allow_empty=False, max_length=300)


class ColorReceiptInput(serializers.Serializer):
    request_id = serializers.UUIDField()
    plan_category = serializers.ChoiceField(choices=['CUTTING', 'SEWING'])
    receipt_date = serializers.DateField()
    remark = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    schedule_product_id = serializers.UUIDField()
    lines = ReceiptLineInput(many=True, allow_empty=False, max_length=300)
    other_products = OtherReceiptProduct(many=True, allow_empty=False)

    def validate(self, attrs):
        ids = [row['schedule_product_id'] for row in [attrs, *attrs['other_products']]]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError('同一排产产品只能填写一次。')
        return attrs


class SemiPlacement(serializers.Serializer):
    id = serializers.UUIDField()
    etag = serializers.CharField(max_length=128)
    zone_id = serializers.UUIDField()


class SemiBatchConfirmation(serializers.Serializer):
    items = SemiPlacement(many=True, min_length=2, allow_empty=False)

    def validate_items(self, items):
        if len({item['id'] for item in items}) != len(items):
            raise serializers.ValidationError('同一入库单只能确认一次。')
        return items


class MetalReceiptQuantity(serializers.Field):
    def to_internal_value(self, data):
        if data is None or (isinstance(data, str) and not data.strip()):
            return 0
        text = str(data).strip()
        if isinstance(data, bool) or not re.fullmatch(r'[0-9]+', text):
            raise serializers.ValidationError('本次入库须为整数支数，不支持负数、小数或文字。')
        significant = text.lstrip('0') or '0'
        if len(significant) > 14:
            raise serializers.ValidationError('本次入库数量超出范围。')
        return int(significant)


class MetalReceiptLineInput(serializers.Serializer):
    bom_line_id = serializers.UUIDField()
    quantity = MetalReceiptQuantity(allow_null=True)


class MetalReceiptInput(ReceiptInput):
    lines = MetalReceiptLineInput(many=True, allow_empty=False, max_length=300)

    def validate_lines(self, rows):
        identifiers = [row['bom_line_id'] for row in rows]
        if len(set(identifiers)) != len(identifiers):
            raise serializers.ValidationError('同一管材部位不能重复填写。')
        rows = [row for row in rows if (row['quantity'] or 0) > 0]
        if not rows:
            raise serializers.ValidationError('请至少填写一项大于0的本次入库数量。')
        return sorted(rows, key=lambda row: str(row['bom_line_id']))


class DirectOptionsInput(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True, max_length=150)
    schedule_id = serializers.UUIDField(required=False)


class DirectOptionsResponse(serializers.Serializer):
    data = serializers.ListField(child=serializers.DictField())


class DirectReceiptInput(ReceiptInput):
    zone_id = serializers.UUIDField()


class DirectMetalReceiptInput(MetalReceiptInput):
    zone_id = serializers.UUIDField()


class DirectOtherProduct(OtherReceiptProduct):
    zone_id = serializers.UUIDField()


class DirectColorReceiptInput(ColorReceiptInput):
    zone_id = serializers.UUIDField()
    other_products = DirectOtherProduct(many=True, allow_empty=False)


DIRECT_ERRORS = {code: OpenApiTypes.OBJECT for code in (400, 403, 404, 409, 412, 428)}
DIRECT_ETAG = [OpenApiParameter('If-Match', str, location='header', required=True)]


class RecordFilter(serializers.Serializer):
    direction = serializers.ChoiceField(choices=['IN','OUT'], default='IN')
    source = serializers.ChoiceField(choices=['','INTERNAL','EXTERNAL'], default='')
    search = serializers.CharField(required=False, allow_blank=True, max_length=100)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=20)
    product_line_id = serializers.UUIDField(required=False)

    def validate(self, data):
        if data.get('date_from') and data.get('date_to') and data['date_from'] > data['date_to']:
            raise serializers.ValidationError({'date_to':'结束日期不能早于开始日期。'})
        return data


class ReceiptResponse(serializers.Serializer):
    data = serializers.DictField()


class ReceiptRecordSchema(serializers.Serializer):
    id = serializers.UUIDField()
    receipt_number = serializers.CharField()
    production_order = serializers.CharField()
    quantity = serializers.CharField()
    unit = serializers.CharField()
    outbound = OutboundDocumentSerializer(required=False)


class ReceiptRecordPage(serializers.Serializer):
    total = serializers.IntegerField()
    items = ReceiptRecordSchema(many=True)


@extend_schema_serializer(many=False)
class ReceiptRecordListResponse(serializers.Serializer):
    data = ReceiptRecordPage()


class ReceiptRecordDetailResponse(serializers.Serializer):
    data = ReceiptRecordSchema()


STAGES = {'METAL':'金工完成','SEWING':'车缝完成','CUTTING':'裁剪完成','POWDER_COATING':'喷塑完成','SCREEN_PRINTING':'丝印完成','EMBROIDERY':'刺绣完成'}
TUBE_SOURCE_LABELS = {'RAW_PIPE':'原材料','PUBLIC_SEMI':'未喷塑半成品','METAL':'未入库半成品',
    'CUTTING':'车间裁片直发','PUBLIC_PIECE':'裁片库存','PUBLIC_PART':'部位半成品库存','SEWING':'车间部位直发'}


def record_data(row):
    snapshot = row.snapshot or {}
    identity = snapshot.get('public_identity') or {}
    attributes = identity.get('identity_snapshot') or row.balance.identity_snapshot
    outgoing = row.direction == 'OUT'
    internal = row.source_type == 'INTERNAL_SEMI_RECEIPT' or (outgoing and row.source_type == 'MATERIAL_ISSUE')
    source_label = {'MATERIAL_ISSUE':'生产领用出库', 'OUTSOURCING_DISPATCH':'外发出库',
        'TUBE_OUTSOURCING_DISPATCH':'管材外发出库'}.get(row.source_type, '半成品出库') if outgoing else '外发入库'
    if not outgoing and internal:
        source_label = row.receipt_workshop_name or '车间未记录'
    if outgoing and row.source_type == 'TUBE_OUTSOURCING_DISPATCH' and attributes.get('schema_version') == 3:
        source_label = '裁片外发出库' if attributes.get('semi_kind') == 'CUT_PIECE' else '部位外发出库'
    if row.source_type in CORRECTION_SOURCES:
        source_label = ('外发' if snapshot.get('record_kind') == 'DISPATCH' else '入库') + (
            '删除冲销' if snapshot.get('operation') == 'DELETE' else '调整差额')
    data = dict(id=str(row.pk),receipt_number=row.business_number or snapshot.get('issue_number') or snapshot.get('dispatch_number') or snapshot.get('receipt_number') or snapshot.get('return_number') or snapshot.get('order_number') or str(row.source_id),
        direction=row.direction, source='INTERNAL' if internal else 'EXTERNAL',source_display=source_label,
        production_order=row.production_task.task_number if row.production_task_id else '',
        product=row.product_line.product_name_snapshot if row.product_line_id else '',
        attributes=attributes,stage=STAGES.get(attributes.get('completed_craft',{}).get('code'),''),
        input_material_selection_snapshot=(snapshot.get('input_material_selection_snapshot') or attributes.get('material_selection_snapshot', {})) if outgoing else snapshot.get('input_material_selection_snapshot', {}),
        output_material_selection_snapshot={} if outgoing else (snapshot.get('output_material_selection_snapshot') or attributes.get('material_selection_snapshot', {})),
        quantity=str(row.quantity),unit=attributes.get('unit_name') or row.balance.unit.unit_name,
        receipt_date=str(row.business_date),status='已出库' if outgoing else '已入库',
        warehouse=row.balance.zone.warehouse.warehouse_name,zone=row.balance.zone.zone_name,
        actor=row.actor_employee.display_name if row.actor_employee_id else '',
        remark=snapshot.get('remark',''), can_delete=False)
    if not outgoing:
        data['submitted_by'] = row.receipt_submitter_name or ''
        if internal:
            data.update(product_color=snapshot.get('product_color', ''), plan_category=snapshot.get('plan_category', ''))
    return data


def receipt_summary(lines):
    quantities = {}
    for line in lines:
        unit = line['unit']
        quantities[unit] = quantities.get(unit, Decimal(0)) + Decimal(line['quantity'])
    totals = [{'unit': unit, 'quantity': str(quantity)} for unit, quantity in quantities.items()]
    attributes = dict(lines[0]['attributes']) if lines else {}
    for fields in (('category',), ('material',), ('color',), ('specification', 'tube_diameter', 'cutting_length_mm')):
        if len({tuple(line['attributes'].get(field) for field in fields) for line in lines}) > 1:
            attributes[fields[0]] = '多种'
    stages = {line['stage'] for line in lines}
    return {
        'attributes': attributes, 'stage': '多种' if len(stages) > 1 else next(iter(stages), ''),
        'quantity': totals[0]['quantity'] if len(totals) == 1 else '',
        'unit': totals[0]['unit'] if len(totals) == 1 else '', 'quantity_totals': totals,
    }


def outbound_record(movements, info, destinations):
    records = [record_data(movement) for movement in movements]
    if movements[0].source_type not in DOCUMENT_SOURCES:
        return records[0]
    summary = semi_summary(movements, records, info, destinations)
    data = {**records[0], **receipt_summary(records), 'outbound': summary, 'receipt_number': summary['number']}
    for field in ('product', 'actor', 'warehouse', 'zone', 'remark', 'source_display'):
        data[field] = distinct_text(record[field] for record in records)
    return data


def internal_line_progress(line):
    if 'group_progress' in line.input_snapshot:
        return line.input_snapshot['group_progress']
    return {
        'required': str(line.required_quantity_snapshot), 'received_before': str(line.received_before),
        'received_after': str(line.received_after), 'input_quantity': str(line.input_quantity) if line.input_quantity is not None else None,
        'input_unit': line.input_unit_name,
    }


def confirmed_receipt_data(movements, *, include_lines=False):
    records = [record_data(movement) for movement in movements]
    data = {**records[0], **receipt_summary(records)}
    first = movements[0]
    if first.source_type == 'INTERNAL_SEMI_RECEIPT':
        data['id'] = data['receipt_id'] = str(first.source_id)
        data['product'] = '、'.join(dict.fromkeys(record['product'] for record in records))
    if include_lines:
        data['lines'] = []
        for movement, record in zip(movements, records):
            line = {field: record[field] for field in ('id', 'attributes', 'quantity', 'unit', 'stage',
                'input_material_selection_snapshot', 'output_material_selection_snapshot')}
            line['bom_line_id'] = str(movement.bom_line_id) if movement.bom_line_id else ''
            original = getattr(movement, 'internal_receipt_line', None) if movement.source_type == 'INTERNAL_SEMI_RECEIPT' else None
            if original is not None:
                line['progress'] = internal_line_progress(original)
                line['receipt_group_id'] = original.input_snapshot.get('group_id')
            if movement.source_type == 'TUBE_OUTSOURCING_RETURN' and not movement.snapshot.get('is_plan'):
                line['return_detail'] = {key: movement.snapshot.get(key) for key in
                    ('raw_color', 'spray_color', 'dispatched_quantity', 'shortage_quantity', 'shortage_reason')}
            data['lines'].append(line)
        if first.source_type == 'INTERNAL_SEMI_RECEIPT':
            data['lines'] = merge_receipt_rows(data['lines'])
    return data


def confirmed_batch_data(movements, *, include_lines=False):
    if not movements[0].receipt_batch_hash:
        return confirmed_receipt_data(movements, include_lines=include_lines)
    # 先按原入库单核算，再按提交汇总，不能将两款同名裁片或仓库移动当成同一条。
    documents = {}
    for row in movements:
        documents.setdefault(row.source_id, []).append(row)
    items = [confirmed_receipt_data(group, include_lines=include_lines) for group in documents.values()]
    if len(items) == 1:
        return items[0]
    items.sort(key=lambda item: item['receipt_number'])
    if include_lines:
        return receipt_batch_data(items)
    return receipt_batch_data(items, summary_lines=[record_data(row) for row in movements])


def pending_record_data(receipt, request=None, product_line_id=None):
    receipt_lines = list(receipt.lines.all())
    product = receipt.source_snapshot.get('product', '')
    if product_line_id:
        receipt_lines = [line for line in receipt_lines if line.bom_line.section.bom.product_line_id == product_line_id]
        if receipt_lines and receipt.source_snapshot.get('task_sources'):
            product = receipt_lines[0].bom_line.section.bom.product_line.product_name_snapshot
    lines = [dict(id=str(line.pk), bom_line_id=str(line.bom_line_id), attributes=line.attribute_snapshot,
        receipt_group_id=line.input_snapshot.get('group_id'),
        quantity=str(line.quantity), unit=line.unit.unit_name,
        stage=STAGES.get(line.attribute_snapshot.get('completed_craft', {}).get('code'), '厂内半成品'),
        input_material_selection_snapshot=(line.input_snapshot or {}).get('input_material_selection_snapshot', {}),
        output_material_selection_snapshot=line.attribute_snapshot.get('material_selection_snapshot', {})) for line in receipt_lines]
    lines = merge_receipt_rows(lines)
    first = lines[0] if lines else {}
    workshop = receipt.completed_craft.workshop
    return dict(
        id=str(receipt.pk), receipt_number=receipt.receipt_number, direction='IN', source='INTERNAL',
        source_display=workshop.name if workshop else '车间未记录',
        production_order=receipt.source_snapshot.get('production_order', ''),
        product=product,
        product_color=receipt.source_snapshot.get('product_color', ''),
        input_material_selection_snapshot=first.get('input_material_selection_snapshot', {}),
        output_material_selection_snapshot=first.get('output_material_selection_snapshot', {}),
        lines=lines, **receipt_summary(lines),
        receipt_date=str(receipt.receipt_date), status=receipt.status,
        plan_category=receipt.plan_category,
        zone_id=str(receipt.zone_id) if receipt.zone_id else None,
        warehouse=receipt.zone.warehouse.warehouse_name if receipt.zone_id else '',
        zone=receipt.zone.zone_name if receipt.zone_id else '',
        actor=receipt.actor_employee.display_name if receipt.actor_employee_id else '', remark=receipt.remark,
        submitted_by=receipt.submitted_by_employee.display_name if receipt.submitted_by_employee_id else '',
        submitted_at=receipt.submitted_at.isoformat() if receipt.submitted_at else None,
        confirmed_by=None, confirmed_at=None,
        receipt_id=str(receipt.pk), etag=f'"{receipt.source_revision_hash}"',
        can_delete=can_delete_pending_receipt(request, receipt, receipt.plan_category),
        source_detail={**receipt.source_snapshot, 'source_number': receipt.receipt_number,
                       'workshop': receipt.completed_craft.name, 'status': receipt.status,
                       'remark': receipt.remark},
    )


def pending_batch_data(receipts, request, product_line_id=None):
    if len(receipts) == 1:
        return pending_record_data(receipts[0], request, product_line_id)
    items = [dict(pending_record_data(receipt, request), schedule_product_id=str(receipt.schedule_product_id))
             for receipt in receipts]
    return receipt_batch_data(items)


def receipt_batch_data(items, *, summary_lines=None):
    result = {**items[0], 'batch_items': items, 'can_delete': False}
    if summary_lines is None:
        summary_lines = result['lines'] = [
            dict(line, receipt_id=item['id'], product=item['product'], product_color=item['product_color'])
            for item in items for line in item.pop('lines')]
    for key in ('product', 'warehouse', 'zone', 'actor', 'submitted_by'):
        result[key] = '、'.join(dict.fromkeys(item[key] for item in items if item.get(key)))
    return {**result, **receipt_summary(summary_lines)}


def pending_batches(receipts):
    groups = {}
    for row in receipts:
        key = row.request_payload_hash if row.source_snapshot.get('batch_size') else row.pk
        groups.setdefault(key, []).append(row)
    return groups.values()


def receipt_result(receipt, *, replayed=False):
    return {
        'receipt_id': str(receipt.pk),
        'receipt_number': receipt.receipt_number,
        'status': receipt.status,
        'submitted_at': receipt.submitted_at.isoformat() if receipt.submitted_at else None,
        'confirmed_at': receipt.confirmed_at.isoformat() if receipt.confirmed_at else None,
        'replayed': replayed,
        'record_ids': [str(value) for value in receipt.lines.values_list('stock_movement_id', flat=True) if value],
    }


def pending_data(receipt, request=None):
    source = ({'production_task_id': receipt.source_snapshot['production_task_id']}
              if receipt.source_snapshot.get('task_sources') else {'schedule_product_id': str(receipt.schedule_product_id)})
    return {
        **receipt_result(receipt),
        **source,
        'etag': f'"{receipt.source_revision_hash}"',
        'can_delete': can_delete_pending_receipt(request, receipt, receipt.plan_category),
        'plan_category': receipt.plan_category,
        'production_order': receipt.schedule_product.schedule.production_task.task_number,
        'receipt_date': str(receipt.receipt_date),
        'zone': receipt.zone.zone_name if receipt.zone_id else '',
        'submitted_by': receipt.submitted_by_employee.display_name if receipt.submitted_by_employee_id else
            receipt.actor_employee.display_name,
        'lines': merge_receipt_rows([
            {'id': str(line.pk), 'bom_line_id': str(line.bom_line_id), 'component_identity': str(line.component_identity),
             'receipt_group_id': line.input_snapshot.get('group_id'),
             'quantity': str(line.quantity), 'unit': line.unit.unit_name, 'attributes': line.attribute_snapshot,
             'input_quantity': str(line.input_quantity) if line.input_quantity is not None else None}
            for line in receipt.lines.all()
        ]),
    }


def visible_internal_receipt_submissions(request, workshops):
    receipts = InternalSemiFinishedReceipt.objects.all()
    if workshops is not None:
        return receipts.filter(completed_craft__workshop_id__in=workshops)
    return receipts.filter(
        schedule_product__schedule__production_task_id__in=accessible_production_tasks(request).values('id'),
    )


class InternalReceiptViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    serializer_class = ReceiptInput
    action_permission_map = {key:'inventory.view_internalsemifinishedreceipt' for key in
                             ['preview','list','retrieve','by_request','pending']}
    action_permission_map['create'] = 'inventory.add_internalsemifinishedreceipt'
    action_permission_map['confirm'] = 'inventory.confirm_internalsemifinishedreceipt'
    action_permission_map['batch'] = action_permission_map['create']
    action_permission_map['confirm_batch'] = action_permission_map['confirm']
    action_permission_map['destroy'] = 'inventory.delete_internalsemifinishedreceipt'
    action_permission_map.update(dict.fromkeys(
        ('direct_options', 'direct_preview', 'direct', 'direct_batch', 'direct_by_request'), DIRECT_SEMI_PERMISSION))

    @extend_schema(parameters=[DirectOptionsInput], responses={200: DirectOptionsResponse, **DIRECT_ERRORS})
    @action(detail=False, methods=['get'], url_path='direct-options')
    def direct_options(self, request):
        query = DirectOptionsInput(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response({'data': direct_semi_options(request, **query.validated_data)})

    @extend_schema(parameters=[PreviewInput], responses={200: ReceiptResponse, **DIRECT_ERRORS})
    @action(detail=False, methods=['get'], url_path='direct-preview')
    def direct_preview(self, request):
        return self._preview(request, warehouse_direct=True)

    @extend_schema(request=DirectReceiptInput, parameters=DIRECT_ETAG,
                   responses={200: ReceiptResponse, 201: ReceiptResponse, **DIRECT_ERRORS})
    @action(detail=False, methods=['post'])
    def direct(self, request):
        return self._submit(request, warehouse_direct=True)

    @extend_schema(request=DirectColorReceiptInput, parameters=DIRECT_ETAG,
                   responses={200: ReceiptResponse, 201: ReceiptResponse, **DIRECT_ERRORS})
    @action(detail=False, methods=['post'], url_path='direct-batch')
    def direct_batch(self, request):
        return self._batch(request, warehouse_direct=True)

    @extend_schema(responses={200: ReceiptResponse, **DIRECT_ERRORS})
    @action(detail=False, methods=['get'], url_path=r'direct-by-request/(?P<request_id>[^/.]+)')
    def direct_by_request(self, request, request_id=None):
        receipt = direct_semi_result(request, serializers.UUIDField().run_validation(request_id))
        return Response({'data': receipt_result(receipt, replayed=True)})

    @extend_schema(request=None, parameters=[OpenApiParameter('If-Match', str, location='header', required=True)], responses={204: None})
    def destroy(self, request, pk=None):
        pk = serializers.UUIDField().run_validation(pk)
        delete_pending_receipt(request, pk)
        return Response(status=204)

    @extend_schema(parameters=[PreviewInput], responses={200:ReceiptResponse})
    @action(detail=False, methods=['get'])
    def preview(self, request):
        return self._preview(request, warehouse_direct=False)

    def _preview(self, request, *, warehouse_direct):
        serializer = PreviewInput(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            params = serializer.validated_data
            if 'production_task_id' in params:
                from ..task_tube_receipts import task_tube_preview
                data = task_tube_preview(request, params['production_task_id'], warehouse_direct=warehouse_direct)
            else:
                context = load_receipt_context(request, params['schedule_product_id'], params['plan_category'],
                                               warehouse_direct=warehouse_direct)
                data = preview_data(context, request.employee)
        except ReceiptQuantityError as error:
            raise ValidationError({'detail':str(error),'code':error.code})
        return Response({'data':data}, headers={'ETag':data['etag']})

    @extend_schema(request=ReceiptInput, parameters=[OpenApiParameter('If-Match',str,location='header',required=True)], responses={200:ReceiptResponse,201:ReceiptResponse})
    def create(self, request):
        return self._submit(request, warehouse_direct=False)

    def _submit(self, request, *, warehouse_direct):
        if isinstance(request.data, dict) and 'other_products' in request.data:
            raise ValidationError('多个款色请通过批量入库提交。')
        metal = isinstance(request.data, dict) and request.data.get('plan_category') == 'METAL'
        from ..tube_receipt_services import uses_tube_receipt
        tube = metal and ('production_task_id' in request.data or uses_tube_receipt(
            schedule_product_id=request.data.get('schedule_product_id'), request_id=request.data.get('request_id')))
        if warehouse_direct:
            input_type = DirectMetalReceiptInput if tube else DirectReceiptInput
        else:
            input_type = MetalReceiptInput if tube else ReceiptInput
        serializer = input_type(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            receipt, replay = submit_receipt(request, serializer.validated_data, warehouse_direct=warehouse_direct)
        except ReceiptQuantityError as error:
            raise ValidationError({'detail':str(error),'code':error.code})
        return Response({'data':receipt_result(receipt, replayed=replay)}, status=200 if replay else 201)

    @extend_schema(request=ColorReceiptInput,
                   parameters=[OpenApiParameter('If-Match', str, location='header', required=True)],
                   responses={200: ReceiptResponse, 201: ReceiptResponse,
                              **{code: OpenApiTypes.OBJECT for code in (400, 403, 404, 409, 412, 428)}})
    @action(detail=False, methods=['post'])
    def batch(self, request):
        return self._batch(request, warehouse_direct=False)

    def _batch(self, request, *, warehouse_direct):
        input_type = DirectColorReceiptInput if warehouse_direct else ColorReceiptInput
        serializer = input_type(data=request.data)
        serializer.is_valid(raise_exception=True)
        receipts, replayed = submit_color_batch(request, serializer.validated_data, warehouse_direct=warehouse_direct)
        return Response({'data': {'items': [dict(receipt_result(row, replayed=replayed),
            schedule_product_id=str(row.schedule_product_id)) for row in receipts], 'replayed': replayed}},
            status=200 if replayed else 201)

    @extend_schema(request=SemiBatchConfirmation,
                   parameters=[OpenApiParameter('If-Match', str, location='header', required=True)],
                   responses={200: ReceiptResponse, **{code: OpenApiTypes.OBJECT for code in (400, 403, 404, 409, 412, 428)}})
    @action(detail=False, methods=['post'], url_path='confirm-batch')
    def confirm_batch(self, request):
        serializer = SemiBatchConfirmation(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            results = confirm_semi_batch(request, serializer.validated_data['items'])
        except ReceiptQuantityError as error:
            raise ValidationError({'detail': str(error), 'code': error.code}) from error
        return Response({'data': {'items': [receipt_result(row, replayed=replay) for row, replay in results],
                                  'replayed': all(replay for _, replay in results)}})

    @extend_schema(request=ReceiptConfirmationInput,
                   parameters=[OpenApiParameter('If-Match', str, location='header', required=True)],
                   responses={200:ReceiptResponse})
    @action(detail=True, methods=['post'], url_path='confirm')
    def confirm(self, request, pk=None):
        pk = serializers.UUIDField().run_validation(pk)
        serializer = ReceiptConfirmationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            receipt, replay = confirm_receipt(request, pk, zone_id=serializer.validated_data.get('zone_id'))
        except ReceiptQuantityError as error:
            raise ValidationError({'detail':str(error),'code':error.code})
        return Response({'data':receipt_result(receipt, replayed=replay)})

    @extend_schema(responses={200:ReceiptResponse})
    @action(detail=False, methods=['get'], url_path='pending')
    def pending(self, request):
        workshops = receipt_record_workshops(request, self.action_permission_map['pending'])
        receipts = visible_internal_receipt_submissions(request, workshops).filter(
            status=InternalReceiptStatus.PENDING,
        ).select_related('schedule_product__schedule__production_task', 'completed_craft__workshop',
                         'zone__warehouse', 'submitted_by_employee', 'actor_employee').prefetch_related(
                             'lines__unit').order_by('-submitted_at', '-id')
        items = [pending_data(group[0], request) if len(group) == 1 else pending_batch_data(list(reversed(group)), request)
                 for group in pending_batches(receipts)]
        return Response({'data': {'total': len(items), 'items': items}})

    @action(detail=False, methods=['get'], url_path=r'by-request/(?P<request_id>[^/.]+)')
    def by_request(self, request, request_id=None):
        from ..tube_receipt_services import require_receipt_recovery_access, receipt_result
        request_id = serializers.UUIDField().run_validation(request_id)
        receipt = get_object_or_404(InternalSemiFinishedReceipt.objects.select_related('schedule_product'), request_id=request_id)
        get_object_or_404(accessible_production_tasks(request), pk=receipt.schedule_product.schedule.production_task_id)
        require_receipt_recovery_access(request, receipt)
        return Response({'data': receipt_result(receipt)})

    def records(self, request):
        params = RecordFilter(data=request.query_params)
        params.is_valid(raise_exception=True)
        workshops = receipt_record_workshops(request, self.action_permission_map['list'])
        if params.validated_data['direction'] == 'OUT':
            if workshops is not None:
                return PublicStockMovement.objects.none()
            dispatch_date = TubeOutsourcingAction.objects.filter(
                order_id=OuterRef('source_id'), kind='DISPATCH').order_by().values('actual_dispatch_date')
            outgoing = PublicStockMovement.objects.filter(direction='OUT', balance__stock_kind__in=['SEMI', 'CATALOG_SEMI'],
                production_task_id__in=accessible_production_tasks(request).values('id')).select_related(
                    'balance__zone__warehouse','balance__unit','production_task','product_line','actor_employee').annotate(
                        business_number=Coalesce(KeyTextTransform('business_number', 'snapshot'), KeyTextTransform('issue_number', 'snapshot')),
                        business_date=Case(When(source_type__in=CORRECTION_SOURCES,
                            then=Cast(KeyTextTransform('business_date', 'snapshot'), DateField())),
                            When(source_type='TUBE_OUTSOURCING_DISPATCH',
                                 then=Coalesce(Subquery(dispatch_date), TruncDate('occurred_at'))),
                            default=TruncDate('occurred_at'), output_field=DateField()))
            return with_outbound_document(outgoing)
        # 缺少单号或日期时才按当前流水回查外发凭证，避免多种来源同时参与主查询的连接。
        external_receipt = PublicStockMovement.objects.filter(pk=OuterRef('pk')).order_by().annotate(
            external_number=Coalesce(
                'outsourcing_return_line__return_record__return_number', 'metal_processing_good_return__return_number',
                'tube_outsourcing_receipt_line__receipt__receipt_number', 'outsourcing_plan_receipt_line__receipt__receipt_number',
            ),
            external_date=Coalesce(
                'outsourcing_return_line__return_record__return_date', 'metal_processing_good_return__return_date',
                'tube_outsourcing_receipt_line__receipt__receipt_date', 'outsourcing_plan_receipt_line__receipt__receipt_date',
            ),
        )
        rows = PublicStockMovement.objects.filter(direction='IN', balance__stock_kind__in=['SEMI', 'CATALOG_SEMI'],
            source_type__in=['INTERNAL_SEMI_RECEIPT','OUTSOURCING_RETURN','METAL_P4_EXTERNAL_RETURN','TUBE_OUTSOURCING_RETURN', *CORRECTION_SOURCES])
        if workshops is None:
            rows = rows.filter(production_task_id__in=accessible_production_tasks(request).values('id'))
        else:
            receipts = visible_internal_receipt_submissions(request, workshops)
            rows = rows.filter(source_type='INTERNAL_SEMI_RECEIPT', source_id__in=receipts.order_by().values('pk'))
        return rows.select_related(
                    'balance__zone__warehouse','balance__unit','production_task','product_line','actor_employee').annotate(
                    # 旧金工回货的 source_id 指委外单，source_line_id 才是该次回货凭证。
                    inbound_document_id=Case(When(source_type='METAL_P4_EXTERNAL_RETURN', then=F('source_line_id')),
                        default=F('source_id')),
                    receipt_batch_hash=Case(
                        When(source_type='INTERNAL_SEMI_RECEIPT',
                             internal_receipt_line__receipt__source_snapshot__batch_size__gt=1,
                             then=F('internal_receipt_line__receipt__request_payload_hash')),
                        output_field=CharField()),
                    receipt_workshop_name=F('internal_receipt_line__receipt__completed_craft__workshop__name'),
                    receipt_submitter_name=Case(
                        When(source_type='INTERNAL_SEMI_RECEIPT', then=Coalesce(
                            'internal_receipt_line__receipt__submitted_by_employee__display_name',
                            'internal_receipt_line__receipt__actor_employee__display_name',
                        )),
                        default=F('actor_employee__display_name'),
                    ),
                    business_number=Coalesce(KeyTextTransform('business_number', 'snapshot'),
                        'internal_receipt_line__receipt__receipt_number', Subquery(external_receipt.values('external_number')),
                        output_field=CharField()),
                    business_date=Case(When(source_type__in=CORRECTION_SOURCES,
                        then=Cast(KeyTextTransform('business_date', 'snapshot'), DateField())),
                        When(source_type='TUBE_OUTSOURCING_RETURN', snapshot__is_plan=True,
                            then=Cast(KeyTextTransform('receipt_date', 'snapshot'), DateField())),
                        default=Coalesce('internal_receipt_line__receipt__receipt_date',
                        Subquery(external_receipt.values('external_date')), TruncDate('occurred_at')),
                        output_field=DateField())).order_by('-created_at','-id')

    @extend_schema(parameters=[RecordFilter],responses={200:ReceiptRecordListResponse})
    def list(self,request):
        serializer = RecordFilter(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        params = serializer.validated_data
        rows = self.records(request)
        internal_source = 'MATERIAL_ISSUE' if params['direction'] == 'OUT' else 'INTERNAL_SEMI_RECEIPT'
        if params['source'] == 'INTERNAL':
            rows = rows.filter(source_type=internal_source)
        elif params['source'] == 'EXTERNAL':
            rows = rows.exclude(source_type=internal_source)
        visible_rows = rows
        if rows.query.is_empty():
            return Response({'data': {'total': 0, 'items': []}})
        value = params.get('search')
        if value:
            search_filter = (Q(production_task__task_number__icontains=value) | Q(product_line__product_name_snapshot__icontains=value)
                | Q(balance__identity_snapshot__part_name__icontains=value) | Q(business_number__icontains=value)
                | Q(snapshot__order_number__icontains=value) | Q(snapshot__receipt_number__icontains=value))
            if params['direction'] == 'OUT':
                rows = rows.filter(search_filter | outbound_number_matches(value)
                    | Q(snapshot__dispatch_number__icontains=value)
                    | Q(snapshot__public_identity__identity_snapshot__part_name__icontains=value)
                    | Q(product_line__color_name_snapshot__icontains=value))
        if params.get('product_line_id'):
            product = Q(product_line_id=params['product_line_id'])
            if params['direction'] == 'IN':
                batches = rows.filter(product, receipt_batch_hash__isnull=False).order_by().values('receipt_batch_hash')
                product |= Q(receipt_batch_hash__in=batches)
            rows = rows.filter(product)
        if params.get('date_from'):
            rows = rows.filter(business_date__gte=params['date_from'])
        if params.get('date_to'):
            rows = rows.filter(business_date__lte=params['date_to'])
        if params['direction'] == 'IN':
            workshops = receipt_record_workshops(request, self.action_permission_map['list'])
            pending = visible_internal_receipt_submissions(request, workshops).filter(
                status=InternalReceiptStatus.PENDING,
            ).select_related('zone__warehouse', 'completed_craft__workshop', 'actor_employee', 'submitted_by_employee').prefetch_related('lines__unit')
            if params['source'] == 'EXTERNAL':
                pending = pending.none()
            if params.get('product_line_id'):
                pending = with_receipt_batch_key(pending)
                matches = pending.filter(lines__bom_line__section__bom__product_line_id=params['product_line_id'])
                pending = pending.filter(batch_key__in=matches.order_by().values('batch_key')).prefetch_related(
                    'lines__bom_line__section__bom__product_line')
            if params.get('date_from'):
                pending = pending.filter(receipt_date__gte=params['date_from'])
            if params.get('date_to'):
                pending = pending.filter(receipt_date__lte=params['date_to'])
            pending_rows = list(pending.order_by('-receipt_date', '-created_at', '-pk'))
            matching_documents = None
            if value:
                matches = rows.filter(search_filter | Q(snapshot__public_identity__identity_snapshot__part_name__icontains=value)
                                      | Q(snapshot__product_color__icontains=value))
                matching_documents = {(kind, batch or original) for kind, batch, original in matches.order_by().values_list(
                    'source_type', 'receipt_batch_hash', 'inbound_document_id').distinct()}
            documents = {}
            for row in rows:
                key = (row.source_type, row.receipt_batch_hash or row.inbound_document_id)
                if matching_documents is None or key in matching_documents:
                    documents.setdefault(key, []).append(row)
            confirmed_items = [confirmed_batch_data(movements) for movements in documents.values()]
            confirmed_receipt_ids = {str(row.source_id) for group in documents.values() for row in group
                                     if row.source_type == 'INTERNAL_SEMI_RECEIPT'}
            # 两次读取之间若有人确认入库，优先展示同一张单的已入库记录。
            groups = pending_batches(row for row in pending_rows if str(row.pk) not in confirmed_receipt_ids)
            pending_items = [pending_batch_data(list(reversed(group)), request, params.get('product_line_id'))
                             for group in groups]
            if value:
                pending_items = [item for item in pending_items if value.casefold() in ' '.join([
                    item['production_order'], item['product'], item['source_display'],
                    *[part['receipt_number'] for part in item.get('batch_items', [item])],
                    *[part['product_color'] or '' for part in item.get('batch_items', [item])],
                    *[line['attributes'].get('part_name') or '' for line in item['lines']],
                ]).casefold()]
            items = sorted([*confirmed_items, *pending_items], key=lambda item: item['receipt_date'], reverse=True)
            start = (params['page'] - 1) * params['page_size']
            return Response({'data': {'total': len(items), 'items': items[start:start + params['page_size']]}})
        keys, total = document_page([rows], params['page'], params['page_size'])
        items = [outbound_record(*document) for document in semi_documents(visible_rows, keys)]
        return Response({'data': {'total': total, 'items': items}})

    @extend_schema(parameters=[
        OpenApiParameter('id', OpenApiTypes.UUID, OpenApiParameter.PATH),
        OpenApiParameter('direction', OpenApiTypes.STR, enum=['IN', 'OUT'], default='IN'),
    ], responses={200:ReceiptRecordDetailResponse})
    def retrieve(self,request,pk=None):
        pk = serializers.UUIDField().run_validation(pk)
        rows = self.records(request)
        inbound = request.query_params.get('direction', 'IN') == 'IN'
        if inbound:
            workshops = receipt_record_workshops(request, self.action_permission_map['retrieve'])
            pending = visible_internal_receipt_submissions(request, workshops).filter(
                pk=pk, status=InternalReceiptStatus.PENDING,
            ).select_related('zone__warehouse', 'completed_craft__workshop', 'actor_employee', 'submitted_by_employee').prefetch_related('lines__unit').first()
            if pending is not None:
                members = [pending]
                if pending.source_snapshot.get('batch_size'):
                    members = list(visible_internal_receipt_submissions(request, workshops).filter(
                        status=InternalReceiptStatus.PENDING, request_payload_hash=pending.request_payload_hash,
                    ).select_related('zone__warehouse', 'completed_craft__workshop', 'actor_employee',
                                     'submitted_by_employee').prefetch_related('lines__unit').order_by('created_at', 'pk'))
                    if not any(row.pk == pk for row in members):
                        raise NotFound('本批次待入库记录已变化，请刷新后查看。')
                data = pending_batch_data(members, request)
                if has_permission(request, self.action_permission_map['confirm']):
                    data['zones'] = semi_receipt_zone_options(pending.plan_category)
                return Response({'data': data})
            # 历史链接和外发链接使用流水 ID，厂内单据链接直接使用入库单 ID。
            document = rows.filter(pk=pk).order_by().values_list('source_type', 'inbound_document_id').first()
            source_type, document_id = document or ('INTERNAL_SEMI_RECEIPT', pk)
            if source_type == 'INTERNAL_SEMI_RECEIPT':
                internal = rows.filter(source_type=source_type)
                batches = internal.filter(source_id=document_id, receipt_batch_hash__isnull=False).order_by().values('receipt_batch_hash')
                movements = internal.filter(Q(source_id=document_id) | Q(receipt_batch_hash__in=batches)).select_related(
                    'internal_receipt_line__receipt__completed_craft')
            else:
                movements = rows.filter(source_type=source_type, inbound_document_id=document_id)
            movements = list(movements.order_by('created_at', 'id'))
            if not movements:
                raise NotFound('未找到该入库记录。')
            row = movements[0]
            data = confirmed_batch_data(movements, include_lines=True)
            if row.source_type != 'INTERNAL_SEMI_RECEIPT':
                data['id'] = str(pk)
        else:
            if rows.query.is_empty():
                raise NotFound('未找到该出库记录。')
            # 原流水链接仍有效，按相同权限回查整次领用或发出。
            key = document_key(get_object_or_404(rows.values(*KEY), pk=pk))
            document = next(semi_documents(rows, [key]), None)
            if not document:
                raise NotFound('未找到该出库记录。')
            row = document[0][0]
            data = outbound_record(*document)
            data['id'] = str(pk)
        if row.source_type in CORRECTION_SOURCES:
            data['source_detail'] = {**row.snapshot, 'source_type': row.source_type,
                'is_plan': True, 'source_number': row.snapshot.get('order_number', ''),
                'before_quantity': str(row.before_quantity), 'after_quantity': str(row.after_quantity),
                'quantity': str(row.quantity), 'direction': row.direction}
            return Response({'data': data})
        if row.direction == 'OUT':
            if len(document[0]) == 1:
                data['source_detail'] = {'before_quantity':str(row.before_quantity), 'after_quantity':str(row.after_quantity)}
            return Response({'data':data})
        if row.source_type == 'INTERNAL_SEMI_RECEIPT':
            line = getattr(row, 'internal_receipt_line', None)
            if line is not None:
                data['source_detail'] = {**line.receipt.source_snapshot,'source_number':line.receipt.receipt_number,
                    'workshop':line.receipt.completed_craft.name,'remark':line.receipt.remark}
                if len(data['lines']) == 1:
                    data['source_detail'].update(internal_line_progress(line))
        else:
            data['source_detail'] = {'source_number':row.snapshot.get('order_number',''),
                'factory':row.snapshot.get('factory_name') or row.snapshot.get('factory',''),'source_id':str(row.source_id),
                'returned_quantity':str(row.quantity),'remark':row.snapshot.get('remark','')}
            if row.source_type == 'OUTSOURCING_RETURN':
                from apps.outsourcing.models import OutsourcingReturnLine
                original = OutsourcingReturnLine.objects.filter(public_stock_movement=row).select_related(
                    'return_record__order','return_record__factory','allocation__factory').first()
                if original:
                    record = original.return_record
                    data['source_detail'].update(source_number=record.order.order_number,
                        factory=record.factory_snapshot.get('name') or original.allocation.factory_snapshot.get('name') or original.allocation.factory.name,
                        remark=record.remark,delivery_note_number=record.delivery_note_number)
            elif row.source_type == 'METAL_P4_EXTERNAL_RETURN':
                from apps.material_issues.models import MetalProcessingExternalGoodReturn
                original = MetalProcessingExternalGoodReturn.objects.filter(public_stock_movement=row).select_related('order__factory').first()
                if original:
                    data['source_detail'].update(source_number=original.order.order_number,
                        factory=original.snapshot.get('factory_name') or original.order.factory.name,remark=original.remark)
            elif row.source_type == 'TUBE_OUTSOURCING_RETURN':
                snapshot = row.snapshot or {}
                identity = snapshot.get('public_identity') if isinstance(snapshot.get('public_identity'), dict) else {}
                identity_snapshot = identity.get('identity_snapshot') if isinstance(identity.get('identity_snapshot'), dict) else {}
                source_kind = str(snapshot.get('source_kind') or '')
                received_quantity = data['quantity'] if len(data['lines']) > 1 else str(snapshot.get('quantity') or row.quantity)
                data['source_detail'].update(
                    source_type=row.source_type,
                    is_plan=bool(snapshot.get('is_plan')),
                    order_id=str(snapshot.get('order_id') or ''),
                    output_unit=data['unit'] or ('套' if source_kind in ('PUBLIC_CUTTING', 'SEWING') else '支'),
                    source_number=str(snapshot.get('order_number') or ''),
                    receipt_number=str(snapshot.get('receipt_number') or data['receipt_number']),
                    source_kind=source_kind,
                    source_kind_label=TUBE_SOURCE_LABELS.get(source_kind, source_kind),
                    factory=str(snapshot.get('factory_name') or ''),
                    dispatched_quantity=str(snapshot.get('dispatched_quantity') or ''),
                    received_quantity=received_quantity,
                    returned_quantity=received_quantity,
                    shortage_quantity=str(snapshot.get('shortage_quantity') or '0'),
                    shortage_reason=str(snapshot.get('shortage_reason') or ''),
                    raw_color=str(snapshot.get('raw_color') or ''),
                    spray_color=str(snapshot.get('spray_color') or identity_snapshot.get('color') or ''),
                    remark=str(snapshot.get('remark') or ''),
                )
        return Response({'data':data})
