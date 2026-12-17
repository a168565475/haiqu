"""按车间作业计划分析负荷与待核实的生产瓶颈。全部汇总在分页前完成。"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import F, Max, Q, Sum

from apps.access_control.resource_scopes import resource_ids
from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES
from apps.organizations.models import Employee
from apps.production_scheduling.selectors import schedule_plan_categories
from apps.production_tasks.dashboard import PLAN_ROUTES, decimal_string, source_context, source_permissions
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workshop_config.models import Workshop
from apps.workshop_config.selectors import active_employees
from apps.workshop_reporting.employee_assignment_selectors import _operation_data, _products
from apps.workshop_reporting.employee_assignment_services import assignment_storage_ready
from apps.workshop_reporting.models import EmployeeWorkAssignment, WorkReportLine
from apps.workshop_reporting.schedule_stage_progress import STAGE_DATES
from apps.workshop_reporting.selectors import accessible_work_reports, allowed_workshop_ids
from . import brief
from .inspection_production import RECEIPT, SCHEDULE, STAGES, _receipts


def _operations(request, tasks, day, warnings, *, plan_ids=None):
    """按原派工页的适用工项查询，整单工项沿用代表行。只取当前车间有效指派。"""
    allowed = allowed_workshop_ids(request, for_work_reports=True, permission=brief.REPORT)
    shops = Workshop.objects.filter(status='ACTIVE')
    if allowed is not None:
        shops = shops.filter(pk__in=allowed)
    if allowed is not None or resource_ids(request, SCHEDULE, 'WORKSHOP', include_legacy=False) is not None:
        warnings.append('仅分析排产与报工权限相交的车间和工序。')
    by_name = {shop.name: shop for shop in shops}
    if not assignment_storage_ready():
        warnings.append('派工资料暂不可用，无法核对工项分配。')
        return
    for category in schedule_plan_categories(request):
        shop = by_name.get(PLAN_WORKSHOP_NAMES[category])
        if not shop:
            continue
        visible = _products(request, category, shop.pk).filter(schedule__production_task__in=tasks)
        if plan_ids is not None:
            visible = visible.filter(pk__in=plan_ids)
        products = visible.in_bulk()
        if not products:
            continue
        # 复用工价方案生效期、车缝内外分工、整单代表工项及计划完成判定，不输出工价字段。
        keys = set(products)
        details, _ = _operation_data(products, category=category, workshop_id=shop.pk,
                                     active_ids=keys, selected_ids=keys, assignments=[], punch_date=day)
        roster = defaultdict(set)
        people = active_employees(Employee.objects.filter(workshop=shop))
        for plan_id, work_id, person in EmployeeWorkAssignment.objects.filter(
                schedule_product_id__in=keys, work_item__workshop_id=shop.pk, employee__in=people).values_list(
                    'schedule_product_id', 'work_item_id', 'employee_id'):
            if (plan_id, work_id) in details and details[plan_id, work_id]['status'] == 'IN_PROGRESS':
                roster[plan_id, work_id].add(person)
        yield shop.name, category, products, details, roster


def _coverage(details, roster):
    pending = [key for key, op in details.items() if op['status'] == 'IN_PROGRESS']
    employees = {person for key in pending for person in roster[key]}
    return {'operation_count': len(details), 'open_count': len(pending),
            'unassigned_count': sum(not roster[key] for key in pending), 'employee_count': len(employees)}


def _tasks(request, warnings, task_number):
    permissions, sources = source_permissions(request)
    if not all(permissions[name] for name in ('tasks', 'schedules', 'workshop', 'reports')):
        warnings.append('缺少生产任务、排产或报工查看权限，无法分析车间负荷。')
        return None, permissions, sources
    with source_context(request, sources['tasks']):
        tasks = accessible_production_tasks(request, brief.TASK).filter(
            archived_at=None, status__in=('IN_PRODUCTION', 'READY', 'PAUSED'))
        if task_number:
            tasks = tasks.filter(task_number=task_number.strip().upper())
        return tasks, permissions, sources


def assignment_coverage(request, plans, day, warnings):
    """供明日准备复用。整单工项不把首款的派工复制给其余款，无法逐款核实则留空。"""
    tasks, _, sources = _tasks(request, warnings, '')
    if tasks is None or not plans:
        return {}
    operations, assigned, unknown = defaultdict(dict), defaultdict(set), set()
    with source_context(request, sources['workshop']):
        for _, _, products, details, roster in _operations(
                request, tasks, day, warnings, plan_ids={p.pk for p in plans}):
            unknown.update(set(products) - {pk for pk, _ in details})
            for key, op in details.items():
                if op['status'] == 'UNAVAILABLE':
                    unknown.add(key[0])
                operations[key[0]][key] = op
                assigned[key].update(roster[key])
    return {pk: _coverage(rows, assigned) for pk, rows in operations.items() if pk not in unknown}


def _deliveries(request, tasks, permissions, sources, today, warnings):
    """分批的首个未覆盖批次以成品入库凭证核实，不用任务总交期代替。"""
    deadlines = {pk: (day, None) for pk, day in tasks.filter(delivery_method='SINGLE').values_list('pk', 'delivery_date')}
    split = tasks.filter(delivery_method='SPLIT').prefetch_related('products__unit')
    if not split:
        return deadlines
    if not permissions['receipts'] or resource_ids(request, RECEIPT, 'WORKSHOP') is not None:
        warnings.append('成品入库权限不足，未推断分批任务的下一交期。')
        return deadlines
    notes = set()
    with source_context(request, sources['receipts']):
        received = _receipts(request, split, today, notes)
    for task, due, batch, _, required, products in brief.delivery_targets(split, date.max):
        if len({p.unit_id for p in products}) != 1 or not all(p.pk in received for p in products):
            notes.add('部分交付批次缺少同单位的完整入库依据。')
        elif sum(received[p.pk] for p in products) < required:
            deadlines.setdefault(task.pk, (due, batch))
    warnings.extend(sorted(notes))
    return deadlines


def _report_dates(request, products, today):
    reports = accessible_work_reports(request, permission=brief.REPORT).filter(
        schedule_product_id__in=products, production_date__lte=today)
    daily = Q(report__production_date=today)
    return {row['work_item_id']: row for row in WorkReportLine.objects.filter(report__in=reports).filter(
        work_item__workshop_id=F('report__workshop_id')).order_by().values('work_item_id').annotate(
            last=Max('report__production_date'), today=Sum('quantity', filter=daily), cumulative=Sum('quantity'))}


def _signals(task, day, due, delivery, operations):
    if task.status == 'PAUSED':
        return ['暂停生产'], '先向车间主任核实暂停原因和恢复条件，再评估交期。'
    pending = [o for o in operations if o['status'] == 'IN_PROGRESS']
    signals, advice = [], []
    if pending:
        if due < day:
            signals.append('已过工序计划日，仍有待完成工项')
        elif due <= day + timedelta(days=1):
            signals.append('工序计划今天或明天到期')
        if delivery and delivery < due:
            signals.append('工序计划日晚于交期，需核对该批次所需数量')
        if any(o['stale'] for o in pending):
            signals.append('部分工项长时间没有新增报工')
        if signals:
            advice.append('请车间主任核对在制实物、已完未报量和后续工序最晚接收时间。')
        if any(not o['assigned'] for o in pending):
            signals.append('有可派工的工项尚无有效派工')
            advice.append('核实现场负责人和可用人员，再决定是否补派。')
    return signals, ''.join(advice)


def _stages(request, tasks, sources, day, warnings):
    with source_context(request, sources['workshop']):
        for shop, category, products, details, roster in _operations(request, tasks, day, warnings):
            reports = _report_dates(request, products, day)
            groups, jobs = defaultdict(list), defaultdict(dict)
            for plan in products.values():
                groups[plan.schedule.production_task_id].append(plan)
            for key, detail in details.items():
                jobs[products[key[0]].schedule.production_task_id][key] = detail
            for pk, plans in groups.items():
                yield shop, category, plans, jobs[pk], roster, reports


def _stage_row(shop, category, plans, details, roster, reports, deliveries, today):
    task = plans[0].schedule.production_task
    delivery, batch = deliveries.get(task.pk, (None, None))
    operations = []
    unknown = bool({p.pk for p in plans} - {pk for pk, _ in details})
    for key, op in details.items():
        if op['status'] == 'UNAVAILABLE' or op['required_quantity'] is None:
            unknown = True
            continue
        report = reports.get(key[1], {})
        last = report.get('last')
        reported = Decimal(op['reported_quantity'])
        if reported != report.get('cumulative', 0):
            # 派工页累计与可见、截至今日的报工范围不一致时，不能归给当前计划。
            unknown = True
            continue
        required = Decimal(op['required_quantity'])
        operations.append({
            'plan_id': str(key[0]), 'operation': op['operation_name'], 'status': op['status'], 'unit': op['unit'],
            'required': decimal_string(required), 'reported': decimal_string(reported),
            'today': decimal_string(report.get('today') or 0),
            'remaining': None if op['status'] == 'COMPLETED' and reported < required else decimal_string(max(required - reported, 0)),
            'assigned': len(roster[key]),
            'last_report_date': last.isoformat() if last else None,
            'stale': bool(last and op['status'] == 'IN_PROGRESS'
                          and (today - last).days >= settings.FACTORY_INSPECTION_STALE_DAYS),
        })
    operations.sort(key=lambda row: (row['status'] != 'IN_PROGRESS', row['assigned'] > 0,
                                    not row['stale'], row['operation']))
    pending = {pk for (pk, _), op in details.items() if op['status'] != 'COMPLETED'}
    due = min(getattr(p, STAGE_DATES[category]) for p in plans if not pending or p.pk in pending)
    signals, advice = _signals(task, today, due, delivery, operations)
    if signals:
        priority = 'URGENT' if due <= today or (delivery and delivery <= today) else 'IMPORTANT'
    else:
        priority = 'VERIFY' if unknown else 'NORMAL'
    if unknown:
        signals.append('工序依据不完整')
        advice += '请核实有效工项、应做数量与报工范围，缺少依据的工项暂不认定落后。'
    return {'task_number': task.task_number, 'task_status': task.get_status_display(),
            'workshop': shop, 'stage': STAGES[category], 'stage_due': due.isoformat(),
            'delivery_date': delivery.isoformat() if delivery else None, 'batch': batch,
            'products': [{'name': p.product_line.product_name_snapshot, 'quantity': p.planned_quantity,
                          'unit': p.unit_name_snapshot, 'plan_id': str(p.pk)} for p in sorted(plans, key=lambda p: p.line_number)],
            'progress_incomplete': unknown, **_coverage(details, roster),
            'operations': operations, 'signals': signals, 'suggestion': advice,
            'priority': priority,
            'href': f'/workshop/plans/{PLAN_ROUTES[category]}?schedule_product_id={plans[0].pk}'}


def _counts(rows):
    return {'risk_count': sum(row['priority'] in ('URGENT', 'IMPORTANT') for row in rows),
            'verify_count': sum(row['priority'] == 'VERIFY' for row in rows)}


def _analyze(request, now, warnings, *, task_number, page, risks_only):
    day = now.date()
    tasks, permissions, sources = _tasks(request, warnings, task_number)
    if tasks is None:
        return None
    deliveries = _deliveries(request, tasks, permissions, sources, day, warnings)
    rows = [_stage_row(*args, deliveries, day) for args in _stages(request, tasks, sources, day, warnings)]
    if any(row['progress_incomplete'] for row in rows):
        warnings.append('部分计划缺少可核实的逐款工项，已标记待核。整单报工只列代表工项。')
    if risks_only:
        rows = [row for row in rows if row['signals']]
    priority = {'URGENT': 0, 'IMPORTANT': 1, 'VERIFY': 2, 'NORMAL': 3}
    rows.sort(key=lambda r: (priority[r['priority']], r['stage_due'], r['delivery_date'] or '9999-12-31',
                             r['task_number'], r['workshop'], r['stage']))
    shops = defaultdict(list)
    for row in rows:
        shops[row['workshop']].append(row)
    summary = []
    for name, items in sorted(shops.items()):
        # 同一款在同车间的裁剪和车缝共用一份排产量。报工次数、成品数量不能相加。
        plans = {p['plan_id']: p for item in items for p in item['products']}
        quantities = Counter()
        for plan in plans.values():
            quantities[plan['unit']] += plan['quantity']
        summary.append({'workshop': name, 'task_count': len({item['task_number'] for item in items}),
                        'stage_count': len(items), 'planned_by_unit': dict(quantities),
                        **_counts(items),
                        'incomplete_progress_count': sum(item['progress_incomplete'] for item in items),
                        'open_operations': sum(item['open_count'] for item in items),
                        'unassigned_operations': sum(item['unassigned_count'] for item in items)})
    start = (page - 1) * 20
    return {'date': day.isoformat(), 'total': len(rows), **_counts(rows), 'workshops': summary,
            'task_count': len({row['task_number'] for row in rows}),
            'basis': '按任务和车间工序统计。VERIFY 仅待核实，不计入风险。排产量按车间内产品去重，报工按工项单列。派工人数不表示到岗或可用产能。',
            'items': rows[start:start + 20], 'page': page, 'more': len(rows) > start + 20}


def workshop_load(request, now, warnings, *, task_number='', page=1):
    return _analyze(request, now, warnings, task_number=task_number, page=page, risks_only=False)


def bottlenecks(request, now, warnings, *, task_number='', page=1):
    return _analyze(request, now, warnings, task_number=task_number, page=page, risks_only=True)
