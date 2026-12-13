from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from apps.boms.models import Bom, BomLine
from apps.core.api.exceptions import Conflict
from apps.outsourcing.api.tube_serializers import TubePlanDispatchSerializer, TubePlanQuantityWriteSerializer, TubeReceiptWriteSerializer
from apps.outsourcing.models import TubeOutsourcingOrder, TubePlanReceipt
from apps.outsourcing.plan_selectors import plan_quantities, plan_receipt_preview
from apps.outsourcing.plan_services import dispatch_plan, receive_plan, update_plan_quantity
from apps.outsourcing.tube_services import _stock_amount
from apps.outsourcing.tube_selectors import DISPATCH_PERMISSION, RETURN_PERMISSION, require_saved_order_access, saved_orders_for_permission, source_factories
from .write_actions import BoundAction, fields, validated, versioned

TUBE_PERMISSIONS = {'tube-dispatch': DISPATCH_PERMISSION, 'tube-receive': RETURN_PERMISSION,
                    'tube-quantity': 'outsourcing.change_outsourcingorder'}
SOURCES = ('RAW_PIPE', 'PUBLIC_SEMI', 'METAL')


def bind_tube(request, action, pk, params, request_id):
    permission = TUBE_PERMISSIONS[action]
    orders = saved_orders_for_permission(request, permission).filter(craft__outsourcing_code='POWDER_COATING',
        source_kind__in=SOURCES, plan__isnull=True, is_plan=True)
    order = get_object_or_404(orders, pk=pk)
    require_saved_order_access(request, order, permission)
    scoped = versioned(request, order)
    before = {'number': order.order_number, 'status': order.status, 'version': order.version,
              'lines': [{'id': str(x.pk), 'quantity': x.quantity, 'part': x.snapshot.get('part_name'),
                         'component_identity': str(x.component_identity)} for x in order.lines.order_by('pk')]}
    before['progress'] = plan_quantities([order])[str(pk)]
    if action == 'tube-dispatch':
        fields(params, ['source_kind', 'zone_id', 'lines', 'actual_dispatch_date', 'remark'])
        data = validated(TubePlanDispatchSerializer, {**params, 'client_request_id': request_id})
        if data['source_kind'] not in SOURCES or order.source_snapshot.get('part_flow'):
            raise ValidationError('每次仅办理一批管材发货。')
        for row in params['lines']:
            fields(row, ['component_identity', 'factory_id', 'quantity'])
        effect = '生成一张发货批次并按来源记账。本接口不提供发货撤销。'
    elif action == 'tube-quantity':
        data = validated(TubePlanQuantityWriteSerializer, params)
        for row in params['lines']:
            fields(row, ['order_line_id', 'quantity'])
        effect = '调整总单目标数量；已发批次和历史实收量保留。'
    else:
        fields(params, ['warehouse_id', 'receipt_date', 'lines', 'remark'])
        data = validated(TubeReceiptWriteSerializer, {**params, 'client_request_id': request_id})
        effect = '按本批实收数量入库并生成凭证。总单达标自动完成。本接口不提供入库撤销。'

    def run(*, preview):
        latest = Bom.objects.filter(product_line_id=order.product_line_id, archived_at=None).order_by('-version_number','-updated_at','-pk').first()
        if not latest or latest.status != 'VERIFIED':
            raise Conflict('当前产品的最新 BOM 尚未确认。')
        factories = set(order.lines.values_list('factory_id', flat=True))
        if factories - set(source_factories(request, order.craft, permission).filter(pk__in=factories, status='ACTIVE').values_list('pk',flat=True)):
            raise Conflict('加工厂已停用或未获本工艺授权。')
        result = {'order_id': str(pk), 'bom_id': str(latest.pk), 'bom_version': latest.version_number}
        if action == 'tube-dispatch':
            dispatch = dispatch_plan(order_id=pk, data=data, request=scoped, preview=preview)
            if preview:
                result.update(dispatch)
            else:
                batch = TubeOutsourcingOrder.objects.get(plan_id=pk, client_request_id=request_id)
                result.update(batch_id=str(batch.pk), batch_number=batch.order_number)
        elif action == 'tube-quantity':
            if order.source_kind == 'RAW_PIPE':
                quantities = {row['order_line_id']: row['quantity'] for row in data['lines']}
                current_parts = {row.component_identity: row for row in BomLine.objects.filter(
                    section__bom=latest, section__section_type='PROFILE')}
                for line in order.lines.all():
                    part = current_parts.get(line.component_identity)
                    if not part:
                        raise Conflict('原部位不在最新 BOM 中，请重新核对。')
                    if line.pk in quantities:
                        _stock_amount('RAW_PIPE', quantities[line.pk], {'pieces_per_bar': part.pieces_per_bar,
                            'raw_bar_length_m': part.raw_bar_length_m, 'part_name': part.part_name})
            update_plan_quantity(order_id=pk, data=data, request=scoped, preview=preview)
        else:
            if preview:
                readiness = plan_receipt_preview(order, scoped)
                if not readiness['can_receive']:
                    raise Conflict('；'.join(readiness['blockers']))
                result['received'] = [{'line_id': str(row['order_line_id']), 'quantity': row['received_quantity'],
                                        'zone_id': str(row['zone_id']) if row['zone_id'] else None} for row in data['lines']]
                increments = {row['line_id']: row['quantity'] for row in result['received']}
                complete = all(int(row['received_quantity']) + increments.get(line_id, 0) >= int(row['bom_quantity'])
                               for line_id, row in before['progress']['lines'].items())
                result['status'] = 'COMPLETED' if complete else 'PROCESSING'
            receive_plan(order_id=pk, data=data, request=scoped, preview=preview)
            if not preview:
                receipt = TubePlanReceipt.objects.get(order_id=pk, client_request_id=request_id)
                result.update(receipt_id=str(receipt.pk), receipt_number=receipt.receipt_number)
        if not preview:
            order.refresh_from_db(fields=['status', 'version'])
            result.update(status=order.status, version=order.version)
        return result

    return BoundAction(scoped.headers['If-Match'], before, run, effect)
