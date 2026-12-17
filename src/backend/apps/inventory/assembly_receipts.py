"""装配来源及入库服务；复用既有成品原单和余额，不核对逐项领料。"""
import hashlib
import json
from decimal import Decimal, ROUND_FLOOR
from uuid import uuid5

from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.db.models.deletion import ProtectedError
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.exceptions import Conflict, DatabaseMigrationRequired
from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired, require_matching_etag
from apps.production_scheduling.models import ProductionSchedule, ProductionScheduleProduct
from apps.production_scheduling.selectors import accessible_production_schedules
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct
from .models import FinishedGoodsReceipt, FinishedGoodsReceiptStatus, AssemblyReceiptSource
from .services import create_finished_goods_receipt, confirm_finished_goods_receipt, lock_finished_goods_locations
from .assembly_reporting_limits import assembly_reporting_limit
from .receipt_permissions import (
    can_delete_pending_receipt, receipt_plans_for_category, require_direct_finished, scoped_assembly_receipt_sources,
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


class ReceiptRequestConflict(Conflict):
    api_error_code = 'RECEIPT_REQUEST_CONFLICT'


PENDING_LOCATION_MIGRATION = '0037_pending_finished_receipt_location'


def load_context(request, plan_id, *, lock=False, exclude_receipt_id=None, confirmation=False, warehouse_direct=False):
    plans = receipt_plans_for_category(request, 'ASSEMBLY', confirmation=confirmation, warehouse_direct=warehouse_direct)
    plan = get_object_or_404(plans, pk=plan_id)
    if lock:
        # 与排产编辑/作废保持计划→订单→产品的顺序。
        ProductionSchedule.objects.select_for_update().get(pk=plan.schedule_id)
        ProductionTask.objects.select_for_update().get(pk=plan.schedule.production_task_id)
        ProductionTaskProduct.objects.select_for_update().get(pk=plan.product_line_id)
        ProductionScheduleProduct.objects.select_for_update().get(pk=plan.pk)
        plan = get_object_or_404(plans, pk=plan_id)
    task, product = plan.schedule.production_task, plan.product_line
    if task.status != 'IN_PRODUCTION':
        raise Conflict('只有生产中的订单产品可以办理成品入库。')
    if not plan.crafts.filter(removed_at__isnull=True, plan_category='ASSEMBLY',
            craft_type_snapshot='INTERNAL', craft__status='ACTIVE').exists():
        raise Conflict('装配工序已停用，请先核对计划。')
    receipt_rows = FinishedGoodsReceipt.objects.filter(production_task_product=product)
    if exclude_receipt_id is not None:
        receipt_rows = receipt_rows.exclude(pk=exclude_receipt_id)
    totals = receipt_rows.aggregate(
        total=Sum('received_quantity'),
        confirmed=Sum('received_quantity', filter=Q(status=FinishedGoodsReceiptStatus.CONFIRMED)),
    )
    total = int(totals['total'] or 0)
    maximum = int((Decimal(product.quantity)*(1+Decimal(task.order_tolerance_percent)/100)).to_integral_value(rounding=ROUND_FLOOR))
    if product.quantity <= 0 or not product.unit_id or maximum < 0:
        raise ValidationError('订单数量、单位或允许偏差不完整。')
    order_maximum = maximum
    confirmed = int(totals['confirmed'] or 0)
    if warehouse_direct:
        # 仓库不读取工价与报工。已申请的款色先确认原单，其他款仍可直入。
        reporting = {'warehouse_direct': True, 'pending_receipt': total > confirmed}
    else:
        reporting = assembly_reporting_limit(product, confirming=confirmation)
        limit = reporting.pop('receipt_limit')
        if confirmation:
            # 仓库直入占订单数量，不占已提交装配申请的报工依据。
            limit += receipt_rows.filter(assembly_source__snapshot__contains={'warehouse_direct': True}).aggregate(
                qty=Sum('received_quantity'))['qty'] or 0
        maximum = min(maximum, limit)
    values = dict(schedule_product_id=str(plan.pk), schedule_number=plan.schedule.schedule_number,
        production_task_product_id=str(product.pk), task_number=task.task_number, order_number=task.order_number,
        product_number=product.product_number_snapshot, product_name=product.product_name_snapshot,
        item_number=product.item_number_snapshot, specification=product.specification_snapshot,
        actual_color=product.color_name_snapshot, unit_id=str(product.unit_id), unit_name=product.unit.unit_name,
        order_quantity=int(product.quantity), tolerance_percent=str(task.order_tolerance_percent),
        maximum_receivable=maximum, received_total=total, confirmed_received_total=confirmed,
        remaining_receivable=0 if reporting.get('pending_receipt') else max(0, maximum-total),
        order_maximum=order_maximum, **reporting,
        receipt_date=str(timezone.localdate()), actor_name=request.employee.display_name)
    revision = digest([values, str(plan.updated_at), str(plan.schedule.updated_at), str(task.updated_at), str(product.updated_at)])
    return plan, product, values, '"'+revision+'"'


def assembly_task_context(request, plan_id, *, lock=False, warehouse_direct=False):
    """从同一有效排产取当前员工有权办理的装配款色，沿用逐款的报工及入库额度。"""
    first = load_context(request, plan_id, lock=lock, warehouse_direct=warehouse_direct)
    plans = receipt_plans_for_category(request, 'ASSEMBLY', warehouse_direct=warehouse_direct).filter(schedule_id=first[0].schedule_id)
    contexts = {plan_id: first}
    for pk in plans.exclude(pk=plan_id).order_by('line_number', 'pk').values_list('pk', flat=True):
        contexts[pk] = load_context(request, pk, lock=lock, warehouse_direct=warehouse_direct)
    etag = '"' + digest([row[3] for row in contexts.values()]) + '"' if len(contexts) > 1 else first[3]
    return contexts, etag


def _previous_receipt(request, request_id, payload_hash, *, warehouse_direct=False):
    lock_id = int.from_bytes(hashlib.sha256(str(request_id).encode()).digest()[:8], 'big', signed=True)
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [lock_id])
    # 已成功原单按来源数据权限核对，不受后来作废计划或移除工序影响。
    previous = AssemblyReceiptSource.objects.select_related('receipt').filter(request_id=request_id).first()
    if previous:
        if warehouse_direct or previous.snapshot.get('warehouse_direct'):
            if not (warehouse_direct and previous.snapshot.get('warehouse_direct')
                    and previous.receipt.submitted_by_employee_id == request.employee.pk):
                raise ReceiptRequestConflict('入库请求编号已使用，请核对原单。')
        else:
            plans = ProductionScheduleProduct.objects.filter(schedule__in=accessible_production_schedules(request))
            get_object_or_404(scoped_assembly_receipt_sources(plans, request, historical=True), pk=previous.schedule_product_id)
        if previous.payload_hash != payload_hash:
            raise ReceiptRequestConflict('同一入库请求不能修改内容，请先核对原单。')
        return previous.receipt
    from .receipt_request_history import require_receipt_request_not_deleted
    require_receipt_request_not_deleted(object_type='FINISHED_GOODS_RECEIPT', request_id=request_id)


