"""按厂长可见的生产任务、排产、报工和成品入库事实巡检。"""
from collections import defaultdict
from datetime import date, timedelta

from django.conf import settings
from django.db.models import Max, Q, Sum

from apps.access_control.resource_scopes import resource_ids
from apps.inventory.api.finished_receipts import record_queryset
from apps.outsourcing.sewing_assignments import sewing_part_scopes
from apps.production_scheduling.selectors import accessible_production_schedules, schedules_with_context
from apps.production_tasks.dashboard import decimal_string, source_context, source_permissions
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workshop_reporting.models import WorkshopPlanExecution
from apps.workshop_reporting.schedule_stage_progress import STAGE_DATES, _internal_reporting_metrics
from apps.workshop_reporting.selectors import accessible_work_reports, allowed_workshop_ids
from . import brief
from .inspection_types import Observation

SCHEDULE = 'production_scheduling.view_productionschedule'
RECEIPT = 'inventory.view_finishedgoodsreceipt'
STAGES = {'METAL': '金工', 'CUTTING': '裁剪', 'SEWING': '车缝', 'ASSEMBLY': '装配'}


def _receipts(request, tasks, today, warnings):
    counts = defaultdict(dict)
    records = record_queryset(request).filter(
        source_type='PRODUCTION_ORDER', status='CONFIRMED', business_date__lte=today,
        production_task_product__production_task__in=tasks,
    ).order_by().values('production_task_product_id', 'unit_id').annotate(total=Sum('received_quantity'))
    for row in records:
        counts[row['production_task_product_id']][row['unit_id']] = row['total']
    result = {}
    for task in tasks:
        for product in task.products.all():
            units = counts[product.pk]
            if set(units) - {product.unit_id}:
                warnings.add('部分成品入库单位与任务不一致，未据此判断交付缺口。')
                continue
            result[product.pk] = min(product.quantity, units.get(product.unit_id, 0))
    return result


def _report_progress(request, plans, today, warnings):
    """金工、裁剪、车缝沿用排产列表逐工项封顶；装配取独立完工标志，不能拿入库量反推报工。"""
    crafts = {p.pk: p.active_crafts for p in plans}
    metrics = _internal_reporting_metrics(plans, crafts, today)
    sewing = [pk for pk, links in crafts.items() if any(c.plan_category == 'SEWING' for c in links)]
    assignments = sewing_part_scopes(sewing) if sewing else {}
    execution = {(plan_id, craft_id): status for plan_id, craft_id, status in
                 WorkshopPlanExecution.objects.filter(schedule_product_id__in=crafts).values_list(
                     'schedule_product_id', 'craft_id', 'status')}
    reports = accessible_work_reports(request, permission=brief.REPORT).filter(
        schedule_product_id__in=crafts, production_date__lte=today,
    ).order_by().values('schedule_product_id', 'scheme__scope_craft_id').annotate(day=Max('production_date'))
    latest = {(r['schedule_product_id'], r['scheme__scope_craft_id']): r['day'] for r in reports}
    states = defaultdict(dict)
    for plan in plans:
        if not plan.planned_quantity == plan.product_line.quantity == plan.source_quantity_snapshot:
            warnings.add('部分排产数量与任务不一致，未用整款报工推断该批工序进度。')
            continue
        for stage in STAGES:
            ids = [(plan.pk, c.craft_id) for c in plan.active_crafts
                   if c.craft_type_snapshot == 'INTERNAL' and c.plan_category == stage]
            if not ids:
                continue
            if stage == 'SEWING' and assignments.get(plan.pk) is not None:
                if assignments[plan.pk]:
                    warnings.add('车缝已按部位分工，未用整款报工量判断本厂进度。')
                continue
            if stage == 'ASSEMBLY':
                if not all(k in execution for k in ids):
                    warnings.add('部分装配工序尚无完整执行记录，未推断其完工状态。')
                    continue
                complete = all(execution[k] == 'COMPLETED' for k in ids)
            else:
                metric = metrics[stage][plan.pk]
                if metric['status'] != 'READY' or not metric['required']:
                    warnings.add('部分工序缺少完整报工基数，未推断其进度。')
                    continue
                complete = metric['completed'] >= metric['required']
            last = max((latest[k] for k in ids if k in latest), default=None)
            states[plan.product_line_id][stage] = (complete, last)
    return states


