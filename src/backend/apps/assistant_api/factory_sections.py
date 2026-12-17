from collections import defaultdict
import logging

from django.conf import settings
from django.db import DatabaseError, transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.inventory.api.finished_receipts import record_queryset
from apps.material_issues.models import MetalProcessingExternalOrderStatus, MetalProcessingOriginalHandoff
from apps.material_issues.processing_selectors import processing_lines
from apps.outsourcing.models import OutsourcingOrderStatus
from apps.outsourcing.unified_selectors import TUBE_STATUS_LABELS, unified_order_sources
from apps.production_scheduling.selectors import accessible_production_schedules, schedules_with_context
from apps.production_tasks.dashboard import plan_metrics, quantity_progress, source_context, source_permissions
from apps.production_tasks.selectors import accessible_production_tasks
from . import brief
from .follow_up import can_review, item_list

logger = logging.getLogger(__name__)


def available(name, warnings, read):
    try:
        with transaction.atomic():
            return read()
    except PermissionDenied:
        warnings.append(f'{name}：当前员工无相应来源权限。')
    except DatabaseError as exc:
        logger.warning('section=%s error=%s', name, type(exc).__name__)
        warnings.append(f'{name}：来源暂不可用。')
    return None


def external_order_states(request, product_ids):
    states = defaultdict(list)
    originals, reworks, tubes = unified_order_sources(request, {})
    regular = originals.filter(unified_access='REGULAR', products__schedule_product__product_line_id__in=product_ids)
    handoffs = MetalProcessingOriginalHandoff.objects.filter(original_order__in=originals.filter(unified_access='METAL'),
        source__issue_line__in=processing_lines(request), source__issue_line__issue__product_line_id__in=product_ids)
    groups = [
        (regular.values_list('products__schedule_product__product_line_id', 'craft_id', 'pk', 'order_number', 'status'), dict(OutsourcingOrderStatus.choices)),
        (handoffs.values_list('source__issue_line__issue__product_line_id', 'original_order__craft_id',
                              'original_order__pk', 'original_order__order_number', 'original_order__status'), dict(OutsourcingOrderStatus.choices)),
        (reworks.filter(source__issue_line__issue__product_line_id__in=product_ids).values_list(
            'source__issue_line__issue__product_line_id', 'craft_id', 'pk', 'order_number', 'status'), dict(MetalProcessingExternalOrderStatus.choices)),
        (tubes.filter(product_line_id__in=product_ids, plan__isnull=True).values_list(
            'product_line_id', 'craft_id', 'pk', 'order_number', 'status'), TUBE_STATUS_LABELS),
    ]
    for rows, labels in groups:
        for product, craft, pk, number, status in rows.order_by().distinct():
            states[product, craft].append({'id': str(pk), 'number': number, 'status': labels.get(status, status)})
    for orders in states.values():
        orders.sort(key=lambda order: order['number'])
    return states


def task_rows(request, sources, permissions, today, *, pk=None, task_number=None):
    single = pk is not None or task_number is not None
    with source_context(request, sources['tasks']):
        tasks = accessible_production_tasks(request, brief.TASK).filter(archived_at=None).select_related(
            'customer_account').prefetch_related('products__unit').order_by('delivery_date', 'task_number', 'pk')
        if single:
            lookup = {'pk': pk} if pk is not None else {'task_number': task_number.strip().upper()}
            tasks = [get_object_or_404(tasks.prefetch_related('delivery_batches'), **lookup)]
        else:
            tasks = list(tasks.filter(status='IN_PRODUCTION'))
    ids = [t.pk for t in tasks]
    plans = defaultdict(list)
    metrics = {}
    external = {}
    if permissions['schedules']:
        with source_context(request, sources['schedules']):
            schedules = accessible_production_schedules(request).filter(record_status='ACTIVE', production_task_id__in=ids)
            for schedule in schedules_with_context(schedules, request):
                for product in schedule.active_products:
                    product.dashboard_crafts = [link for link in product.active_crafts if link.craft_type_snapshot == 'INTERNAL']
                    plans[product.product_line_id].append(product)
        with source_context(request, sources['receipts']):
            metrics = plan_metrics(request, [p for group in plans.values() for p in group], permissions, today)
        external_products = [product_id for product_id, group in plans.items()
                             if any(len(plan.active_crafts) > len(plan.dashboard_crafts) for plan in group)]
        if permissions['outsourcing'] and external_products:
            with source_context(request, sources['outsourcing']):
                external = external_order_states(request, external_products)
    output = defaultdict(dict)
    if permissions['receipts']:
        with source_context(request, sources['receipts']):
            receipts = record_queryset(request).filter(source_type='PRODUCTION_ORDER', status='CONFIRMED',
                production_task_product__production_task_id__in=ids, business_date=today)
            for line_id, unit, quantity in receipts.order_by().values_list(
                    'production_task_product_id', 'unit__unit_name').annotate(total=Sum('received_quantity')):
                output[line_id][unit] = quantity
    rows = []
    for task in tasks:
        row = {'id': str(task.pk), 'task_number': task.task_number, 'status': task.get_status_display(),
               'delivery_date': task.delivery_date, 'href': f'/production-tasks/{task.pk}', 'products': []}
        if settings.ASSISTANT_SHOW_CUSTOMER_NAME and task.customer_account_id:
            row['customer_name'] = task.customer_account.short_name or task.customer_account.account_name
        if single:
            row.update(delivery_method=task.delivery_method, planned_start_date=task.planned_start_date,
                       planned_end_date=task.planned_end_date, batches=[{'number': b.line_number,
                       'due': b.delivery_date, 'quantity': b.quantity} for b in task.delivery_batches.all()])
        for line in task.products.all():
            steps = []
            for plan in plans[line.pk]:
                for craft in plan.active_crafts:
                    step = {'craft': craft.craft_name_snapshot, 'category': craft.plan_category, 'type': craft.craft_type_snapshot,
                            'craft_id': str(craft.craft_id), 'schedule_id': str(plan.schedule_id), 'schedule_product_id': str(plan.pk)}
                    if craft.craft_type_snapshot == 'INTERNAL':
                        step.update(metrics[(plan.pk, craft.craft_id)])
                    else:
                        orders = external.get((line.pk, craft.craft_id), []) if permissions['outsourcing'] else None
                        step['orders'] = orders
                        label = ('、'.join(dict.fromkeys(o['status'] for o in orders)) if orders
                                 else ('暂无可见关联外发单' if orders is not None else '无外发读取权限'))
                        step['progress'] = {'state': 'READY' if orders else ('UNKNOWN' if orders is not None else 'FORBIDDEN'),
                                            'percent': None, 'label': label}
                    steps.append(step)
            row['products'].append({'id': str(line.pk), 'name': line.product_name_snapshot, 'color': line.color_name_snapshot,
                'quantity': line.quantity, 'unit': line.unit.unit_name,
                'today_output_by_unit': output[line.pk] if permissions['receipts'] else None,
                'operations': steps if permissions['schedules'] else None})
        rows.append(row)
    return rows[0] if single else rows


