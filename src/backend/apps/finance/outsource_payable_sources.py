"""把已生效的回货质检或加工点交接，按原业务行交给财务核价。"""
from decimal import Decimal

from apps.material_issues.models import MetalProcessingExternalGoodReturn
from apps.outsourcing.models import OutsourcingReturnLine, TubeOutsourcingReceiptLine, TubePlanReceiptLine


def _decimal(value):
    return None if value is None else Decimal(str(value))


def _receipt_prices(receipt):
    if receipt.source_kind in ('PLAN', 'TUBE'):
        model = TubePlanReceiptLine if receipt.source_kind == 'PLAN' else TubeOutsourcingReceiptLine
        return {pk: (snapshot.get('price_unit', 'PIECE'), _decimal(snapshot.get('unit_area_sqm')),
                     _decimal(snapshot.get('unit_price')))
                for pk, snapshot in model.objects.filter(receipt_id=receipt.source_id).values_list('pk', 'snapshot')}
    if receipt.source_kind == 'METAL_REWORK':
        pairs = MetalProcessingExternalGoodReturn.objects.filter(pk=receipt.source_id).values_list('pk', 'order__unit_price')
    else:
        pairs = OutsourcingReturnLine.objects.filter(return_record_id=receipt.source_id).values_list('pk', 'allocation__unit_price')
    return {pk: ('PIECE', None, price) for pk, price in pairs}


def sync_quality_payables(receipt, request):
    from .outsource_payable_services import outsource_payable_enabled, sync_source
    if not outsource_payable_enabled(receipt.created_at):
        return
    rows = []
    if receipt.status == 'CHECKED':
        prices = _receipt_prices(receipt)
        for line in receipt.lines.filter(accepted_quantity__gt=0):
            price_unit, area, price = prices.get(line.source_line_id, ('PIECE', None, None))
            rows.append(dict(
                source_line_id=line.pk, source_number=receipt.receipt_number, business_date=receipt.receipt_date,
                order_id=receipt.order_id, order_number=receipt.order_number,
                production_task_id=receipt.production_task_id,
                production_task_number=receipt.production_task.task_number if receipt.production_task_id else '',
                product_name=line.product_name, craft_name=receipt.craft_name,
                factory_id=line.factory_id, factory_name=line.factory_name, part_name=line.part_name,
                unit=line.unit, quantity=line.accepted_quantity, reference_unit_price=price,
                price_unit=price_unit, unit_area_sqm=area,
                source_snapshot={
                    'source_order_kind': receipt.source_kind, 'craft_id': str(receipt.craft_id) if receipt.craft_id else None,
                    'source_receipt_id': str(receipt.source_id), 'product_line_id': str(line.product_line_id) if line.product_line_id else None,
                    'source_receipt_line_id': str(line.source_line_id), 'received_quantity': str(line.received_quantity),
                    'accepted_quantity': str(line.accepted_quantity), 'defective_quantity': str(line.defective_quantity),
                    'actor_id': str(receipt.received_by_id) if receipt.received_by_id else None,
                    'actor_name': receipt.received_by.display_name if receipt.received_by_id else '',
                    'checked_by_name': receipt.checked_by.display_name, 'checked_at': receipt.checked_at.isoformat(),
                }))
    sync_source(source_kind='QUALITY', source_id=receipt.pk, rows=rows, actor_employee=request.employee, request=request)


def sync_direct_payables(action, request):
    from .outsource_payable_services import outsource_payable_enabled, sync_source
    if not outsource_payable_enabled(action.created_at):
        return
    batch = action.order
    product = batch.product_line
    rows = []
    if batch.status in ('PROCESSING', 'COMPLETED'):
        inputs = batch.inputs.filter(source_kind='PROCESSOR').select_related('print_order_line__order__craft')
        for line in inputs:
            origin = line.print_order_line
            source = line.snapshot['processor_source']
            print_price = line.snapshot.get('print_price') or {}
            rows.append(dict(
                source_line_id=line.pk, source_number=batch.order_number, business_date=action.actual_dispatch_date,
                order_id=origin.order_id, order_number=source['order_number'],
                production_task_id=product.production_task_id, production_task_number=product.production_task.task_number,
                product_name=product.product_name_snapshot, craft_name=origin.order.craft.name,
                factory_id=origin.factory_id, factory_name=source['factory_name'], part_name=line.snapshot['part_name'],
                unit=line.snapshot['unit'], quantity=Decimal(line.quantity), price_unit='PIECE',
                reference_unit_price=_decimal(print_price.get('unit_price')), unit_area_sqm=None,
                source_snapshot={
                    'source_order_kind': 'DIRECT', 'craft_id': str(origin.order.craft_id),
                    'print_order_line_id': str(origin.pk), 'product_line_id': str(product.pk),
                    'dispatched_quantity': str(line.quantity),
                    'actor_id': str(action.actor_employee_id), 'actor_name': action.actor_employee.display_name,
                    'receiver_factory_id': str(line.factory_id), 'receiver_factory_name': line.snapshot['factory_name'],
                    'sewing_order_id': str(batch.plan_id), 'sewing_order_number': batch.plan.public_order_number,
                }))
    sync_source(source_kind='DIRECT', source_id=batch.pk, rows=rows, actor_employee=request.employee, request=request)