def _stage_checks(task, plan, stages, received, today, emit):
    target = plan.product_line_id
    for stage, (complete, last) in stages.items():
        deadline = getattr(plan, STAGE_DATES[stage])
        info = {'product': plan.product_line.product_name_snapshot, 'stage': STAGES[stage],
                'planned_date': str(deadline), 'last_report_date': str(last) if last else None,
                'reported_complete': complete, 'schedule_product_id': str(plan.pk)}
        overdue = deadline < today
        stale = last is not None and (today - last).days >= settings.FACTORY_INSPECTION_STALE_DAYS
        if complete or task.status == 'IN_PRODUCTION':
            active = not complete and (stale or overdue)
            reason = '工序计划已过，报工未完成' if overdue else '工序长时间没有新报工'
            emit('STAGE_DELAY', f'{target}:{stage}', STAGES[stage] + (reason if active else '工序进度已更新'),
                 'IMPORTANT' if overdue else 'NORMAL', info, active)
        if stage == 'ASSEMBLY' and complete and received is not None:
            gap = plan.planned_quantity - received
            if gap <= 0 or deadline < today:
                emit('INBOUND_PENDING', str(target), '装配已报完，超过计划日期仍未足量入库' if gap else '装配已足量入库', 'IMPORTANT',
                     {**info, 'missing': decimal_string(max(gap, 0)), 'unit': plan.unit_name_snapshot}, gap > 0)


