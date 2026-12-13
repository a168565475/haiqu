from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.access_control import module_policy
from apps.access_control.resource_scopes import filter_crafts
from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict, DatabaseMigrationRequired
from apps.core.audit import write_audit_log
from apps.finance.outsource_payable_sources import sync_quality_payables
from apps.inventory.models import WarehouseType, WarehouseZone
from apps.inventory.public_stock_cutover import stock_write_transaction

from .quality_models import OutsourcingQualityLine, OutsourcingQualityReceipt
from .quality_schema import quality_schema_ready


QUALITY_VIEW = 'outsourcing.view_outsourcingqualityreceipt'
QUALITY_CONFIRM = 'outsourcing.confirm_outsourcingqualityreceipt'


def require_quality_schema():
    if not quality_schema_ready():
        raise DatabaseMigrationRequired('外发品质检验尚未启用，请联系管理员完成质检数据库迁移。')


def scoped_quality_receipts(request, permission):
    rows = OutsourcingQualityReceipt.objects.exclude(status='VOID')
    if not module_policy.has_permission(request, permission):
        return rows.none()
    return filter_crafts(rows, request, permission)


def quality_receipts_for_read(request):
    confirmable = scoped_quality_receipts(request, QUALITY_CONFIRM)
    visible = scoped_quality_receipts(request, QUALITY_VIEW) | confirmable
    return (visible.annotate(can_confirm=Exists(confirmable.filter(pk=OuterRef('pk'), status='PENDING')),
                             can_reopen=Exists(confirmable.filter(pk=OuterRef('pk'), status='CHECKED')))
            .select_related('production_task', 'received_by', 'checked_by'))


def filter_quality_receipts(rows, quality, keyword):
    rows = rows.filter(status=quality)
    if keyword:
        lines = OutsourcingQualityLine.objects.filter(receipt_id=OuterRef('pk')).filter(
            Q(factory_name__icontains=keyword) | Q(part_name__icontains=keyword) | Q(product_name__icontains=keyword))
        rows = rows.filter(Q(receipt_number__icontains=keyword) | Q(order_number__icontains=keyword)
                           | Q(production_task__task_number__icontains=keyword)
                           | Q(craft_name__icontains=keyword) | Exists(lines))
    return rows


def disposition_zones():
    zones = WarehouseZone.objects.filter(status='ACTIVE', warehouse__status='ACTIVE',
                                         warehouse__warehouse_type__in=[WarehouseType.DEFECTIVE, WarehouseType.SEMI_FINISHED])
    result = {'DEFECTIVE': [], 'AVAILABLE': []}
    for pk, warehouse_type, warehouse_name, zone_name in zones.values_list(
            'pk', 'warehouse__warehouse_type', 'warehouse__warehouse_name', 'zone_name'):
        kind = 'DEFECTIVE' if warehouse_type == WarehouseType.DEFECTIVE else 'AVAILABLE'
        result[kind].append({'id': pk, 'name': f'{warehouse_name} / {zone_name}'})
    return result


def lock_quality_receipt(request, receipt_id):
    rows = scoped_quality_receipts(request, QUALITY_CONFIRM)
    hint = get_object_or_404(rows.only('source_kind', 'order_id'), pk=receipt_id)
    if hint.source_kind == 'PLAN':
        from .tube_kinds import lock_source_product
        from .tube_models import TubeOutsourcingOrder
        # 原总单更正和已印件发货均先锁来源产品；质检在同一锁序内核对本次回货。
        order = get_object_or_404(TubeOutsourcingOrder.objects.only('product_line_id', 'source_kind'),
                                  pk=hint.order_id, is_plan=True)
        lock_source_product(order.product_line_id, order.source_kind)
    receipt = get_object_or_404(rows.select_for_update(), pk=receipt_id)
    require_matching_etag(request, receipt)
    return receipt


