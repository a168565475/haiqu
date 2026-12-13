"""外发回货已经记过库存，品质复核只把分判差额转到实际选择的库区。"""
from uuid import uuid4

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.inventory.models import PublicStockMovement, SemiFinishedStockBalance, SemiFinishedStockMovement
from apps.inventory.public_stock_services import credit_public_stock, debit_public_stock, lock_public_stock_locations
from apps.inventory.stock_services import InventoryStockValidationError, credit_semi_finished_stock, debit_semi_finished_stock
from apps.material_issues.models import MaterialIssue, MaterialIssueLine
from apps.material_issues.public_issue_services import _lock_public_issue_stock, public_issue_quantity_context
from apps.material_issues.services import pending_issue_quantities
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct


TRANSFER = 'OUTSOURCING_QUALITY_TRANSFER'
RETURN_SOURCES = {
    'PLAN': 'TUBE_OUTSOURCING_RETURN', 'TUBE': 'TUBE_OUTSOURCING_RETURN',
    'REGULAR': 'OUTSOURCING_RETURN', 'METAL_ORIGINAL': 'OUTSOURCING_RETURN',
    'METAL_REWORK': 'METAL_P4_EXTERNAL_RETURN',
}


def _original_movement(receipt, line):
    source = dict(source_type=RETURN_SOURCES[receipt.source_kind], source_line_id=line.source_line_id,
                  source_id=receipt.order_id if receipt.source_kind == 'METAL_REWORK' else receipt.source_id,
                  direction='IN')
    public = PublicStockMovement.objects.select_related('balance__zone').filter(**source).first()
    if public:
        return public
    original = SemiFinishedStockMovement.objects.select_related('balance__zone').filter(**source).first()
    if original is None:
        raise Conflict(f'{receipt.receipt_number} 缺少原回货入库流水，请仓库核对。')
    return original


def _check_public_reservations(original, identity, quantity, number):
    # 同一实物可能被其它任务待审的领料单占用，沿用领料的锁及可用量算法。
    ProductionTask.objects.select_for_update(no_key=True).get(pk=original.production_task_id)
    ProductionTaskProduct.objects.select_for_update(no_key=True).get(pk=original.product_line_id)
    issue = MaterialIssue(production_task_id=original.production_task_id, product_line_id=original.product_line_id,
                          stock_mode='PUBLIC_V2')
    item = MaterialIssueLine(issue=issue, unit_id=original.balance.unit_id, line_type='SEMI', requested_quantity=quantity,
                             conversion_snapshot={'kind': 'PUBLIC_SEMI', 'public_identity': identity})
    _lock_public_issue_stock(issue, [item])
    context = public_issue_quantity_context(issue, lines=[item])
    pool = (original.balance.stock_kind, original.balance.identity_key, str(original.balance.unit_id))
    if quantity > context['stock'][pool] - context['pending_stock'][pool]:
        raise Conflict(f'{number} 的未占用库存不足以转出 {quantity}，请仓库核对相关领用单。')


@transaction.atomic
def apply_quality_stock(*, receipt, line, defective_quantity, defect_reason, request, target_zone_id=None):
    delta = defective_quantity - line.initial_defective_quantity
    if not delta:
        return
    if not target_zone_id:
        raise ValidationError({'target_zone_id': '请选本次质检差额实际移入的库区。'})
    original = _original_movement(receipt, line)
    _transfer(receipt, line, original, delta, target_zone_id, request, defect_reason, 'CONFIRM')


@transaction.atomic
def reverse_quality_stock(receipt, request):
    for line in receipt.lines.all().order_by('pk'):
        delta = line.defective_quantity - line.initial_defective_quantity
        if not delta:
            continue
        original = _original_movement(receipt, line)
        latest = type(original).objects.select_related('balance__zone').filter(
            source_type=TRANSFER, source_id=receipt.pk, direction='IN',
            snapshot__quality_line_id=str(line.pk), snapshot__operation='CONFIRM',
        ).order_by('-occurred_at', '-pk').first()
        if (latest is None or latest.quantity != abs(delta) or latest.balance.zone_id != line.target_zone_id
                or latest.snapshot.get('original_movement_id') != str(original.pk)):
            raise Conflict(f'{receipt.receipt_number} 缺少与本次检验相符的转区凭证，请仓库核对。')
        _transfer(receipt, line, latest, -delta, original.balance.zone_id, request, line.defect_reason, 'REOPEN')


