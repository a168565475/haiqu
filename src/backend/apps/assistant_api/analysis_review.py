"""周月复盘。计划达成、交付批次、工序报工采用各自的分母，不将不同单位合并。"""
from collections import Counter, defaultdict

from django.db.models import Count, Q, Sum

from apps.access_control.resource_scopes import resource_ids
from apps.inventory.api.finished_receipts import record_queryset
from apps.production_tasks.dashboard import (
    TASK_STATUSES, active_plans, decimal_string, source_context, source_permissions,
)
from apps.workflow.factory_access import production_tasks
from apps.workshop_reporting.models import WorkReportLine
from apps.workshop_reporting.selectors import accessible_work_reports
from . import brief, inspection_production
from .analysis_outsourcing import outsourcing_performance
from .analysis_history import issue_review, percent, work_review
from .factory_sections import available
from .inspection_production import RECEIPT, SCHEDULE


def _plans(request, tasks, start, end, permissions, sources, warnings):
    if not permissions['schedules'] or resource_ids(request, SCHEDULE, 'WORKSHOP', include_legacy=False) is not None:
        warnings.append('排产读取范围不完整，未计算全单计划达成率。')
        return None
    with source_context(request, sources['schedules']):
        return list(active_plans(request).filter(schedule__production_task__in=tasks,
            finished_inbound_date__range=(start, end)).values_list(
                'product_line_id', 'unit_id', 'unit_name_snapshot', 'planned_quantity', 'finished_inbound_date'))


def _receipts(request, tasks, start, end, permissions, sources, warnings):
    if not permissions['receipts'] or resource_ids(request, RECEIPT, 'WORKSHOP') is not None:
        warnings.append('成品入库读取范围不完整，不能判定交期达成或实际入库量。')
        return None
    with source_context(request, sources['receipts']):
        records = record_queryset(request).filter(
            production_task_product__production_task__in=tasks, source_type='PRODUCTION_ORDER',
            status='CONFIRMED', business_date__lte=end)
        totals = brief.quantities(records.filter(business_date__gte=start), 'unit__unit_name', 'received_quantity')
        # 只为本期计划和本期交付的产品取累计业务日期。
        return records, {k: decimal_string(v) for k, v in totals.items()}


def _timeline(records, product_ids):
    history = defaultdict(list)
    rows = records.filter(production_task_product_id__in=product_ids).values(
        'production_task_product_id', 'unit_id', 'business_date').annotate(qty=Sum('received_quantity')).order_by(
            'business_date')
    for row in rows:
        history[row['production_task_product_id']].append((row['unit_id'], row['business_date'], row['qty']))
    return history


def _plan_results(plans, history, warnings):
    by_unit = defaultdict(lambda: Counter(planned=0, on_time=0, by_end=0))
    for pk, unit, name, qty, deadline in plans:
        entry = by_unit[name]
        entry['planned'] += qty
        if history is None or any(u != unit for u, _, _ in history[pk]):
            entry['unknown'] += 1
            continue
        entry['on_time'] += min(qty, sum(v for _, day, v in history[pk] if day <= deadline))
        entry['by_end'] += min(qty, sum(v for _, _, v in history[pk]))
    results = []
    for name, values in sorted(by_unit.items()):
        unknown = values['unknown']
        if unknown:
            warnings.append('部分计划缺少可比的成品入库依据，相应单位达成率留空。')
        results.append({'unit': name, 'planned': decimal_string(values['planned']),
                        'on_time': None if unknown else decimal_string(values['on_time']),
                        'by_end': None if unknown else decimal_string(values['by_end']),
                        'on_time_rate': None if unknown else percent(values['on_time'], values['planned'])})
    return results