def _check_receipt_etag(request, etag):
    if not request.headers.get('If-Match'):
        raise PreconditionRequired('请先读取当前入库额度。')
    if request.headers.get('If-Match') != etag:
        raise PreconditionFailed('订单或入库额度已变化，请刷新后重新确认。')


def _create_receipt(request, data, payload_hash, source, *, direct_location=None):
    plan, product, context, _ = source
    if not data.get('location_id') and not MigrationRecorder(connection).migration_qs.filter(
        app='inventory', name=PENDING_LOCATION_MIGRATION,
    ).exists():
        raise DatabaseMigrationRequired('请先完成成品入库数据库迁移，再提交不指定库位的入库申请。')
    validated = dict(production_task_product_id=product.pk, location_id=data.get('location_id'),
        supplier=None, expected_received_total=context['received_total'], received_quantity=data['received_quantity'],
        quantity_per_box=data.get('quantity_per_box'), unit_id=product.unit_id,
        actual_color=data['actual_color'] if data.get('location_id') and not direct_location else (data['actual_color'] or product.color_name_snapshot),
        remark=data.get('remark',''))
    receipt = create_finished_goods_receipt(
        validated_data=validated, actor_employee=request.employee, request=request, direct_location=direct_location,
    )
    AssemblyReceiptSource.objects.create(receipt=receipt, schedule_product=plan, request_id=data['request_id'],
        payload_hash=payload_hash, receipt_date=data['receipt_date'], snapshot={**context,
            'received_after':context['received_total']+receipt.received_quantity,
            'status': receipt.status,
            **({'confirmed_at': receipt.confirmed_at.isoformat(), 'confirmed_by_employee_id': str(request.employee.pk)}
               if direct_location else {})})
    if direct_location:
        from .notification_events import assembly_receipt_confirmed
        assembly_receipt_confirmed(receipt, request.employee)
    else:
        from .notification_events import assembly_receipt_submitted
        assembly_receipt_submitted(receipt, request.employee)
    return receipt


@transaction.atomic
def submit_assembly_receipt(request, data):
    payload_hash = digest(data)
    previous = _previous_receipt(request, data['request_id'], payload_hash)
    if previous:
        return previous, True
    source = load_context(request, data['schedule_product_id'], lock=True)
    _check_receipt_etag(request, source[3])
    return _create_receipt(request, data, payload_hash, source), False


