"""登记拉货要看的：这张丝印单的裁片能送到哪张车缝单、各能拉多少；上一笔登记上没有。"""
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Exists, OuterRef
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.core.api.concurrency import etag_for_instance

from .field_dispatch import held_permission
from .material_flow import lock_request
from .models import TubeOutsourcingOrder
from .part_flow_sources import input_dispatched, part_source_context
from .plan_models import SewingGroupRecord
from .plan_services import dispatch_request_stands
from .sewing_groups import sewing_group_orders, visible_group_plans
from .tube_selectors import (PICKUP_PERMISSION, saved_orders_for_permission, source_factories, source_product)


def pickup_permission(request):
    """按哪一条权限登记拉货：有发料的按发料，只有拉货的按拉货，都没有是 None。"""
    return held_permission(request, PICKUP_PERMISSION)


def can_pickup(order, request):
    """这张单上能不能登记拉货：没取消的丝印单，他办得了这张丝印，又有拉货或发料权限。和取拉货去向是同一条规矩。"""
    return bool(order.is_plan and order.status != 'CANCELLED' and order.source_snapshot.get('screen_print_pieces')
                and pickup_permission(request)
                and saved_orders_for_permission(request, CUT_PIECE_PRINTING).filter(pk=order.pk).exists())


def _offers(sewing, request, permission):
    """{丝印总单行: 现在最多能登记多少}。来源和上限同保存那一段（part_flow_services.dispatch_parts），给出去的数保存必收。"""
    try:
        product, craft = source_product(request, sewing.schedule_product_id, permission,
                                        source_kind='PROCESSOR', craft_id=sewing.craft_id)
        context = part_source_context(schedule_product=product, source_kind='PROCESSOR', zone=None, craft=craft,
                                      request=request, permission=permission)
    except (APIException, Http404):
        return {}  # 任务停了、排产改了，登记也会被拒
    parts = {row['component_identity']: row for row in context['rows']}
    factories = set(source_factories(request, craft, permission).values_list('pk', flat=True))
    sent = input_dispatched(sewing)
    needed = {}
    for line in sewing.lines.all():
        part = parts.get(str(line.component_identity))
        if (line.factory_id in factories and part and not part['blockers']
                and part['snapshot'].get('public_output_identity') == line.snapshot['public_output_identity']):
            for piece in line.snapshot.get('pieces', []):
                key = piece['component_identity']
                needed[key] = line.quantity * piece['pieces_per_part'] - sent.get(key, 0)
    return {row['processor_source']['order_line_id']: max(min(int(Decimal(row['max_quantity'])), needed[row['component_identity']]), 0)
            for row in context['inputs']
            if row.get('processor_source') and not row['blockers'] and row['component_identity'] in needed}


def _sewing_orders(product_line_ids, request, permission):
    orders = saved_orders_for_permission(request, permission).filter(
        is_plan=True, product_line_id__in=product_line_ids, craft__outsourcing_code='SEWING', source_snapshot__sewing_inputs=True,
    ).exclude(status='CANCELLED').select_related('sewing_group').prefetch_related('lines').annotate(
        has_members=Exists(TubeOutsourcingOrder.objects.filter(sewing_group_id=OuterRef('pk')))).order_by('created_at', 'pk')
    result = defaultdict(list)
    for order in orders:
        result[order.product_line_id].append(order)
    return result


def _pieces(sewing):
    return {piece['component_identity'] for line in sewing.lines.all() for piece in line.snapshot.get('pieces', [])}


def _destinations(printing, orders, request, permission):
    """一款的部位可以分几张车缝单外发：一张单一个去向，各列自己要的那几片。"""
    if len(orders) < 2:
        return [_target(printing, orders[0] if orders else None, request, permission)]
    printed = {str(line.component_identity) for line in printing.lines.all()}
    needed = [order for order in orders if _pieces(order) & printed] or orders[:1]
    targets = [_target(printing, order, request, permission) for order in needed]
    for order, target in zip(needed, targets):
        pieces = _pieces(order)
        target['lines'] = [line for line in target['lines'] if line['component_identity'] in pieces]
    return targets


def _target(printing, sewing, request, permission):
    product = printing.product_line
    row = {'plan_id': None, 'order_number': '', 'etag': '', 'merged': False,
           'task_number': product.production_task.task_number, 'product_name': product.product_name_snapshot,
           'color_name': product.color_name_snapshot, 'factory_names': [], 'available': False,
           'reason': '还没有车缝单', 'total': 0, 'lines': []}
    if sewing is None:
        return row
    offers = _offers(sewing, request, permission)
    saved = {item['component_identity']: item for item in printing.source_snapshot.get('rows', [])}
    lines = [{'component_identity': str(line.component_identity), 'print_order_line_id': str(line.pk),
              'part_name': line.snapshot.get('part_name', ''),
              'parent_name': line.snapshot.get('parent_name') or saved.get(str(line.component_identity), {}).get('parent_name', ''),
              'unit': line.snapshot.get('unit', ''), 'source_factory_id': str(line.factory_id),
              'source_factory_name': line.snapshot.get('factory_name', ''), 'pickable': offers.get(str(line.pk), 0)}
             for line in printing.lines.all()]
    total = sum(line['pickable'] for line in lines)
    if not sewing.source_snapshot.get('sewing_part_assignments', {}).get('has_external', True):
        reason = '车缝在本厂做'
    elif sewing.status == 'COMPLETED':
        reason = '车缝单已结束'
    else:
        reason = '' if total else '没有可拉的'
    return {**row, 'plan_id': str(sewing.pk), 'order_number': sewing.public_order_number, 'etag': etag_for_instance(sewing),
            'merged': bool(sewing.sewing_group_id or sewing.has_members),
            'factory_names': list(dict.fromkeys(line.snapshot.get('factory_name', '') for line in sewing.lines.all())),
            'available': not reason, 'reason': reason, 'total': total, 'lines': lines}


def pickup_targets(order, request, permission):
    """丝印单里一款产品一张车缝单一个去向，按任务单行号排；他打不开的那一款不出现。"""
    printings = list(sewing_group_orders(order).filter(pk__in=visible_group_plans(request, CUT_PIECE_PRINTING).values('pk'))
                     .select_related('product_line__production_task').prefetch_related('lines')
                     .order_by('product_line__line_number', 'pk'))
    sewing = _sewing_orders([printing.product_line_id for printing in printings], request, permission)
    return {'today': str(timezone.localdate()),
            'targets': [target for printing in printings
                        for target in _destinations(printing, sewing[printing.product_line_id], request, permission)]}


@transaction.atomic
def pickup_result(request, request_id):
    """他自己用这个编号登记的拉货在不在，作废了的算不在。合单那一笔的编号记在合单记录上。"""
    # 那一笔可能还在保存（手机等不及先断了）：和保存用同一把锁，等它办完再看；等太久返回 503，手机当作还不知道。
    for kind in ('plan-dispatch', 'sewing-group-action'):
        lock_request(kind, request_id)
    batch = TubeOutsourcingOrder.objects.filter(client_request_id=request_id, source_kind='PROCESSOR', is_plan=False,
                                                created_by_employee=request.employee).first()
    if batch:
        return dispatch_request_stands(batch)
    return SewingGroupRecord.objects.filter(client_request_id=request_id, kind='DISPATCH', voided_at__isnull=True,
                                            actor_employee=request.employee).exists()