@stock_write_transaction
def confirm_quality(request, receipt_id, entries):
    receipt = lock_quality_receipt(request, receipt_id)
    if receipt.status != 'PENDING':
        raise Conflict('该批外发回货已经检验，请刷新查看原检验结果。')
    lines = list(receipt.lines.select_for_update().order_by('pk'))
    submitted = {entry['id']: entry for entry in entries}
    if submitted.keys() != {line.pk for line in lines}:
        raise ValidationError({'lines': '请按当前回货批次提交全部明细，刷新后重试。'})
    decisions = []
    for line in lines:
        entry = submitted[line.pk]
        accepted = entry['accepted_quantity']
        defective = entry['defective_quantity']
        if accepted + defective != line.received_quantity:
            raise ValidationError({'lines': f'{line.part_name}的合格数与不良数之和须等于本次实收数。'})
        target_zone = entry.get('target_zone_id')
        reclassified = defective != line.initial_defective_quantity
        if reclassified != bool(target_zone):
            raise ValidationError({'lines': f'{line.part_name}请仅在良品与不良品数量发生调整时选择对应去向库区。'})
        if reclassified:
            from .quality_stock import apply_quality_stock
            apply_quality_stock(receipt=receipt, line=line, defective_quantity=defective,
                                defect_reason=entry['defect_reason'], target_zone_id=target_zone, request=request)
        line.accepted_quantity = accepted
        line.defective_quantity = defective
        line.defect_reason = entry['defect_reason']
        line.target_zone_id = target_zone
        line.save(update_fields=['accepted_quantity', 'defective_quantity', 'defect_reason', 'target_zone', 'updated_at'])
        decisions.append({'source_line_id': line.source_line_id, 'received_quantity': line.received_quantity,
                          'initial_defective_quantity': line.initial_defective_quantity, **entry})
    receipt.status = 'CHECKED'
    receipt.checked_by = request.employee
    receipt.checked_at = timezone.now()
    receipt.save(update_fields=['status', 'checked_by', 'checked_at', 'updated_at'])
    sync_quality_payables(receipt, request)
    write_audit_log(object_type='OUTSOURCING_QUALITY_RECEIPT', object_id=receipt.pk, action='QUALITY_CONFIRMED',
                    actor_employee=request.employee, request=request, context_type='PRODUCTION_TASK' if receipt.production_task_id else '',
                    context_id=receipt.production_task_id, after_data={'source_kind': receipt.source_kind,
                        'source_id': receipt.source_id, 'receipt_number': receipt.receipt_number, 'lines': decisions})
    return receipt


@stock_write_transaction
def reopen_quality(request, receipt_id):
    receipt = lock_quality_receipt(request, receipt_id)
    if receipt.status != 'CHECKED':
        raise Conflict('只有已检验的外发回货可以撤回检验。')
    if receipt.lines.filter(target_zone__isnull=False).exists():
        from .quality_stock import reverse_quality_stock
        reverse_quality_stock(receipt, request)
    before = {'checked_by': receipt.checked_by_id, 'checked_at': receipt.checked_at,
              'lines': list(receipt.lines.values('source_line_id', 'accepted_quantity', 'defective_quantity',
                                                 'target_zone_id', 'defect_reason'))}
    receipt.lines.update(accepted_quantity=None, defective_quantity=None, defect_reason='',
                         target_zone=None, updated_at=timezone.now())
    receipt.status = 'PENDING'
    receipt.checked_at = receipt.checked_by_id = None
    receipt.save(update_fields=['status', 'checked_at', 'checked_by', 'updated_at'])
    sync_quality_payables(receipt, request)
    write_audit_log(object_type='OUTSOURCING_QUALITY_RECEIPT', object_id=receipt.pk, action='QUALITY_REOPENED',
                    actor_employee=request.employee, request=request,
                    context_type='PRODUCTION_TASK' if receipt.production_task_id else '',
                    context_id=receipt.production_task_id, before_data=before,
                    after_data={'source_kind': receipt.source_kind, 'source_id': receipt.source_id, 'status': receipt.status})
    return receipt