@transaction.atomic
def submit_assembly_batch(request, data, *, warehouse_direct=False):
    """只登记填写的款色。装配提交待确认，仓库直入整批确认，任一行失败全部回滚。"""
    if warehouse_direct:
        require_direct_finished(request)
    payload_hash = digest(['warehouse_direct', data] if warehouse_direct else data)
    key = data['request_id']
    # 第一行占用整次请求编号，避免重试时更换或增减明细绕过原单内容校验。
    lines = [dict(line, request_id=key if index == 0 else uuid5(key, str(line['schedule_product_id'])),
                  receipt_date=data['receipt_date'], actual_color='')
             for index, line in enumerate(data['lines'])]
    previous = [_previous_receipt(request, line['request_id'], payload_hash, warehouse_direct=warehouse_direct) for line in lines]
    if all(previous):
        return previous, True
    if any(previous):
        raise ReceiptRequestConflict('本次提交的原入库记录不完整，请先核对原单。')
    contexts, etag = assembly_task_context(request, data['schedule_product_id'], lock=True, warehouse_direct=warehouse_direct)
    _check_receipt_etag(request, etag)
    for line in lines:
        source = contexts.get(line['schedule_product_id'])
        if not source:
            raise ValidationError({'lines': '请选择本任务可办理的装配产品。'})
        row = source[2]
        if warehouse_direct and row['pending_receipt']:
            raise Conflict('该款色已有待确认入库单，请从入库记录确认原单。')
        if line['received_quantity'] > row['remaining_receivable']:
            name = row['actual_color'] or row['product_name']
            raise ValidationError({'lines': f"{name}最多可入库 {row['remaining_receivable']} {row['unit_name']}。"})
    locations = {}
    if warehouse_direct:
        ids = {line['location_id'] for line in lines}
        locations = lock_finished_goods_locations(ids)
        if len(locations) != len(ids):
            raise ValidationError({'lines': '成品库位不存在，请重新选择。'})
    # 同一事务逐行重算，前面各行占用的箱位或共用报工额度也参与校验。
    return [_create_receipt(request, line, payload_hash, contexts[line['schedule_product_id']],
                            direct_location=locations[str(line['location_id'])] if warehouse_direct else None)
            for line in lines], False


@transaction.atomic
def confirm_pending_assembly_receipt(request, receipt_id, confirmation, *, expected_etag=None):
    from .selectors import scoped_finished_receipts
    if not scoped_finished_receipts(FinishedGoodsReceipt.objects.filter(pk=receipt_id), request,
                                    'inventory.confirm_finishedgoodsreceipt').exists():
        from django.http import Http404
        raise Http404
    source = lock_assembly_receipt_source(receipt_id)
    if source.receipt.status == FinishedGoodsReceiptStatus.PENDING:
        _plan, _product, context, _etag = load_context(
            request, source.schedule_product_id, lock=True, exclude_receipt_id=source.receipt_id, confirmation=True,
        )
        if source.receipt.received_quantity > context['remaining_receivable']:
            raise ValidationError({'receipt': '提交后订单额度或报工最低数量已变化，当前入库数量不能确认。'})
    receipt, replayed = confirm_finished_goods_receipt(
        receipt_id=source.receipt_id, actor_employee=request.employee, request=request, confirmation=confirmation,
        expected_etag=expected_etag,
    )
    if not replayed:
        source.snapshot = {**source.snapshot, 'status': receipt.status,
                           'confirmed_at': receipt.confirmed_at.isoformat() if receipt.confirmed_at else None,
                           'confirmed_by_employee_id': str(receipt.confirmed_by_employee_id)}
        source.save(update_fields=['snapshot'])
        # 通知版本包含来源快照，必须在确认信息保存后登记，避免消息立即失效。
        from .notification_events import assembly_receipt_confirmed
        assembly_receipt_confirmed(receipt, request.employee)
    return receipt, replayed


def lock_assembly_receipt_source(receipt_id):
    source = get_object_or_404(AssemblyReceiptSource.objects.select_related(
        'schedule_product__schedule'), receipt_id=receipt_id)
    plan = source.schedule_product
    # 与装配提交、确认一致：计划→任务→产品→计划产品→来源→原单。
    ProductionSchedule.objects.select_for_update().get(pk=plan.schedule_id)
    ProductionTask.objects.select_for_update().get(pk=plan.schedule.production_task_id)
    ProductionTaskProduct.objects.select_for_update().get(pk=plan.product_line_id)
    ProductionScheduleProduct.objects.select_for_update().get(pk=plan.pk)
    return get_object_or_404(AssemblyReceiptSource.objects.select_for_update(of=('self',)).select_related(
        'receipt', 'schedule_product'), receipt_id=receipt_id)