def _transfer(receipt, line, original, delta, target_zone_id, request, defect_reason, operation):
    balance = original.balance
    from_quality, to_quality = ('AVAILABLE', 'DEFECTIVE') if delta > 0 else ('DEFECTIVE', 'AVAILABLE')
    if balance.quality != from_quality:
        raise Conflict(f'{receipt.receipt_number} 的原入库品质与本次分判不一致，请核对回货明细。')
    public = isinstance(original, PublicStockMovement)
    if public:
        identity = original.snapshot.get('public_identity') or original.snapshot.get('public_output_identity')
        if not identity:
            raise Conflict(f'{receipt.receipt_number} 缺少原入库的实物身份，请仓库核对。')
        if delta > 0:
            _check_public_reservations(original, identity, delta, receipt.receipt_number)
            if operation == 'CONFIRM' and original.snapshot.get('is_plan'):
                from .plan_models import TubePlanReceiptLine
                from .printed_pieces import printed_pieces_for_sewing
                printed_component = TubePlanReceiptLine.objects.filter(pk=line.source_line_id,
                    receipt__order__source_snapshot__screen_print_pieces=True).values_list('order_line__component_identity', flat=True).first()
                if printed_component:
                    available = printed_pieces_for_sewing(original.product_line_id)[str(printed_component)][1]
                    if delta > available:
                        raise Conflict(f'{receipt.receipt_number} 的丝印裁片已发往车缝，本任务剩余 {available}，请仓库核对。')
    zones = lock_public_stock_locations([balance.zone_id, target_zone_id])
    target = zones[target_zone_id]
    expected_type = 'DEFECTIVE' if delta > 0 else 'SEMI_FINISHED'
    if target.warehouse.warehouse_type != expected_type or target.status != 'ACTIVE' or target.warehouse.status != 'ACTIVE':
        raise ValidationError({'target_zone_id': '所选库区已停用或与本次品质去向不符。'})
    snapshot = {'receipt_number': receipt.receipt_number, 'original_movement_id': str(original.pk),
                'original_line_id': str(line.source_line_id), 'reason': defect_reason,
                'quality_line_id': str(line.pk), 'operation': operation}
    if public:
        snapshot['public_identity'] = identity
    # 每次有效分判或撤回产生一对新的进出流水；检验单的行锁和版本保证整次操作只办理一次。
    movement = dict(quantity=abs(delta), source_type=TRANSFER, source_id=receipt.pk, source_line_id=uuid4(),
                    actor_employee=request.employee, snapshot=snapshot)
    try:
        if public:
            movement.update(production_task=original.production_task_id, product_line=original.product_line_id,
                            bom_line=original.bom_line_id)
            debit_public_stock(balance_id=balance.pk, **movement)
            credit_public_stock(identity=identity, zone=target, quality=to_quality, **movement)
        else:
            if delta > 0:
                locked = SemiFinishedStockBalance.objects.select_for_update().get(pk=balance.pk)
                _, reserved = pending_issue_quantities(semi_balance_ids=[balance.pk])
                if delta > locked.quantity - reserved.get(balance.pk, 0):
                    raise Conflict(f'{receipt.receipt_number}，原库区「{balance.zone.zone_name}」未占用库存不足以转出 {delta}。')
            debit_semi_finished_stock(balance_id=balance.pk, **movement)
            credit_semi_finished_stock(production_task=balance.production_task, product_line=balance.product_line,
                                       bom_line=balance.bom_line, completed_craft=balance.completed_craft,
                                       color_snapshot=balance.color_snapshot, unit=balance.unit,
                                       zone=target, quality=to_quality, **movement)
    except InventoryStockValidationError as exc:
        raise Conflict(f'{receipt.receipt_number}，原库区「{balance.zone.zone_name}」本次需转出 {abs(delta)}。'
                       f'请仓库核对：{"；".join(map(str, exc.detail))}') from exc
