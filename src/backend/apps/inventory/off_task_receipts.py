"""不在生产任务单里的成品（旧系统的单）：仓库直接入库，按原单号管理，不计入任何任务单的进度。"""
import hashlib

from django.db import connection, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.core.auth import active_employee_for
from apps.core.numbering import next_business_number
from apps.product_catalog.selectors import active_products, product_list
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus
from apps.reference_data.models import ProductionUnit
from apps.reference_data.pinyin_search import build_pinyin_search

from .assembly_receipts import ReceiptRequestConflict, digest
from .models import FinishedGoodsReceipt, FinishedGoodsReceiptSource, FinishedGoodsReceiptStatus, OffTaskReceiptSource
from .receipt_permissions import ALL_PENDING_ROLES, receipt_roles, require_direct_finished
from .receipt_request_history import require_receipt_request_not_deleted
from .services import _place_finished_receipt, _validate_finished_goods_location, lock_finished_goods_locations

OBJECT_TYPE = 'FINISHED_GOODS_RECEIPT'
CLOSED_TASKS = (ProductionTaskStatus.COMPLETED, ProductionTaskStatus.CANCELLED)


def active_units():
    return ProductionUnit.objects.filter(status='ACTIVE', archived_at__isnull=True)


def off_task_options(request):
    """产品档案和单位。仓库没有档案的查看权限，只给填表要用的几项。"""
    require_direct_finished(request)
    units = list(active_units())
    unit_ids = {unit.unit_name: str(unit.pk) for unit in reversed(units)}
    products = [{
        'id': str(row.pk), 'name': row.name.name, 'pinyin': build_pinyin_search(row.name.name),
        'product_code': row.product_code, 'item_number': row.item_number, 'specification': row.specification,
        'unit_id': unit_ids.get(row.unit), 'colors': [color.value for color in row.active_colors],
    } for row in product_list()]
    return {'products': products, 'units': [{'id': str(unit.pk), 'unit_name': unit.unit_name} for unit in units]}


def _check_order_numbers(lines):
    """ERP 里还在办的单要走任务单入库，否则进度对不上。"""
    for number in dict.fromkeys(line['order_number'] for line in lines):
        task = ProductionTask.objects.filter(
            Q(task_number__iexact=number) | Q(order_number__iexact=number), archived_at__isnull=True,
        ).exclude(status__in=CLOSED_TASKS).first()
        if task:
            raise ValidationError({'lines': f'{number} 在 ERP 里有生产任务单 {task.task_number}，请选“生产任务单”入库。'})


def _previous_receipts(request, request_id, hashes):
    lock_id = int.from_bytes(hashlib.sha256(str(request_id).encode()).digest()[:8], 'big', signed=True)
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [lock_id])
    rows = list(FinishedGoodsReceipt.objects.filter(off_task_source__request_id=request_id).select_related(
        'off_task_source').order_by('receipt_number'))
    if not rows:
        require_receipt_request_not_deleted(object_type=OBJECT_TYPE, request_id=request_id)
    elif (any(row.submitted_by_employee_id != request.employee.pk for row in rows)
            or not {row.off_task_source.payload_hash for row in rows} <= hashes):
        raise ReceiptRequestConflict('同一入库请求不能修改内容，请先核对原单。')
    return rows