def _delivery(task, due, number, qty, required, lines, history, end):
    # 同款按任务数量封顶。分批交货逐批对照累计目标，同一批实收不会重复计为新产量。
    if not lines or len({p.unit_id for p in lines}) != 1 or required > sum(p.quantity for p in lines):
        return None
    daily = Counter()
    for product in lines:
        remaining = product.quantity
        for unit, day, value in history[product.pk]:
            if unit != product.unit_id:
                return None
            used = min(remaining, value)
            remaining -= used
            daily[day] += used
    received, achieved = 0, None
    for day in sorted(daily):
        received += daily[day]
        if not achieved and received >= required:
            achieved = day
    return {'task_number': task.task_number, 'batch': number, 'products': [p.product_name_snapshot for p in lines],
            'due': str(due), 'unit': lines[0].unit.unit_name, 'quantity': decimal_string(qty),
            'required_to_date': decimal_string(required), 'covered_on': str(achieved) if achieved else None,
            'days_late': max(0, ((achieved or end) - due).days),
            'missing_at_end': decimal_string(max(0, required - received)), 'href': f'/production-tasks/{task.pk}'}


def production_review(request, tasks, start, end, now, permissions, sources, warnings, related):
    plans = available('复盘排产', warnings, lambda: _plans(request, tasks, start, end, permissions, sources, warnings))
    inbound = available('复盘入库', warnings, lambda: _receipts(request, tasks, start, end, permissions, sources, warnings))
    due_tasks = tasks.filter(Q(delivery_method='SINGLE', delivery_date__range=(start, end))
                             | Q(delivery_method='SPLIT', delivery_batches__delivery_date__range=(start, end))).distinct()
    targets = list(brief.delivery_targets(due_tasks, end))
    product_ids = {p.pk for *_, lines in targets for p in lines} | {p[0] for p in plans or ()}
    history = None
    if inbound is not None:
        history = available('复盘累计入库', warnings, lambda: _timeline(inbound[0], product_ids))
    result = {'current_schedule_by_unit': _plan_results(plans, history, warnings) if plans is not None else None,
              'confirmed_in_period_by_unit': inbound[1] if inbound is not None else None, 'delivery': None}
    if history is None:
        return result
    delayed, on_time, unknown, due_today = [], 0, 0, 0
    for task, due, number, qty, required, lines in targets:
        if not start <= due <= end:
            continue
        row = _delivery(task, due, number, qty, required, lines, history, end)
        if row is None:
            unknown += 1
        elif row['days_late'] or (not row['covered_on'] and end < now.date()):
            row['concurrent_signals'] = sorted(related.get(task.task_number, set()) - {'DELIVERY_GAP'})
            delayed.append(row)
        elif not row['covered_on']:
            due_today += 1
        else:
            on_time += 1
    if unknown:
        warnings.append('部分交付批次单位不一致或产品资料缺失，未计入按期率。')
    delayed.sort(key=lambda r: (-r['days_late'], r['task_number'], r['batch'] or 0))
    result['delivery'] = {'on_time': on_time, 'delayed': len(delayed), 'unknown': unknown,
                          'pending_due_today': due_today, 'on_time_rate': percent(on_time, on_time + len(delayed)),
                          'delayed_tasks': len({r['task_number'] for r in delayed}), 'longest_delays': delayed[:10]}
    return result


def workshop_review(request, tasks, start, end, permissions, warnings):
    if not permissions['reports']:
        warnings.append('缺少报工读取权限，未计算各车间报工。')
        return None
    reports = accessible_work_reports(request, permission=brief.REPORT).filter(
        product_line__production_task__in=tasks, production_date__range=(start, end))
    lines = WorkReportLine.objects.filter(report__in=reports).values(
        'report__workshop__name', 'craft_name_snapshot', 'operation_name_snapshot', 'unit_name_snapshot'
    ).annotate(quantity=Sum('quantity'), tasks=Count('report__product_line__production_task', distinct=True)).order_by(
        'report__workshop__name', '-tasks', 'craft_name_snapshot', 'operation_name_snapshot', 'unit_name_snapshot')
    groups = defaultdict(list)
    for row in lines:
        groups[row['report__workshop__name']].append({
            'craft': row['craft_name_snapshot'], 'operation': row['operation_name_snapshot'],
            'unit': row['unit_name_snapshot'], 'quantity': decimal_string(row['quantity']), 'tasks': row['tasks']})
    return [{'workshop': workshop, 'operations': rows[:10], 'operation_groups': len(rows)}
            for workshop, rows in groups.items()]


