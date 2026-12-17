"""从统一外发单与工作安排核实进展，业务状态仍由原模块维护。"""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Min, Q
from django.utils.dateparse import parse_datetime

from apps.access_control.resource_scopes import resource_ids
from apps.outsourcing.unified_selectors import unified_order_rows, unified_order_sources
from apps.production_scheduling.selectors import accessible_production_schedules
from apps.production_tasks.dashboard import source_context, source_permissions
from apps.workflow.factory_access import manager_work
from apps.workflow.factory_selectors import OPEN, local_time, work_state
from apps.workflow.models import TaskEvent
from .inspection_types import Observation


def _delays(work_ids):
    delays = Counter()
    assigned = {}
    for event in TaskEvent.objects.filter(business_task_id__in=work_ids, event_type__in=('update', 'return')).order_by(
            'occurred_at', 'id').only('business_task_id', 'occurred_at', 'before_data', 'after_data'):
        before, after = event.before_data, event.after_data
        if before.get('assignee_id') != after.get('assignee_id'):
            assigned[event.business_task_id] = event.occurred_at
        if before.get('due_at') and after.get('due_at') and parse_datetime(after['due_at']) > parse_datetime(before['due_at']):
            delays[event.business_task_id] += 1
    return delays, assigned


def inspect_work(request, now, previous):
    old = [issue.key for issue in previous]
    works = list(manager_work(request).filter(Q(task__status__in=OPEN) | Q(pk__in=old)).select_related(
        'task__assignee_employee', 'production_task'))
    delays, assigned = _delays([work.pk for work in works])
    observations = []
    for work in works:
        task, status = work.task, work_state(work)
        overdue = status in OPEN and task.due_at and task.due_at <= now
        waiting = status == 'PENDING' and assigned.get(work.pk, task.created_at) <= now - timedelta(
            hours=settings.FACTORY_INSPECTION_ACK_HOURS)
        repeated = status in OPEN and delays[work.pk] >= 2
        title = ('工作到期仍未提交结果' if overdue else '工作受阻待协调' if status == 'BLOCKED'
                 else '工作已多次延期' if repeated else '工作超时未接单' if waiting else '工作跟进状态已更新')
        evidence = {'work_id': str(work.pk), 'number': task.task_number, 'status': status,
                    'assignee': task.assignee_employee.display_name, 'due_at': local_time(task.due_at),
                    'delays': delays[work.pk], 'unaccepted': waiting}
        observations.append(Observation(
            'WORK_PROGRESS', str(work.pk), title, 'URGENT' if overdue else 'IMPORTANT', evidence,
            work.production_task.task_number if work.production_task_id else '', 'factory_work_detail',
            bool(overdue or waiting or repeated or status == 'BLOCKED')))
    return observations, []


def original_and_tube(sources, warnings, *, schedule=False):
    """统一列表旧版多返回返工单，排产明细还会返回金工权限上下文。"""
    if len(sources) == 2:
        return sources
    if schedule:
        originals, _, tubes, _ = sources
    else:
        originals, _, tubes = sources
    warnings.append('本次外发分析只核对普通原单和管材单，未纳入金工返工及仅有金工交接权限的单据。')
    return originals.filter(unified_access='REGULAR'), tubes


def _external_rows(request, sources, permissions, previous, warnings):
    old = defaultdict(list)
    for issue in previous:
        kind, pk = issue.key.split(':')
        old[kind].append(pk)
    candidates, dispatched, limits = [], {}, {}
    with source_context(request, sources['outsourcing']):
        originals, tubes = original_and_tube(unified_order_sources(request, {}), warnings)
        for kind, source in (('ORIGINAL', originals), ('TUBE', tubes)):
            active = Q(status__in=['PROCESSING', 'PARTIAL_RETURN'])
            if kind == 'TUBE':
                # 车缝合单的代表款可能先完成，列表以整组的可见成员判定是否仍在加工。
                processing = unified_order_sources(request, {'status': 'PROCESSING'})[-1]
                active |= Q(pk__in=processing.values('pk'))
            rows = source.filter(active | Q(pk__in=old[kind]))
            candidates.extend(rows.values('id', 'record_type', 'unified_source', 'unified_access').order_by().distinct())
            if kind == 'ORIGINAL':
                dates = rows.values_list('pk', 'dispatch_record__dispatch_date')
            else:
                dates = rows.values('pk').annotate(first=Min('dispatch_batches__actions__actual_dispatch_date',
                    filter=Q(dispatch_batches__actions__kind='DISPATCH',
                             dispatch_batches__status__in=['PROCESSING', 'COMPLETED'])),
                    direct=Min('actions__actual_dispatch_date', filter=Q(actions__kind='DISPATCH')))
                dates = [(d['pk'], d['first'] or d['direct']) for d in dates]
            dispatched.update({f'{kind}:{pk}': date for pk, date in dates if date})
        rows = unified_order_rows(request, candidates, {})
    if permissions['schedules'] and rows:
        with source_context(request, sources['schedules']):
            schedules = accessible_production_schedules(request).filter(record_status='ACTIVE')
            # 只按该外发单实际关联的排产产品核对，不用同一任务的其他产品推算。
            for kind, source, prefix in (('TUBE', tubes, 'schedule_product__'),
                                         ('ORIGINAL', originals, 'products__schedule_product__')):
                ids = [r['id'] for r in rows if r['record_type'] == kind and not r.get('sewing_products')]
                matches = source.filter(pk__in=ids, **{prefix+'schedule__in': schedules, prefix+'removed_at': None})
                for pk, limit in matches.values('pk').annotate(limit=Min(prefix+'finished_inbound_date')).values_list(
                        'pk', 'limit'):
                    limits[f'{kind}:{pk}'] = limit
    return rows, dispatched, limits