@transaction.atomic
def submit_off_task_receipts(request, data):
    """整批一起入库，任一行有问题全部不入。"""
    require_direct_finished(request)
    lines = [{**line, 'order_number': line['order_number'].upper()} for line in data['lines']]
    # 摘要含请求编号和整批内容，再按原单号分开。
    hashes = {line['order_number']: digest([{**data, 'lines': lines}, line['order_number']]) for line in lines}
    previous = _previous_receipts(request, data['request_id'], set(hashes.values()))
    if previous:
        return previous, True
    if data['receipt_date'] > timezone.localdate():
        raise ValidationError({'receipt_date': '入库日期不能晚于今天。'})
    _check_order_numbers(lines)
    units = {unit.pk: unit for unit in active_units().filter(pk__in={line['unit_id'] for line in lines})}
    products = {row.pk: row for row in active_products().select_related('name__category').filter(
        pk__in={line['product_catalog_id'] for line in lines if line.get('product_catalog_id')})}
    locations = lock_finished_goods_locations({line['location_id'] for line in lines})
    receipts = []
    for index, line in enumerate(lines, 1):
        location = locations.get(str(line['location_id']))
        product = products.get(line.get('product_catalog_id'))
        if location is None:
            raise ValidationError({'lines': f'第 {index} 行的库位不存在，请重新选择。'})
        if line['unit_id'] not in units:
            raise ValidationError({'lines': f'第 {index} 行的单位不存在或已停用，请重新选择。'})
        if line.get('product_catalog_id') and product is None:
            raise ValidationError({'lines': f'第 {index} 行的产品已停用，请重新选择。'})
        _validate_finished_goods_location(location)
        receipt = FinishedGoodsReceipt.objects.create(
            receipt_number=next_business_number(OBJECT_TYPE), source_type=FinishedGoodsReceiptSource.OFF_TASK,
            source_document_number=line['order_number'], status=FinishedGoodsReceiptStatus.CONFIRMED, location=location,
            task_number_snapshot=line['order_number'], order_number_snapshot=line['order_number'],
            category_snapshot=product.name.category.name if product else '',
            product_code_snapshot=product.product_code if product else '',
            item_number_snapshot=product.item_number if product else '',
            product_name_snapshot=line['product_name'],
            product_name_pinyin_search=build_pinyin_search(line['product_name']),
            specification_snapshot=line['specification'], actual_color=line['actual_color'],
            unit_id=line['unit_id'], received_quantity=line['received_quantity'], remaining_quantity=0,
            remark=line['remark'],
            received_by_employee=request.employee, submitted_by_employee=request.employee, submitted_at=timezone.now(),
        )
        OffTaskReceiptSource.objects.create(receipt=receipt, request_id=data['request_id'],
            payload_hash=hashes[line['order_number']], receipt_date=data['receipt_date'])
        _place_finished_receipt(receipt, location, line['quantity_per_box'], request.employee, request)
        receipts.append(receipt)
    return receipts, False


def can_delete_off_task_receipt(request, receipt):
    """填错的可以删掉重填；出过库的不行。"""
    if request is None or receipt.source_type != FinishedGoodsReceiptSource.OFF_TASK:
        return False
    if receipt.remaining_quantity != receipt.received_quantity or active_employee_for(request.user) is None:
        return False
    return has_permission(request, 'inventory.delete_finishedgoodsreceipt') and (
        request.user.is_superuser or bool(receipt_roles(request) & ALL_PENDING_ROLES))


@transaction.atomic
def delete_off_task_receipt(request, receipt_id):
    from .selectors import scoped_finished_receipts
    visible = scoped_finished_receipts(FinishedGoodsReceipt.objects.filter(
        pk=receipt_id, source_type=FinishedGoodsReceiptSource.OFF_TASK), request)
    get_object_or_404(visible)
    receipt = get_object_or_404(FinishedGoodsReceipt.objects.select_for_update(), pk=receipt_id)
    if receipt.remaining_quantity != receipt.received_quantity or receipt.outbound_lines.exists():
        raise Conflict('这张入库单已经出过库，不能删除。')
    if not can_delete_off_task_receipt(request, receipt):
        raise PermissionDenied('没有删除这张入库单的权限。')
    require_matching_etag(request, receipt)
    source = OffTaskReceiptSource.objects.get(receipt=receipt)
    write_audit_log(
        object_type=OBJECT_TYPE, object_id=receipt.pk, action='DELETED', actor_employee=request.employee, request=request,
        before_data={'receipt_number': receipt.receipt_number, 'order_number': receipt.task_number_snapshot,
                     'submission_request_id': str(source.request_id),
                     'product_name': receipt.product_name_snapshot, 'specification': receipt.specification_snapshot,
                     'actual_color': receipt.actual_color, 'quantity': receipt.received_quantity,
                     'unit_id': str(receipt.unit_id), 'location_id': str(receipt.location_id), 'status': receipt.status})
    try:
        source.delete()
        receipt.delete()
    except ProtectedError as error:
        raise Conflict('入库单已有业务引用，不能删除。') from error
