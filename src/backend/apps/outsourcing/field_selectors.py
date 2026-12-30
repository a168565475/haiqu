"""手机上给车缝单登记发料、回货前要看的：每种裁片能发多少，每个部位还差多少、入哪个仓。

业务规则都是保存那一步的，这里只是先算一遍给人看：给出去的可发数，保存必收。
"""
from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import _first_message

from .material_flow import lock_request
from .models import TubeOutsourcingOrder, TubePlanReceipt
from .part_flow_sources import CutPieceReads, inputs_dispatched, part_source_context
from .plan_models import SewingGroupRecord
from .plan_selectors import plan_quantities, receipt_zones
from .plan_services import dispatch_request_stands
from .sewing_group_fulfillment import is_sewing_group
from .sewing_groups import sewing_group_orders
from .tube_selectors import (RETURN_PERMISSION, require_saved_order_access, saved_orders_for_permission, source_factories,
                             source_products)
from .unified_selectors import IN_HOUSE


DEFAULT_WAREHOUSE = '成品布面仓'  # 电脑端回货默认的仓：frontend-next/src/utils/tubeOutsourcing.ts


def sewing_order(order_id, request, permission):
    """拿裁片做车缝的总单，他用这条权限管得到的。"""
    order = get_object_or_404(TubeOutsourcingOrder, pk=order_id, is_plan=True, source_snapshot__sewing_inputs=True)
    require_saved_order_access(request, order, permission)
    return order


def _plans(order, request, permission, only):
    """要登记的那几款：合单是整单各色（only 只要这一色）。取消了的、全在本厂做的不算。"""
    plans = TubeOutsourcingOrder.objects.filter(pk=order.pk) if only else sewing_group_orders(order)
    return list(plans.filter(pk__in=saved_orders_for_permission(request, permission).values('pk'))
                .exclude(status='CANCELLED').exclude(source_snapshot__contains=IN_HOUSE)
                .select_related('product_line').prefetch_related('lines').order_by('product_line__line_number', 'pk'))


def _head(plan):
    product = plan.product_line
    return {'plan_id': str(plan.pk), 'order_id': str(plan.pk), 'etag': etag_for_instance(plan),
            'product_name': product.product_name_snapshot, 'color_name': product.color_name_snapshot}


def _mismatch(line, piece, part, row, factories):
    """保存那一步会因为什么不收（dispatch_parts 里的那几条）；都对得上是空。"""
    if line.factory_id not in factories:
        return '加工厂已停用，或不再做这道工艺。'
    if (not part or part['blockers'] or not row or row['blockers']
            or part['snapshot'].get('public_output_identity') != line.snapshot['public_output_identity']
            or row['input_identity'] != piece['input_identity']):
        return 'BOM 改过，和这张单对不上，请在电脑上核对。'
    return ''


def _cut_inputs(plan, source, factories, sent, reads, request, permission):
    parts, rows, stopped = {}, {}, ''
    if isinstance(source, APIException):
        stopped = _first_message(source.detail)
    else:
        product, craft = source
        context = part_source_context(schedule_product=product, source_kind='CUTTING', zone=None, craft=craft,
                                      request=request, permission=permission, reads=reads)
        parts = {row['component_identity']: row for row in context['rows']}
        rows = {row['component_identity']: row for row in context['inputs']}
        stopped = '；'.join(context['blockers'])
    printed = reads.printed(plan.product_line_id)
    result = []
    for line in plan.lines.all():
        for piece in line.snapshot.get('pieces', []):
            key = piece['component_identity']
            if key in printed:  # 走丝印单的登记拉货
                continue
            row = rows.get(key)
            blocker = stopped or _mismatch(line, piece, parts.get(str(line.component_identity)), row, factories)
            target, dispatched = line.quantity * piece['pieces_per_part'], sent.get(key, 0)
            result.append({'component_identity': key, 'name': piece['part_name'], 'parent_name': piece['parent_name'],
                'unit': piece['unit'], 'target_quantity': target, 'dispatched_quantity': dispatched,
                'max_quantity': 0 if blocker else max(min(int(Decimal(row['max_quantity'])), target - dispatched), 0),
                'blocker': blocker})
    return result