def read_section(request, name, params, pk=None):
    today = timezone.localdate()
    permissions, sources = source_permissions(request)
    notes, links = [], {}
    if name == 'action-items':
        data, notes = item_list(request, remind_only=params.get('remind_only', False))
    elif name in ('overview', 'delivery-risks'):
        if not permissions['tasks']:
            raise PermissionDenied('需要生产任务读取权限。')
        summary = available('生产总览与交期', notes, lambda: brief.task_summary(request, today, permissions, sources,
                            days=params.get('days'), with_bottlenecks=name == 'delivery-risks'))
        data = None
        if summary:
            overview, risks, _, warnings = summary
            notes.extend(warnings)
            if name == 'overview':
                pending = available('待处理', notes, lambda: item_list(request))
                if pending:
                    notes.extend(pending[1])
                data = {**overview, 'delivery_risk_tasks': len({r['task_number'] for r in risks}) if permissions['receipts'] else None,
                        'pending_action_count': pending[0]['count'] if pending and can_review(request) else None}
                links['risks'] = 'factory_delivery_risks'
                links['actions'] = 'factory_action_items'
            else:
                for row in risks:
                    row['overdue_days'] = max((today - row['delivery_date']).days, 0)
                    row['progress'] = quantity_progress(row['required_to_date'], row['completed'])
                data = {'items': risks if permissions['receipts'] else None,
                        'days': params.get('days', settings.ASSISTANT_DELIVERY_RISK_DAYS)}
        if not permissions['receipts']:
            notes.append('缺少成品入库读取权限，无法判定完工数量和交期风险。')
    elif name in ('production-progress', 'task-detail'):
        if not permissions['tasks']:
            raise PermissionDenied('需要生产任务读取权限。')
        for flag, title in [('schedules', '排产'), ('receipts', '成品入库'), ('reports', '报工')]:
            if not permissions[flag]:
                notes.append(f'缺少{title}读取权限，相应的进度或产量未知。')
        data = task_rows(request, sources, permissions, today, pk=pk, task_number=params.get('task_number'))
    elif name == 'material-shortages':
        dates = defaultdict(set)
        incoming = available('采购到料', notes, lambda: brief.arrivals(request, today, dates))
        gaps = available('整单缺料', notes, lambda: brief.material_shortages(
            request, sources['tasks'], notes, dates, limit=None)) if permissions['tasks'] else None
        if not permissions['tasks']:
            notes.append('缺少生产任务读取权限，整单缺料未知。')
        data = {'shortages': gaps, 'arriving_today': incoming['today'] if incoming is not None else None,
                'arriving_tomorrow': incoming['tomorrow'] if incoming is not None else None}
    elif name == 'outsourcing-status':
        if not permissions['outsourcing']:
            raise PermissionDenied('需要外发读取权限。')
        with source_context(request, sources['outsourcing']):
            data = available('外发', notes, lambda: brief.outsourced(request, today, classify=True))
    elif name == 'workforce-today':
        if not permissions['reports'] and not has_permission(request, 'attendance.view_attendance'):
            raise PermissionDenied('需要考勤或报工读取权限。')
        data = available('人员与报工', notes, lambda: brief.workforce(request, today, permissions, notes, include_people=True))
    else:
        raise ValueError('未注册的厂长看板接口')
    return data, notes, links
