from collections import defaultdict
from datetime import time, timedelta
from decimal import Decimal
import logging

from django.conf import settings
from django.contrib.postgres.aggregates import ArrayAgg
from django.db import DatabaseError, transaction
from django.db.models import F, Min, OuterRef, Subquery, Sum
from rest_framework.exceptions import APIException
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import resource_ids
from apps.attendance import selectors as attendance
from apps.inventory.api.finished_receipts import record_queryset
from apps.material_issues.models import OrderMaterialRequirement
from apps.material_issues.requirements import build_requirement_specs
from apps.material_issues.material_flow import pipe_specs
from apps.material_issues.catalog_requirements import catalog_requirement_specs
from apps.outsourcing.unified_selectors import unified_order_rows, unified_order_sources
from apps.procurement.models import PurchaseScope
from apps.procurement.tracking_permissions import VIEW_PERMISSION, accessible_tracking_task_ids, accessible_packaging_tracking_task_ids
from apps.procurement.purchase_scope import PACKAGING_PERMISSION
from apps.procurement.tracking_selectors import arrival_rows
from apps.production_scheduling.selectors import accessible_production_schedules, schedules_with_context
from apps.production_tasks.dashboard import LIMIT, active_plans, source_context, source_permissions
from apps.production_tasks.selectors import accessible_production_tasks
from apps.samples.selectors import accessible_sample_requests
from apps.workshop_reporting.models import WageSchemeEvent, WorkReportLine
from apps.workshop_reporting.selectors import accessible_wage_schemes, accessible_work_reports, allowed_workshop_ids
from apps.workshop_reporting.punch_reports import confirmable_workshops, visible_pending, TASK_ID, TASK_NUMBER

logger = logging.getLogger(__name__)
TASK = 'production_tasks.view_productiontask'
REPORT = 'workshop_reporting.view_workreport'


def quantities(query, unit, quantity):
    return {row[unit]: row['total'] for row in query.order_by().values(unit).annotate(total=Sum(quantity))}


def delivery_targets(tasks, end):
    for task in tasks.select_related('planner', 'customer_account').prefetch_related('products__unit', 'delivery_batches'):
        products = list(task.products.all())
        if task.delivery_method == 'SINGLE':
            if task.delivery_date <= end:
                for product in products:
                    yield task, task.delivery_date, None, product.quantity, product.quantity, [product]
            continue
        cumulative = Decimal(0)
        for batch in sorted(task.delivery_batches.all(), key=lambda b: (b.delivery_date, b.line_number)):
            if batch.delivery_date > end:
                break
            cumulative += batch.quantity
            yield task, batch.delivery_date, batch.line_number, batch.quantity, cumulative, products


