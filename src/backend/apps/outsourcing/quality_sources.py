"""从已经保存的加工件回货建立待检批次，库存仍由原回货事务办理。"""
from apps.core.api.exceptions import Conflict

from .quality_models import OutsourcingQualityLine, OutsourcingQualityReceipt
from .quality_schema import quality_schema_ready
from .tube_models import TubeOutsourcingLine


def quality_statuses(source_kind, source_ids, *other_kinds):
    ids = list(source_ids)
    if not ids or not quality_schema_ready():
        return {}
    return {str(source_id): status for source_id, status in OutsourcingQualityReceipt.objects.filter(
        source_kind__in=(source_kind, *other_kinds), source_id__in=ids, status__in=['PENDING', 'CHECKED']
    ).values_list('source_id', 'status')}


def attach_quality_statuses(rows, source_kind, *other_kinds):
    statuses = quality_statuses(source_kind, (row['id'] for row in rows), *other_kinds)
    for row in rows:
        if (status := statuses.get(str(row['id']))) is not None:
            row['quality_status'] = status
    return rows


def _create_batch(*, kind, source, order, number, date, order_number, task_id, craft_name, receiver_id, lines):
    if not lines:
        return
    receipt = OutsourcingQualityReceipt.objects.create(
        source_kind=kind, source_id=source.pk, order_id=order.pk, order_number=order_number,
        receipt_number=number, receipt_date=date, production_task_id=task_id,
        craft_id=order.craft_id, craft_name=craft_name, received_by_id=receiver_id,
    )
    OutsourcingQualityLine.objects.bulk_create(
        [OutsourcingQualityLine(receipt=receipt, **fields) for fields in lines])


def record_tube_quality(source, rows):
    if not quality_schema_ready():
        return
    order = source.order
    product = order.product_line
    factories = {}
    if order.is_plan and not order.source_snapshot.get('part_flow'):
        # 此类总单的实际发货允许另选加工厂，回货仅关联总单部件。
        for component, factory_id, name in TubeOutsourcingLine.objects.filter(
                order__plan=order, order__status__in=['PROCESSING', 'COMPLETED'],
                order__actions__kind='DISPATCH').values_list(
                    'component_identity', 'factory_id', 'snapshot__factory_name'):
            factories.setdefault(component, {})[factory_id] = name
    lines = []
    for row in rows:
        if not row.received_quantity:
            continue
        original = row.order_line
        factory_id, name = original.factory_id, row.snapshot.get('factory_name', '')
        candidates = factories.get(original.component_identity, {})
        if len(candidates) == 1:
            factory_id, name = next(iter(candidates.items()))
        elif candidates:
            factory_id, name = None, ''
        stock = row.snapshot['public_output_identity']['identity_snapshot']
        lines.append(dict(
            source_line_id=row.pk, product_line_id=product.pk, product_name=product.product_name_snapshot,
            factory_id=factory_id, factory_name=name or '', zone_id=row.zone_id,
            part_name=row.snapshot.get('part_name') or stock['part_name'],
            unit=row.snapshot.get('unit') or stock['unit_name'],
            received_quantity=row.received_quantity,
        ))
    _create_batch(kind='PLAN' if order.is_plan else 'TUBE', source=source, order=order,
                  number=source.receipt_number, date=source.receipt_date, order_number=order.public_order_number,
                  task_id=product.production_task_id, craft_name=order.craft.name,
                  receiver_id=source.actor_employee_id, lines=lines)


def record_regular_quality(source, *, kind='REGULAR'):
    if not quality_schema_ready():
        return
    order = source.order
    lines = []
    for row in source.lines.select_related('allocation__processing_item__order_product__schedule_product__product_line'):
        item = row.allocation.processing_item
        product = item.order_product.schedule_product.product_line
        defective = row.quality == 'DEFECTIVE'
        lines.append(dict(
            source_line_id=row.pk, product_line_id=product.pk, product_name=product.product_name_snapshot,
            factory_id=row.allocation.factory_id, factory_name=row.snapshot.get('factory') or '',
            zone_id=source.defective_zone_id if defective else source.zone_id,
            part_name=row.snapshot.get('component') or '', unit=row.snapshot.get('unit') or item.unit_snapshot,
            received_quantity=row.returned_quantity, initial_defective_quantity=row.returned_quantity if defective else 0,
            initial_defect_reason=row.snapshot.get('defect_reason', ''),
        ))
    _create_batch(kind=kind, source=source, order=order, number=source.return_number, date=source.return_date,
                  order_number=order.order_number, task_id=order.schedule.production_task_id,
                  craft_name=order.craft_name_snapshot, receiver_id=source.received_by_employee_id, lines=lines)


def record_rework_quality(source, product, issue_line):
    if not quality_schema_ready():
        return
    order = source.order
    _create_batch(kind='METAL_REWORK', source=source, order=order, number=source.return_number, date=source.return_date,
                  order_number=order.order_number, task_id=product.production_task_id,
                  craft_name=order.craft.name, receiver_id=source.received_by_employee_id, lines=[dict(
                      source_line_id=source.pk, product_line_id=product.pk, product_name=product.product_name_snapshot,
                      factory_id=order.factory_id, factory_name=source.snapshot['factory_name'], zone_id=source.zone_id,
                      part_name=source.snapshot.get('part_name') or '',
                      unit=source.snapshot.get('unit') or issue_line.unit.unit_name, received_quantity=source.good_pieces,
                  )])


def correct_plan_quality(source, quantities, date, *, void, request):
    if not quality_schema_ready():
        return
    receipt = OutsourcingQualityReceipt.objects.select_for_update().filter(source_kind='PLAN', source_id=source.pk).first()
    if receipt is None:
        return  # 启用前的原凭证从未建立质检。
    rows = list(receipt.lines.all())
    changed = void or any(row.received_quantity != quantities[row.source_line_id] for row in rows)
    if changed and receipt.status == 'CHECKED' and any(
            row.defective_quantity != row.initial_defective_quantity for row in rows):
        raise Conflict(f'{receipt.receipt_number}已办理质检库存转移，请到「品质检验 → 外发回货 → 已检验」'
                       '核对实物并撤回检验，再办理原入库更正。')
    if changed:
        receipt.status = 'VOID' if void else 'PENDING'
        receipt.checked_at = None
        receipt.checked_by_id = None
        if not void:
            for row in rows:
                row.received_quantity = quantities[row.source_line_id]
                row.accepted_quantity = row.defective_quantity = None
                row.defect_reason = ''
            OutsourcingQualityLine.objects.bulk_update(
                rows, ['received_quantity', 'accepted_quantity', 'defective_quantity', 'defect_reason'])
    receipt.receipt_date = date
    receipt.save(update_fields=['receipt_date', 'status', 'checked_at', 'checked_by', 'updated_at'])
    from apps.finance.outsource_payable_sources import sync_quality_payables
    sync_quality_payables(receipt, request)