def _current_focus(request, now, warnings):
    observations, notes = inspection_production.inspect(request, now, [])
    warnings.extend(notes)
    by_task = {}
    for item in sorted(observations, key=lambda i: (i.severity != 'URGENT',
                       i.evidence.get('delivery_date', '9999-12-31'), i.task_number)):
        if not item.active:
            continue
        row = by_task.setdefault(item.task_number, {'task_number': item.task_number, 'href': item.href,
                                                   'issues': [], 'earliest_due': None})
        if item.title not in row['issues']:
            row['issues'].append(item.title)
        day = item.evidence.get('delivery_date')
        if day and (not row['earliest_due'] or day < row['earliest_due']):
            row['earliest_due'] = day
    return {'as_of': str(now.date()), 'tasks': len(by_task), 'items': list(by_task.values())[:5]}


def _priorities(production, outside, events, work):
    suggestions = []
    delivery = (production or {}).get('delivery')
    if delivery and delivery['delayed_tasks']:
        suggestions.append({'fact': f"有 {delivery['delayed_tasks']} 张任务在交期内未足量入库",
                            'task_number': delivery['longest_delays'][0]['task_number'],
                            'suggestion': '从延期最长的任务开始，请生产计划员和仓库核对各批次计划、实际完工与入库时间。'})
    if outside and outside['summary']['overdue']:
        suggestions.append({'fact': f"有 {outside['summary']['overdue']} 张外发单未按期回齐",
                            'suggestion': '请外发负责人逐单核对发货和部分回货日期，确认交接、加工及入库分别耗时。'})
    for field, subject, action in (
        ('delayed_stages', '出现工序进度预警', '请车间主任核对在制量和报工时间，再评估工序衔接。'),
        ('material_signals', '出现备料或到货预警', '请采购和仓库分别核对未到、待检、可领和已领数量。'),
    ):
        if events and events[field]:
            first = events[field][0]
            suggestions.append({'fact': f"{first['name']} 涉及 {first['tasks']} 张任务{subject}",
                                'task_numbers': first['task_numbers'], 'suggestion': action})
    if work and (work['repeated_extensions'] or work['overdue_unsubmitted_at_end']):
        suggestions.append({'fact': f"期末有 {work['overdue_unsubmitted_at_end']} 项工作逾期未提交，"
                                    f"{work['repeated_extensions']} 项在期内多次延期",
                            'suggestion': '复核重复延期的工作，逐项明确负责人、下一次反馈时间和可验收结果。'})
    return suggestions[:3]


def review(request, start, end, now, warnings):
    permissions, sources = source_permissions(request)
    if not permissions['tasks']:
        warnings.append('缺少生产任务查看权限，无法复盘。')
        return None
    tasks = production_tasks(request).filter(status__in=TASK_STATUSES)
    history = available('历史异常', warnings, lambda: issue_review(request, start, end, now, warnings))
    events, related = history if history else (None, {})
    production = available('交期复盘', warnings, lambda: production_review(
        request, tasks, start, end, now, permissions, sources, warnings, related))
    reports = available('车间报工', warnings, lambda: workshop_review(request, tasks, start, end, permissions, warnings))
    outside = available('外发履约', warnings, lambda: outsourcing_performance(request, start, end, warnings))
    if outside is not None:
        outside = {k: outside[k] for k in ('summary', 'basis', 'factories', 'factory_count')}
    work = available('工作复盘', warnings, lambda: work_review(request, start, end, now))
    focus = available('当前协调事项', warnings, lambda: _current_focus(request, now, warnings))
    return {
        'start': str(start), 'end': str(end),
        'basis': '按当前仍有效的单据和业务日期回看，未还原旧版排产。交期按单款或累计交付批次核算。'
                 '工序报工和已确认成品入库分列。同一任务的同期异常只供复核，不能认定因果。当前协调事项独立列示。',
        'production': production, 'workshop_reports': reports, 'outsourcing': outside,
        'issues': events, 'work': work, 'current_focus': focus,
        'recommendations': _priorities(production, outside, events, work),
    }