def task_summary(request, today, permissions, sources, *, days=None, with_bottlenecks=False):
    tomorrow = today + timedelta(days=1)
    with source_context(request, sources['tasks']):
        visible_tasks = accessible_production_tasks(request, TASK).filter(archived_at=None)
        tasks = visible_tasks.exclude(status__in=['COMPLETED', 'CANCELLED'])
    plans = None
    planned = finished = None
    if permissions['schedules']:
        with source_context(request, sources['schedules']):
            visible_plans = active_plans(request).filter(schedule__production_task__in=visible_tasks)
            scope = resource_ids(request, 'production_scheduling.view_productionschedule', 'WORKSHOP', include_legacy=False)
            if scope is not None:
                schedules = accessible_production_schedules(request).filter(record_status='ACTIVE', production_task__in=visible_tasks)
                product_ids = [product.pk for schedule in schedules_with_context(schedules, request)
                               for product in schedule.active_products]
                visible_plans = visible_plans.filter(pk__in=product_ids)
            plans = visible_plans.filter(schedule__production_task__in=tasks)
            planned = quantities(visible_plans.filter(finished_inbound_date=today), 'unit_name_snapshot', 'planned_quantity')
    receipts = None
    if permissions['receipts']:
        with source_context(request, sources['receipts']):
            receipts = record_queryset(request).filter(source_type='PRODUCTION_ORDER', status='CONFIRMED',
                production_task_product__production_task__in=visible_tasks)
            finished = quantities(receipts.filter(business_date=today), 'unit__unit_name', 'received_quantity')
    overview = {'in_production': tasks.filter(status='IN_PRODUCTION').count(),
        'planned_by_unit': planned, 'completed_by_unit': finished, 'completion_percent_by_unit': None}
    if planned is not None and finished is not None:
        overview['completion_percent_by_unit'] = {u: round(100 * finished.get(u, 0) / q, 1) for u, q in planned.items() if q}
    end = today + timedelta(days=settings.ASSISTANT_DELIVERY_RISK_DAYS if days is None else days)
    risks, overdue, due_today, tomorrow_due = [], set(), set(), set()
    counts = {}
    if receipts is not None:
        for row in receipts.filter(production_task_product__production_task__in=tasks, business_date__lte=today).order_by().values(
                'production_task_product_id', 'unit__unit_name').annotate(total=Sum('received_quantity')):
            counts[(row['production_task_product_id'], row['unit__unit_name'])] = row['total']
    schedules = defaultdict(list)
    if plans is not None:
        for pk, day, quantity, unit in plans.values_list('product_line_id', 'finished_inbound_date', 'planned_quantity', 'unit_name_snapshot'):
            schedules[(pk, unit)].append((day, quantity))
    notes = set()
    for task, due, number, quantity, required, products in delivery_targets(tasks, end):
        if due == today:
            due_today.add(task.pk)
        if due == tomorrow:
            tomorrow_due.add(task.task_number)
        units = {p.unit.unit_name for p in products}
        if len(units) != 1 or receipts is None:
            notes.add('部分交期缺少同单位成品入库数据或读取权限，无法判断落后数量。')
            continue
        unit = units.pop()
        done = sum(min(p.quantity, counts.get((p.pk, unit), 0)) for p in products)
        if done >= required:
            continue
        if due < today:
            overdue.add(task.pk)
        scheduled = sum(min(p.quantity, sum(q for day, q in schedules[(p.pk, unit)] if day <= due)) for p in products)
        reason = '交期已到，完工数不足' if due <= today else (
            '可见排产无法覆盖交付量' if plans is not None and scheduled < required else '')
        if reason:
            item = {'task_number': task.task_number, 'task_id': str(task.pk), 'batch': number, 'delivery_date': due,
                'completed': done, 'required_to_date': required, 'batch_quantity': quantity, 'unit': unit,
                'stage': task.get_status_display(), 'reason': reason,
                'planner': task.planner.display_name if task.planner_id else None, 'products': [
                    {'id': str(p.pk), 'name': p.product_name_snapshot, 'color': p.color_name_snapshot} for p in products],
                'href': f'/production-tasks/{task.pk}'}
            if settings.ASSISTANT_SHOW_CUSTOMER_NAME and task.customer_account_id:
                item['customer_name'] = task.customer_account.short_name or task.customer_account.account_name
            if with_bottlenecks:
                item['bottlenecks'] = []
                if plans is not None and scheduled < required:
                    item['bottlenecks'].append({'stage': '排产', 'missing': required - scheduled,
                                                'unit': unit, 'basis': '截至交期的可见排产量不足'})
                if due <= today:
                    item['bottlenecks'].append({'stage': '成品入库', 'missing': required - done,
                                                'unit': unit, 'basis': '截至今日的已确认成品入库量不足'})
            risks.append(item)
    risks.sort(key=lambda row: (row['delivery_date'], row['task_number'], row['batch'] or 0))
    overview['due_today'] = len(due_today)
    overview['overdue_tasks'] = len(overdue) if receipts is not None and not notes else None
    if tasks.filter(delivery_method='SPLIT', delivery_batches__isnull=True).exists():
        notes.add('部分分批交货任务缺少批次，未计入到期和风险数字。')
    return overview, risks, {'due_tasks': sorted(tomorrow_due), 'starting_tasks': list(tasks.filter(
        planned_start_date=tomorrow).order_by('task_number').values_list('task_number', flat=True))}, sorted(notes)


