"""多产品委外总单中的产品计划，保留每条原计划的办理权限。"""
from django.db.models import Q

from apps.access_control.resource_scopes import filter_crafts
from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.core.api.concurrency import etag_for_instance
from .models import TubeOutsourcingOrder
from .tube_selectors import CANCEL_PERMISSION, VIEW_PERMISSION, product_color_display, saved_orders_for_permission
from .warehouse_access import warehouse_stage, warehouse_tube_orders


def sewing_group_orders(order):
    root_id = order.sewing_group_id or order.pk
    return TubeOutsourcingOrder.objects.filter(Q(pk=root_id) | Q(sewing_group_id=root_id), is_plan=True)


def lock_sewing_group_rows(order):
    from .tube_kinds import lock_source_product
    group = sewing_group_orders(order)
    for product_id, source_kind in group.order_by('product_line_id').values_list('product_line_id', 'source_kind'):
        lock_source_product(product_id, source_kind)
    return list(group.select_for_update(of=('self',)).order_by('pk'))


def visible_group_plans(request, permission=VIEW_PERMISSION):
    if permission == CUT_PIECE_PRINTING:
        return saved_orders_for_permission(request, permission)
    if warehouse_stage(request):
        return warehouse_tube_orders(request)
    return filter_crafts(saved_orders_for_permission(request, permission), request, permission)


def sewing_product_summary(order):
    line = order.product_line
    return {'id': str(order.pk), 'order_number': order.public_order_number, 'status': order.status,
        'product_line_id': str(line.pk), 'schedule_product_id': str(order.schedule_product_id) if order.schedule_product_id else None,
        'line_number': line.line_number, 'product_name': line.product_name_snapshot, 'color_name': line.color_name_snapshot,
        'product_color_display': product_color_display(line, order.bom), 'etag': etag_for_instance(order)}


def group_detail(order, request, *, permission=VIEW_PERMISSION):
    if not order.is_plan or (not order.sewing_group_id and not order.sewing_members.exists()):
        return {'sewing_group_id': None, 'sewing_products': []}
    members = sewing_group_orders(order).filter(pk__in=visible_group_plans(request, permission).values('pk')
        ).select_related('product_line', 'bom', 'sewing_group').order_by('product_line__line_number', 'pk')
    products = [sewing_product_summary(member) for member in members]
    from .sewing_group_fulfillment import grouped_record_data
    return {'sewing_group_id': str(order.sewing_group_id or order.pk), 'sewing_products': products,
        'group_records': grouped_record_data(order, allowed_plan_ids=[p['id'] for p in products])}


def group_can_cancel(order, request):
    from .sewing_assignments import internal_sewing_assignment_in_use
    from .plan_models import SewingGroupRecord
    group = sewing_group_orders(order)
    allowed = filter_crafts(saved_orders_for_permission(request, CANCEL_PERMISSION), request, CANCEL_PERMISSION)
    if group.exclude(pk__in=allowed.values('pk')).exists() or group.exclude(status='PENDING_DISPATCH').exists():
        return False
    if group.filter(dispatch_batches__isnull=False).exists() or SewingGroupRecord.objects.filter(
            order_id=order.sewing_group_id or order.pk).exists():
        return False
    return not any(internal_sewing_assignment_in_use(member) for member in group)