def _return_observation(row, now, sent, limit, late_counts):
    today = now.date()
    due = row['delivery_date']
    outside = row['status'] in ('PROCESSING', 'PARTIAL_RETURN')
    overdue = (today - due).days if due else None
    partial = row['status'] == 'PARTIAL_RETURN' or any(
        Decimal(q['quantity']) > 0 for q in row['returned_quantities'])
    stalled = bool(sent and not partial and (today - sent).days >= settings.FACTORY_INSPECTION_STALE_DAYS)
    conflict = bool(limit and (today >= limit or (due and due > limit)))
    factories = sorted(set(filter(None, row['factory_names'])))
    reasons = []
    if outside:
        if overdue is not None and overdue >= 0:
            reasons.append('外发超期未回齐' if overdue else '外发今日应回未齐')
        if conflict:
            reasons.append('回货与成品入库计划冲突')
        if partial:
            reasons.append('外发部分回货')
        if stalled:
            reasons.append('发货后长时间无回货记录')
    evidence = {'number': row['order_number'], 'status': row['status_display'], 'factories': factories,
                'craft': row['craft']['name'], 'reasons': reasons, 'due': str(due) if due else None,
                'overdue_days': max(0, overdue or 0) if outside else 0,
                'finished_inbound_date': str(limit) if limit else None,
                'first_dispatch': str(sent) if sent else None, 'dispatched': row['dispatched_quantities'],
                'returned': row['returned_quantities'],
                'multiple_overdue': {name: late_counts[name] for name in factories if late_counts[name] > 1}}
    # 管材按 BOM 部位分别计算，不用一个部位多回的数量抵扣另一个部位。
    summary = row.get('plan_summary') or {}
    if summary:
        evidence['receipt_percent'] = summary['receipt_progress']
        evidence['quantities_by_unit'] = [
            {k: item[k] for k in ('unit', 'bom_quantity', 'received_quantity', 'transferred_quantity') if k in item}
            for item in summary['quantity_totals']]
    severity = ('URGENT' if (overdue or 0) > 0 or (limit and limit <= today)
                else 'IMPORTANT' if conflict or stalled or overdue == 0 else 'NORMAL')
    return Observation('OUTSIDE_RETURN', row['record_type'] + ':' + row['id'],
                       reasons[0] if reasons else '外发状态已核实', severity, evidence,
                       row['production_task_number'], '/workshop/outsourcing', bool(reasons))


def inspect_outsourcing(request, now, previous):
    permissions, sources = source_permissions(request)
    if not permissions['outsourcing']:
        return [], ['外发巡检缺少外发查看权限。']
    if resource_ids(request, 'production_scheduling.view_productionschedule', 'WORKSHOP') is not None:
        permissions['schedules'] = False
    warnings = [] if permissions['schedules'] else ['排产读取范围不完整，未检查外发与成品入库计划冲突。']
    rows, dispatched, limits = _external_rows(request, sources, permissions, previous, warnings)
    old = {issue.key for issue in previous}
    # 只统计能确认归属到一家工厂的超期单，混合委外不归责到某一家。
    counts = Counter(row['factory_names'][0] for row in rows
                     if row['status'] in ('PROCESSING', 'PARTIAL_RETURN') and row['delivery_date']
                     and row['delivery_date'] < now.date() and len(row['factory_names']) == 1)
    results = []
    for row in rows:
        key = row['record_type'] + ':' + row['id']
        if row['status'] not in ('PROCESSING', 'PARTIAL_RETURN', 'COMPLETED', 'CANCELLED'):
            continue
        if row['status'] == 'COMPLETED':
            plan = row.get('plan_summary')
            if plan:
                verified = plan['receipt_progress'] is not None and plan['receipt_progress'] >= 100
            elif row['record_type'] == 'TUBE':
                verified = row.get('receipt_state') == 'RECORDED'
            else:
                verified = bool(row['returned_quantities'])
            if not verified or any(Decimal(q['quantity']) > 0 for q in row.get('shortage_quantities', ())):
                warnings.append('部分外发已结单，但回货凭证不足或有短收，保留原异常。')
                continue
        item = _return_observation(row, now, dispatched.get(key), limits.get(key), counts)
        if not item.active and row['status'] in ('PROCESSING', 'PARTIAL_RETURN'):
            if key in old:
                warnings.append('部分在外订单的预计日期或排产依据发生变化，未确认收齐，保留原异常。')
            continue
        results.append(item)
    return results, list(dict.fromkeys(warnings))