def material_shortages(request, source, notes, expected_by_line, *, limit=LIMIT):
    code = 'material_issues.view_materialissue'
    if not has_permission(request, code) or resource_ids(request, code, 'WORKSHOP') is not None:
        raise PermissionDenied('整单缺料汇总需要整单领料数据范围。')
    with source_context(request, source):
        tasks = accessible_production_tasks(request, TASK).filter(archived_at=None).exclude(status__in=['CANCELLED', 'COMPLETED'])
    issued = dict(OrderMaterialRequirement.objects.filter(production_task__in=tasks).values_list(
        'pk', F('internal_issued_quantity') + F('outsourcing_issued_quantity')))
    gaps = []
    for task in tasks.order_by('delivery_date', 'task_number', 'pk').prefetch_related('products'):
        _, ordinary, blockers, _ = build_requirement_specs(task.pk)
        needs = [(r['id'], r['raw_material'].material_name, r['unit'].unit_name, r['required_quantity'],
                  [c['bom_line'].pk for c in r['contributions']]) for r in ordinary]
        for product in task.products.all():
            pipes, errors = pipe_specs(task.pk, product.pk)
            catalog, catalog_errors = catalog_requirement_specs(task.pk, product.pk)
            blockers.extend(errors + catalog_errors)
            needs.extend((r['id'], r['raw_material'].material_name, r['unit'].unit_name, r['snapshot']['allowance_pieces'], [r['line'].pk]) for r in pipes)
            needs.extend((r['id'], r['selected']['name'], r['unit'].unit_name, r['quantity'], [r['line'].pk]) for r in catalog)
        if blockers:
            notes.append(f'{task.task_number}：部分物料缺少已确认的 BOM 或换算依据，缺口只含可核算行。')
        for key, name, unit, required, bom_lines in needs:
            gap = Decimal(required) - issued.get(key, 0)
            if gap > 0:
                gaps.append({'task_number': task.task_number, 'task_id': str(task.pk), 'material': name, 'quantity': gap, 'unit': unit,
                             'requirement_id': str(key), 'expected_arrival_dates': sorted({
                                 day for pk in bom_lines for day in expected_by_line.get((str(task.pk), str(pk)), [])}) or None})
    return {'total_lines': len(gaps), 'affected_tasks': len({r['task_number'] for r in gaps}),
            'items': gaps[:limit], 'truncated': limit is not None and len(gaps) > limit}


def arrivals(request, today, expected_by_line):
    result = {'today': [], 'tomorrow': [], 'pending_quality': [], 'quality_exceptions': []}
    accessible = False
    for scope, permission, selector in [(PurchaseScope.STANDARD, VIEW_PERMISSION, accessible_tracking_task_ids),
            (PurchaseScope.PACKAGING, PACKAGING_PERMISSION, accessible_packaging_tracking_task_ids)]:
        if not has_permission(request, permission):
            continue
        accessible = True
        ids = list(selector(request))
        if not ids:
            continue
        for row in arrival_rows(task_ids=ids, today=today, purchase_scope=scope):
            item = {k: row[k] for k in ('task_number', 'material_name', 'unit', 'delivery_date', 'unreceived_quantity', 'pending_quality_quantity')}
            if Decimal(row['pending_quality_quantity'] or '0') > 0:
                result['pending_quality'].append(item)
            if row['return_pending'] or Decimal(row['return_quantity'] or '0') > 0:
                result['quality_exceptions'].append(item)
            if Decimal(row['unreceived_quantity'] or '0') > 0:
                if row['source_reliable'] and row['delivery_date'] and row['source_bom_line_id']:
                    expected_by_line[(row['production_task_id'], row['source_bom_line_id'])].add(row['delivery_date'])
                for key, day in [('today', today), ('tomorrow', today + timedelta(days=1))]:
                    if row['delivery_date'] == day.isoformat():
                        result[key].append(item)
    if not accessible:
        raise PermissionDenied()
    return result


def outsourced(request, today, *, classify=False):
    result = {'outside': 0, 'overdue': 0, 'due_today': 0, 'partial': 0}
    candidates = []
    due_groups = {}
    for index, orders in enumerate(unified_order_sources(request, {})):
        orders = orders.filter(status__in=['PROCESSING', 'PARTIAL_RETURN'])
        if index == 2:
            orders = orders.filter(plan__isnull=True)
        candidates.extend(orders.values('id', 'updated_at', 'record_type', 'unified_source', 'unified_access').distinct())
        result['outside'] += orders.distinct().count()
        result['partial'] += orders.filter(status='PARTIAL_RETURN').distinct().count()
        if index == 1:
            continue
        if index == 0:
            orders = orders.filter(unified_access='REGULAR')
        field = 'delivery_date' if index == 0 else 'expected_return_date'
        for group, lookup in [('overdue', field+'__lt'), ('due_today', field)]:
            matches = orders.filter(**{lookup: today})
            if classify:
                ids = {(kind, str(pk)) for kind, pk in matches.values_list('record_type', 'pk')}
                due_groups.update(dict.fromkeys(ids, group))
                result[group] += len(ids)
            else:
                result[group] += matches.distinct().count()
    factories, crafts = defaultdict(int), defaultdict(int)
    result['orders'] = []
    for row in unified_order_rows(request, candidates, {}):
        for name in set(row['factory_names']):
            factories[name] += 1
        crafts[row['craft']['name']] += 1
        result['orders'].append({'number': row['order_number'], 'task_number': row['production_task_number'],
            'id': str(row['id']), 'record_type': row['record_type'], 'is_plan': row.get('is_plan', False),
            'status': row['status_display'], 'due': row['delivery_date'], 'factories': row['factory_names'],
            'craft': row['craft']['name'], 'color': row['product'].get('color_name') if row['product_count'] == 1 else None,
            'dispatched': row['dispatched_quantities'], 'returned': row['returned_quantities']})
        if classify:
            result['orders'][-1]['due_group'] = due_groups.get((row['record_type'], str(row['id'])))
    return {**result, 'by_factory': dict(factories), 'by_craft': dict(crafts)}