@transaction.atomic
def delete_pending_assembly_receipt(request, receipt_id):
    from apps.access_control.module_policy import has_permission
    from apps.core.auth import active_employee_for
    if active_employee_for(request.user) is None or not has_permission(request, 'inventory.delete_finishedgoodsreceipt'):
        raise PermissionDenied('没有删除装配待入库记录的权限。')
    source = lock_assembly_receipt_source(receipt_id)
    receipt = get_object_or_404(FinishedGoodsReceipt.objects.select_for_update(), pk=receipt_id)
    if receipt.status != FinishedGoodsReceiptStatus.PENDING:
        raise Conflict('已入库记录不能删除。')
    if not can_delete_pending_receipt(request, receipt, 'ASSEMBLY'):
        raise PermissionDenied('只能删除本人提交的待入库记录。')
    require_matching_etag(request, receipt)
    if (receipt.source_type != 'PRODUCTION_ORDER' or receipt.source_sample_inventory_line_id
            or receipt.confirmed_at is not None or receipt.remaining_quantity != 0
            or receipt.remaining_box_slots not in (None, 0) or receipt.outbound_lines.exists()):
        raise Conflict('入库记录已有库存或出库引用，不能删除。')
    try:
        from apps.core.audit import write_audit_log
        write_audit_log(object_type='FINISHED_GOODS_RECEIPT', object_id=receipt.pk, action='DELETED',
            actor_employee=request.employee, context_type='PRODUCTION_SCHEDULE',
            context_id=source.schedule_product.schedule_id, request=request,
            before_data={'receipt_number': receipt.receipt_number,
                         'submission_request_id': str(source.request_id),
                         'product_line_id': str(receipt.production_task_product_id), 'status': receipt.status})
        source.delete()
        receipt.delete()
    except ProtectedError as error:
        raise Conflict('入库记录已有业务引用，不能删除。') from error


def assembly_candidates(request, *, q, page, page_size, page_by, warehouse_direct=False):
    visible = receipt_plans_for_category(request, 'ASSEMBLY', warehouse_direct=warehouse_direct).filter(
        schedule__production_task__status='IN_PRODUCTION',
    ).prefetch_related(None)
    matched = visible
    if q:
        matched = visible.filter(
            Q(schedule__schedule_number__icontains=q) | Q(product_line__product_name_snapshot__icontains=q)
            | Q(schedule__production_task__task_number__icontains=q) | Q(product_line__color_name_snapshot__icontains=q)
            | Q(product_line__product_number_snapshot__icontains=q)
        )
    start = (page - 1) * page_size
    if page_by == 'task':
        # 每个任务只有一张有效排产单。搜索命中某个颜色时，仍列出本单内有权限的全部装配行。
        schedules = matched.order_by('-schedule__created_at', 'schedule_id').values_list('schedule_id', flat=True).distinct()
        total = schedules.count()
        ids = list(schedules[start:start + page_size])
        plans = list(visible.filter(schedule_id__in=ids).order_by('-schedule__created_at', 'schedule_id', 'line_number', 'pk'))
    else:
        total = matched.count()
        plans = list(matched.order_by('-schedule__created_at', 'pk')[start:start + page_size])
    progress = assembly_progress_for_plans(plans)
    items, groups = [], {}
    for plan in plans:
        product = plan.product_line
        identity = dict(id=str(plan.pk), schedule_number=plan.schedule.schedule_number,
                        task_number=plan.schedule.production_task.task_number)
        values = dict(product_number=product.product_number_snapshot, product_name=product.product_name_snapshot,
                      specification=product.specification_snapshot, unit_name=plan.unit_name_snapshot,
                      order_quantity=progress[str(plan.pk)]['required'], received_total=progress[str(plan.pk)]['received'])
        if page_by == 'task':
            group = groups.setdefault(plan.schedule_id, dict(**identity, products=[]))
            group['products'].append(dict(**values, color=product.color_name_snapshot, material=product.material_snapshot))
        else:
            items.append(dict(**identity, **values))
    return {'items': list(groups.values()) if page_by == 'task' else items, 'total': total}


def assembly_progress_for_plans(plans):
    """仅供入库统计；不得用于更新或覆盖报工计划状态。"""
    totals = dict(FinishedGoodsReceipt.objects.filter(
        production_task_product_id__in=[p.product_line_id for p in plans],
        status=FinishedGoodsReceiptStatus.CONFIRMED,
    )
        .values('production_task_product_id').annotate(total=Sum('received_quantity')).values_list('production_task_product_id','total'))
    return {str(p.pk): {'complete':totals.get(p.product_line_id,0)>=p.product_line.quantity,
        'received':int(totals.get(p.product_line_id,0)), 'required':int(p.product_line.quantity)} for p in plans}