def cut_dispatch_targets(order, request, permission, *, only=False):
    plans = _plans(order, request, permission, only)
    sources = source_products(request, [plan.schedule_product_id for plan in plans], permission,
                              source_kind='CUTTING', craft_id=order.craft_id)
    factories = set(source_factories(request, order.craft, permission).values_list('pk', flat=True))
    sent = inputs_dispatched([plan.pk for plan in plans])
    reads = CutPieceReads([plan.product_line_id for plan in plans])
    return {'today': str(timezone.localdate()), 'group': is_sewing_group(order),
            'factory_names': list(dict.fromkeys(line.snapshot['factory_name'] for plan in plans for line in plan.lines.all())),
            'products': [{**_head(plan), 'inputs': _cut_inputs(plan, sources[plan.schedule_product_id], factories, sent[plan.pk],
                                                               reads, request, permission)} for plan in plans]}


def _receipt_places():
    warehouses = {}
    for zone in receipt_zones():
        warehouse = warehouses.setdefault(zone.warehouse_id, {
            'id': str(zone.warehouse_id), 'name': zone.warehouse.warehouse_name, 'zones': []})
        warehouse['zones'].append({'id': str(zone.pk), 'name': zone.zone_name})
    rows = list(warehouses.values())
    default = next((row for row in rows if row['name'] == DEFAULT_WAREHOUSE), rows[0] if rows else None)
    return {'warehouses': rows, 'default_warehouse_id': default and default['id'],
            'default_zone_id': default['zones'][0]['id'] if default and len(default['zones']) == 1 else None}


def receipt_targets(order, request, *, only=False):
    plans = _plans(order, request, RETURN_PERMISSION, only)
    quantities = plan_quantities(plans)

    def lines(plan):
        for line in plan.lines.all():
            received = int(quantities[str(plan.pk)]['lines'][str(line.pk)]['received_quantity'])
            yield {'order_line_id': str(line.pk), 'name': line.snapshot['part_name'], 'factory_name': line.snapshot['factory_name'],
                   'unit': line.snapshot['unit'], 'plan_quantity': line.quantity, 'received_quantity': received,
                   'remaining_quantity': max(line.quantity - received, 0)}
    return {'today': str(timezone.localdate()), 'group': is_sewing_group(order), **_receipt_places(),
            'products': [{**_head(plan), 'lines': list(lines(plan))} for plan in plans]}


@transaction.atomic
def request_result(request, request_id, kind):
    """他自己用这个编号登记的发料（dispatch）、回货（receipt）在不在、在哪张单上；作废了的算不在。"""
    # 那一笔可能还在保存（手机等不及先断了）：和保存用同一把锁，等它办完再看；等太久返回 503，手机当作还不知道。
    for lock in (f'plan-{kind}', 'sewing-group-action'):
        lock_request(lock, request_id)
    if kind == 'dispatch':
        batch = TubeOutsourcingOrder.objects.filter(client_request_id=request_id, plan__isnull=False,
                                                    created_by_employee=request.employee).first()
        order_id = batch.plan_id if batch and dispatch_request_stands(batch) else None
    else:
        order_id = TubePlanReceipt.objects.filter(client_request_id=request_id, voided_at__isnull=True,
                                                  actor_employee=request.employee).values_list('order_id', flat=True).first()
    if not order_id:  # 合单那一笔的编号记在合单记录上
        order_id = SewingGroupRecord.objects.filter(client_request_id=request_id, kind=kind.upper(), voided_at__isnull=True,
                                                    actor_employee=request.employee).values_list('order_id', flat=True).first()
    return {'registered': bool(order_id), 'order_id': str(order_id or '')}