def workforce(request, today, permissions, notes, *, include_people=False):
    data = {}
    reported = None
    allowed = allowed_workshop_ids(request, for_work_reports=True, permission=REPORT)
    if permissions['reports']:
        reports = accessible_work_reports(request, permission=REPORT).filter(production_date=today)
        lines = WorkReportLine.objects.filter(report__in=reports)
        reported = {str(current or legacy) for current, legacy in lines.values_list('workshop_employee_id', 'legacy_employee_id') if current or legacy}
        data.update(report_count=reports.count(), quantities=list(lines.order_by().values(
            'report__workshop__name', 'operation_name_snapshot', 'unit_name_snapshot').annotate(quantity=Sum('quantity'))))
    else:
        notes.append('人员与报工：缺少报工读取权限。')
    if not has_permission(request, 'attendance.view_attendance'):
        notes.append('人员与报工：缺少考勤读取权限。')
        return data
    month = today.strftime('%Y-%m')
    corp_id, period = attendance.period_for(month)
    data.update(present=None, late=None, absent=None, present_without_report=None, reported_with_zero_punches=None)
    if include_people:
        data['present_employees'] = None
    if not period or not period.active_run_id:
        notes.append('人员与报工：本月尚无已同步的考勤快照。')
        return data
    from apps.wecom.models import WeComBinding
    bindings = WeComBinding.objects.filter(corp_id=corp_id, employee__status='ACTIVE',
        employee__archived_at=None, employee__workshop__isnull=False)
    if allowed is not None:
        bindings = bindings.filter(employee__workshop_id__in=allowed)
    staff = {user_id.casefold(): (str(pk), name) for user_id, pk, name in
            bindings.values_list('user_id', 'employee_id', 'employee__display_name')}
    names = dict(staff.values())
    size = period.active_run.records.filter(kind='daily', date=today).count()
    response = attendance.rows('daily', {'month': month, 'date': today, 'page': 1, 'page_size': size + 1})
    present, late, absent, zero = set(), set(), set(), set()
    for row in response['data']:
        employee = staff.get(row['user_id'].casefold())
        if employee is None:
            continue
        pk = employee[0]
        if row['checkin_count']:
            present.add(pk)
        elif row['checkin_count'] == 0:
            zero.add(pk)
        codes = {item['type'] for item in row['exceptions'] or [] if item['count'] is None or item['count'] > 0}
        if 1 in codes:
            late.add(pk)
        if 4 in codes:
            absent.add(pk)
    data.update(present=len(present), late=len(late), absent=len(absent),
        present_without_report=sorted(names[pk] for pk in present - reported) if reported is not None else None,
        reported_with_zero_punches=sorted(names[pk] for pk in (zero - present) & reported) if reported is not None else None)
    if include_people and response['data']:
        data['present_employees'] = [{'id': pk, 'name': names[pk]} for pk in sorted(present, key=lambda pk: (names[pk], pk))]
    cutoff = settings.ASSISTANT_BRIEF_TIMES['unreported_after']
    if cutoff:
        data['report_cutoff_reached'] = timezone.localtime().time() >= time.fromisoformat(cutoff)
    if not response['data']:
        notes.append('人员与报工：快照中没有今日考勤记录。')
        data.update(present=None, late=None, absent=None, present_without_report=None, reported_with_zero_punches=None)
    return data