def inspect(request, now, previous):
    permissions, sources = source_permissions(request)
    if not permissions['tasks']:
        return [], ['无生产任务读取权限，未核实交期和生产进度。']
    today = now.date()
    horizon = today + timedelta(days=settings.ASSISTANT_DELIVERY_RISK_DAYS)
    tracked = {(item.rule, item.key): item for item in previous}
    warnings, rows = set(), []
    # 已完成任务只复核原事项。状态标为完成不能代替确认入库凭证。
    with source_context(request, sources['tasks']):
        tasks = accessible_production_tasks(request, brief.TASK).filter(archived_at=None).filter(
            Q(status__in=['PENDING_VALIDATION', 'READY', 'IN_PRODUCTION', 'PAUSED']) |
            Q(status__in=['COMPLETED', 'CANCELLED'], task_number__in={item.task_number for item in previous})
        ).prefetch_related('products__unit').order_by('task_number')
        if not tasks:
            return [], []

    received, plans, progress = {}, None, {}
    if permissions['receipts'] and resource_ids(request, RECEIPT, 'WORKSHOP') is None:
        with source_context(request, sources['receipts']):
            received = _receipts(request, tasks, today, warnings)
    else:
        warnings.add('成品入库读取范围不完整，未判定交付及入库缺口。')
    if permissions['schedules'] and resource_ids(request, SCHEDULE, 'WORKSHOP') is None:
        with source_context(request, sources['schedules']):
            schedules = accessible_production_schedules(request).filter(record_status='ACTIVE', production_task__in=tasks)
            plans = {p.product_line_id: p for s in schedules_with_context(schedules, request) for p in s.active_products}
        if permissions['reports'] and allowed_workshop_ids(request, for_work_reports=True, permission=brief.REPORT) is None:
            if plans:
                progress = _report_progress(request, list(plans.values()), today, warnings)
        else:
            warnings.add('报工读取范围不完整，未推断工序进度和停滞。')
    else:
        warnings.add('排产读取范围不完整，未判定排产缺口和工序进度。')

    targets = defaultdict(list)
    for task, due, number, _, required, products in brief.delivery_targets(tasks, date.max):
        targets[task.pk].append((due, number, required, products))

    for task in tasks:
        key = str(task.pk)
        if task.status == 'CANCELLED':
            for item in previous:
                if item.evidence.get('task_id') == key:
                    rows.append(Observation(item.rule, item.key, '生产任务已取消', 'NORMAL',
                                            {'task_id': key, 'status': task.status}, task.task_number,
                                            f'/production-tasks/{key}', active=False))
            continue

        def emit(rule, subject, title, severity, info, active):
            if (rule, subject) in tracked or (active and task.status != 'COMPLETED'):
                rows.append(Observation(rule, subject, title, severity, {'task_id': key, **info},
                                        task.task_number, f'/production-tasks/{key}', active=active))

        products = list(task.products.all())
        missing = task.delivery_method == 'SPLIT' and not targets[task.pk]
        emit('MISSING_BATCH', key, '分批交货缺少交付批次' if missing else '已核实交付方式与批次', 'IMPORTANT',
             {'delivery_method': task.delivery_method, 'batches': len(targets[task.pk])},
             missing)
        if task.planned_start_date or task.status in ('IN_PRODUCTION', 'PAUSED', 'COMPLETED'):
            late = task.status in ('PENDING_VALIDATION', 'READY') and task.planned_start_date <= today
            emit('START_DELAY', key, '已到计划开工日，任务还未开工' if late else '已复核开工状态和计划日期', 'URGENT',
                 {'planned_start': str(task.planned_start_date) if task.planned_start_date else None,
                  'status': task.status}, late)
        if plans is not None:
            count = sum(p.pk in plans for p in products)
            emit('UNSCHEDULED', key, '已确认有效排产' if count else '生产任务没有有效排产', 'IMPORTANT',
                 {'status': task.status, 'scheduled_products': count}, not count)
            for product in products:
                if product.pk in plans:
                    _stage_checks(task, plans[product.pk], progress.get(product.pk, {}),
                                  received.get(product.pk), today, emit)

        for due, number, required, lines in targets[task.pk]:
            # 批次编辑会重建明细，使用业务批次号，单次交货按款分别核算。
            subject = f'{key}:batch:{number}' if number else f'{key}:product:{lines[0].pk}'
            prior = tracked.get(('DELIVERY_GAP', subject))
            if due > horizon and not prior:
                continue
            if len({p.unit_id for p in lines}) != 1:
                warnings.add('部分交付批次缺少同单位产品数量，无法核对入库和排产。')
                continue
            if not all(p.pk in received for p in lines):
                continue
            done = sum(received[p.pk] for p in lines)
            planned = None
            if plans is not None:
                if any(p.pk in plans and plans[p.pk].unit_id != p.unit_id for p in lines):
                    warnings.add('部分排产与任务单位不一致，未计算交期覆盖量。')
                else:
                    planned = sum(min(p.quantity, plans[p.pk].planned_quantity) for p in lines
                                  if p.pk in plans and plans[p.pk].finished_inbound_date <= due)
            # 交付批次没有款色分摊，整款工序进度只用于单次交货或要求已覆盖整单的最后一批。
            unfinished = {}
            if due == today + timedelta(days=1) and required == sum(p.quantity for p in lines):
                unfinished = {str(p.pk): sorted(STAGES[stage] for stage, (complete, _) in
                              progress.get(p.pk, {}).items() if not complete) for p in lines}
                unfinished = {pk: steps for pk, steps in unfinished.items() if steps}
            if done >= required:
                title, active = '已足量入库', False
            elif due <= today:
                title, active = ('交期已过' if due < today else '今日到期') + '，成品未足量入库', True
            elif unfinished:
                title, active = '明日交付，关键工序报工未完成', True
            elif planned is None:
                continue
            elif planned < required:
                title, active = '截至交期的排产量不足', True
            else:
                if prior:
                    finished = {str(p.pk): {STAGES[k] for k, (done_stage, _) in progress.get(p.pk, {}).items()
                                            if done_stage} for p in lines}
                    if any(not set(stages).issubset(finished.get(pk, set())) for pk, stages
                           in prior.evidence.get('unfinished_by_product', {}).items()):
                        warnings.add('原预警涉及的工序尚无完成依据，未用排产覆盖代替完工核实。')
                        continue
                title, active = '排产已覆盖交付量', False
            emit('DELIVERY_GAP', subject, title, 'URGENT' if due <= today else 'IMPORTANT',
                 {'batch': number, 'delivery_date': str(due), 'unit': lines[0].unit.unit_name,
                  'products': [p.product_name_snapshot for p in lines],
                  'required_to_date': decimal_string(required), 'received': decimal_string(done),
                  'missing': decimal_string(max(required - done, 0)),
                  'planned_by_due': decimal_string(planned) if planned is not None else None,
                  'unfinished_stages': sorted({s for stages in unfinished.values() for s in stages}),
                  'unfinished_by_product': unfinished}, active)
    return rows, sorted(warnings)