def action_items(request):
    result = []
    if has_permission(request, 'samples.review_sample_application'):
        samples = accessible_sample_requests(request, 'review_sample_application').filter(archived_at=None, status='DIRECTOR_REVIEW')
        result.extend({'kind': '样品确认', 'id': str(s.pk), 'number': s.request_number, 'waiting_since': s.updated_at,
                       'href': f'/samples/{s.pk}/director-review'} for s in samples)
    code = 'workshop_reporting.approve_wagescheme'
    if has_permission(request, code):
        submissions = WageSchemeEvent.objects.filter(scheme_id=OuterRef('pk'), action='SUBMITTED').order_by('-scheme_revision','-created_at','-id')
        schemes = accessible_wage_schemes(request, permission=code).filter(status='PENDING_APPROVAL').annotate(
            submitter=Subquery(submissions.values('actor_employee_id')[:1])).exclude(submitter=request.employee.pk)
        result.extend({'kind': '工价审批', 'id': str(s.pk), 'number': s.scheme_number, 'waiting_since': s.updated_at,
                       'href': f'/workshop/wage-schemes/{s.pk}'} for s in schemes)
    if has_permission(request, REPORT) and has_permission(request, 'workshop_reporting.add_workreport'):
        pending = visible_pending(request).filter(confirmed_at=None)
        allowed = confirmable_workshops(request)
        if allowed is not None:
            pending = pending.filter(scheme_line__scheme__workshop_id__in=allowed)
        groups = pending.order_by().values(TASK_ID, TASK_NUMBER, 'work_date').annotate(
            since=Min('created_at'), row_ids=ArrayAgg('pk', order_by='pk'))
        result.extend({'kind': '报工确认', 'number': r[TASK_NUMBER], 'work_date': r['work_date'],
                       'task_id': str(r[TASK_ID]), 'row_ids': [str(pk) for pk in r['row_ids']],
                       'waiting_since': r['since']} for r in groups)
    return sorted(result, key=lambda row: row['waiting_since'])


def daily_brief(request):
    today = timezone.localdate()
    permissions, sources = source_permissions(request)
    data = {'reminder_policy': {**settings.ASSISTANT_BRIEF_TIMES, 'delivery_risk_days': settings.ASSISTANT_DELIVERY_RISK_DAYS}}
    notes, links = [], {}
    def block(name, permitted, build, link=None):
        data[name] = None
        if not permitted:
            notes.append(name + '：当前员工无来源权限。')
            return None
        try:
            with transaction.atomic():
                data[name] = build()
        except (DatabaseError, APIException) as exc:
            logger.warning('section=%s error=%s', name, type(exc).__name__)
            notes.append(name + '：来源数据或权限暂不可用。')
        if link and data[name] is not None:
            links[name] = link
        return data[name]

    summary = block('overview', permissions['tasks'], lambda: task_summary(request, today, permissions, sources), '/production-tasks')
    data['delivery_risks'] = data['tomorrow'] = None
    if summary:
        data['overview'], data['delivery_risks'], data['tomorrow'], warnings = summary
        notes.extend(warnings)
    expected_by_line = defaultdict(set)
    incoming = block('arrivals', True, lambda: arrivals(request, today, expected_by_line))
    block('material_shortages', permissions['tasks'], lambda: material_shortages(request, sources['tasks'], notes,
          expected_by_line if incoming is not None else {}), '/workshop/material-issues')
    if incoming is not None and data['tomorrow'] is None:
        data['tomorrow'] = {'due_tasks': None, 'starting_tasks': None}
    if data['tomorrow'] is not None:
        data['tomorrow']['arrivals'] = incoming['tomorrow'] if incoming else None
    with source_context(request, sources['outsourcing']):
        block('outsourcing', permissions['outsourcing'], lambda: outsourced(request, today), '/workshop/outsourcing')
    block('workforce', True, lambda: workforce(request, today, permissions, notes))
    actions = block('action_items', any(has_permission(request, p) for p in (
        'samples.review_sample_application', 'workshop_reporting.approve_wagescheme', 'workshop_reporting.add_workreport')),
        lambda: action_items(request))
    if data['overview'] is not None:
        data['overview']['pending_action_count'] = len(actions) if actions is not None else None
    notes.append('待办统计可办理的样品确认、工价审批与报工确认。退料和排产确认尚无统一待办来源。')
    return data, notes, links
