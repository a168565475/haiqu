"""明日开工准备。只回读现有凭证，不触发巡检、确认或发料。"""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import resource_ids
from apps.production_scheduling.detail_related import (
    OUTSOURCING_PERMISSION, _regular_records, _sources_for_tasks, _tube_records,
)
from apps.production_scheduling.selectors import accessible_production_schedules, schedules_with_context
from apps.production_tasks.dashboard import source_context, source_permissions
from apps.production_tasks.material_tracking import BOM_PERMISSION, latest_boms
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workflow.factory_access import is_manager, manager_work, production_tasks
from apps.workflow.factory_selectors import local_time, work_state
from apps.workshop_reporting.schedule_outsourcing_status import outsourcing_record_status
from apps.workshop_reporting.schedule_stage_progress import STAGE_DATES
from apps.workshop_reporting.selectors import allowed_workshop_ids
from . import brief, inspection, inspection_materials as materials
from .analysis_workshops import _deliveries, assignment_coverage
from .factory_sections import available
from .inspection_external import original_and_tube
from .inspection_production import SCHEDULE, STAGES, _report_progress

STATES = ('NEEDS_ACTION', 'VERIFY', 'READY')


def _boms(request, products, warnings):
    if not has_permission(request, BOM_PERMISSION):
        warnings.append('没有 BOM 读取权限，未核实各款最新版本。')
        return {}
    # 与 accessible_boms 相同的任务范围。只有明确可见的款才可以判定无 BOM。
    allowed = {p.production_task_id for p in products}
    if not request.user.has_perm('boms.view_all_bom'):
        allowed = set(accessible_production_tasks(request, BOM_PERMISSION).filter(
            pk__in=allowed).values_list('pk', flat=True))
    result = {p.pk: {'status': 'MISSING'} for p in products if p.production_task_id in allowed}
    for bom in latest_boms(result.keys()).only('product_line_id', 'version_number', 'status'):
        result[bom.product_line_id] = {'status': bom.status, 'version': bom.version_number}
    return result


def _schedules(request, tasks, source):
    with source_context(request, source):
        schedules = accessible_production_schedules(request).filter(record_status='ACTIVE', production_task__in=tasks)
        return {p.product_line_id: p for s in schedules_with_context(schedules, request) for p in s.active_products}


def _outside(request, tasks, plans, today, source, warnings):
    rows = defaultdict(lambda: defaultdict(list))
    product_ids = list(plans)
    plan_ids = [p.pk for p in plans.values()]
    with source_context(request, source):
        originals, tubes = original_and_tube(
            _sources_for_tasks(request, tasks, product_ids), warnings, schedule=True)
        # 重排后，旧排产的历史回货不能直接证明新排产已经备妥。
        originals = originals.filter(products__schedule_product_id__in=plan_ids)
        tubes = tubes.filter(schedule_product_id__in=plan_ids)
        for orders, records in ((originals, _regular_records), (tubes, _tube_records)):
            orders = orders.exclude(status='CANCELLED')
            crafts = {str(pk): craft for pk, craft in orders.values_list('pk', 'craft_id')}
            for product_id, record in records(orders, product_ids):
                state = outsourcing_record_status(record, today)
                rows[product_id][crafts[record['order_id']]].append({k: state[k] for k in (
                    'order_number', 'part_name', 'quantity_unit', 'remaining_quantity', 'expected_return_date', 'state')})
    return rows


def _short(row):
    return any(Decimal(row.get(key, 0)) > 0 for key in ('stock_shortfall', 'shared_stock_shortfall'))


def _supply(request, upcoming, tasks, today, warnings):
    notes, rows = set(), defaultdict(list)
    # 先算明日全部可见任务的共用库存，查单时也不能让各单重复占用同一批可领数。
    for item in materials._unissued(request, upcoming, today, [], notes):
        fields = ('material_name', 'unit', 'required_quantity', 'issued_quantity', 'unissued_quantity',
                  'pending_issue_quantity', 'max_issue_quantity', 'stock_shortfall', 'shared_stock_shortfall')
        rows[item.task_number].append({k: item.evidence[k] for k in fields if k in item.evidence})
    warnings.extend(sorted(notes))
    if not has_permission(request, materials.ISSUE_PERMISSION) or resource_ids(
            request, materials.ISSUE_PERMISSION, 'WORKSHOP') is not None:
        return {}
    result = {}
    for task in tasks:
        if task.status not in materials.ELIGIBLE_TASK_STATUSES:
            continue
        gaps = rows[task.task_number]
        if not gaps:
            # 空异常也可能是没有任何可计算行，必须回到原始需求逐行核实领料。
            lines, blockers = materials._requirements(task, materials.public_issues_enabled())
            if lines and not blockers and all(Decimal(r['required_quantity']) <= Decimal(
                    r['internal_issued_quantity']) + Decimal(r['outsourcing_issued_quantity']) for r in lines):
                result[task.pk] = {'state': 'ISSUED', 'unissued_lines': 0, 'items': []}
            continue
        gaps.sort(key=lambda row: (not _short(row), row['material_name']))
        result[task.pk] = {'state': 'SHORT' if _short(gaps[0]) else 'UNISSUED',
                           'unissued_lines': len(gaps), 'items': gaps[:5]}
    return result


def _arrivals(request, tasks, today, warnings):
    rows = defaultdict(list)
    visible, incomplete = set(), set()
    numbers = {str(t.pk) for t in tasks}
    scopes = ((materials.PurchaseScope.STANDARD, materials.VIEW_PERMISSION, materials.accessible_tracking_task_ids),
              (materials.PurchaseScope.PACKAGING, materials.PACKAGING_PERMISSION,
               materials.accessible_packaging_tracking_task_ids))
    for scope, permission, selector in scopes:
        ids = list(selector(request).filter(pk__in=tasks)) if has_permission(request, permission) else []
        keys = set(map(str, ids))
        visible.update(keys)
        incomplete.update(numbers - keys)
        if not ids:
            continue
        for row in materials.arrival_rows(task_ids=ids, today=today, purchase_scope=scope):
            key = str(row['production_task_id'])
            amounts = [materials.decimal_value(row[k]) for k in ('unreceived_quantity', 'pending_quality_quantity')]
            if not row['source_reliable'] or None in amounts:
                incomplete.add(key)
                continue
            if row['return_pending'] or any(amounts):
                rows[key].append({k: row[k] for k in (
                    'purchase_order_no', 'material_name', 'unit', 'delivery_date', 'unreceived_quantity',
                    'pending_quality_quantity', 'return_pending')})
    if incomplete:
        warnings.append('部分普通采购、包材采购或到货凭证不可核实，只列可见的未到、待检和待退行。')
    result = {}
    for key in visible:
        items = sorted(rows[key], key=lambda r: (r['delivery_date'] or '9999', r['purchase_order_no']))
        result[key] = {'complete_scope': key not in incomplete, 'count': len(items) if key not in incomplete else None,
                       'items': items[:5]}
    return result


def _commitments(request, tasks, day, warnings):
    result = defaultdict(list)
    if not is_manager(request):
        warnings.append('没有工作安排读取权限，未核实明日承诺。')
        return None
    works = manager_work(request).filter(production_task__in=tasks, task__due_at__date=day,
                                         task__status__in=['PENDING', 'IN_PROGRESS']).select_related('task')
    for work in works:
        result[work.production_task_id].append({'work_id': str(work.pk), 'work_number': work.task.task_number,
                                                'status': work_state(work), 'due_at': local_time(work.task.due_at)})
    checked = inspection.enabled(request)
    if checked:
        by_number = {t.task_number: t.pk for t in tasks}
        issues = inspection.visible_issues(request).filter(task_number__in=by_number, due_at__date=day).exclude(
            status='RESOLVED')
        for issue in issues:
            promise = issue.evidence.get('commitment') or {}
            result[by_number[issue.task_number]].append({
                'issue_id': str(issue.pk), 'rule': issue.rule, 'status': issue.status, 'due_at': local_time(issue.due_at),
                'target': promise.get('target'), 'unit': promise.get('unit')})
    else:
        warnings.append('当前连接未核实巡检承诺，只列可见工作安排。')
    return result, checked


def _check_product(product, checks, act, verify):
    plans, boms, progress, coverage, outside, day = checks
    bom = boms.get(product.pk)
    row = {'product': product.product_name_snapshot, 'color': product.color_name_snapshot, 'bom': bom,
           'scheduled': None if plans is None else product.pk in plans}
    if not bom:
        verify('技术', '逐款核实最新 BOM 是否已确认')
    elif bom['status'] != 'VERIFIED':
        act('技术', '补齐或确认未通过的最新 BOM')
    if plans is None:
        verify('PMC', '核实各款有效排产和工序')
        return row
    plan = plans.get(product.pk)
    if not plan:
        act('PMC', '为未排产的产品核对并补排')
        return row
    row['schedule_number'] = plan.schedule.schedule_number
    row['quantity_matches'] = (plan.planned_quantity == product.quantity == plan.source_quantity_snapshot
                               and plan.unit_id == product.unit_id)
    if not row['quantity_matches'] or not plan.active_crafts:
        act('PMC', '核对排产数量、单位和工艺是否覆盖当前任务')
    row['planned_material_date'] = str(plan.material_inbound_date) if plan.material_inbound_date else None
    if not plan.material_inbound_date or plan.material_inbound_date > day:
        verify('PMC', '核实计划到料节点能否满足明日首道工序')
    internal = [c for c in plan.active_crafts if c.craft_type_snapshot == 'INTERNAL']
    if internal:
        assigned = coverage.get(plan.pk)
        row['assignment'] = assigned
        if not assigned:
            verify('车间主管', '逐工序核对可派工项及明日人员')
        elif assigned['unassigned_count']:
            act('车间主管', '核对尚未派人的工项，确认明日上岗安排')
        row['prior_stages'] = []
        for stage in sorted({c.plan_category for c in internal if c.plan_category in STAGES}):
            due = getattr(plan, STAGE_DATES[stage])
            if due and due < day:
                done, _ = progress.get(product.pk, {}).get(stage, (None, None))
                row['prior_stages'].append({'stage': STAGES[stage], 'due': str(due), 'complete': done})
                if done is False:
                    act('车间主管', '核实明日前应完工的工序缺口和交接时间')
                elif done is None:
                    verify('车间主管', '补核前道完工依据和现场交接')
        if any(c.plan_category not in STAGES or not getattr(plan, STAGE_DATES[c.plan_category]) for c in internal):
            verify('PMC', '核对缺少工序节点或日期的排产')
    row['outsourcing'] = []
    for link in plan.active_crafts:
        if link.craft_type_snapshot != 'EXTERNAL':
            continue
        records = outside.get(product.pk, {}).get(link.craft_id, [])
        pending = [r for r in records if r['state'] != 'RETURNED']
        row['outsourcing'].append({'craft': link.craft_name_snapshot, 'lines': len(records) or None,
                                   'pending_lines': len(pending) if records else None, 'items': pending[:5]})
        if not records or any(r['state'] == 'UNKNOWN' for r in pending):
            verify('外协', '核对委外单及逐部位实收数量')
        if any(r['state'] == 'SHORTAGE' or (r['expected_return_date'] or '9999') <= str(day) for r in pending):
            act('外协', '核对委外欠量和最早可交接时间，确认是否影响明日开工')
        elif pending:
            verify('外协', '确认尚未回齐的部位是否为明日开工所需')
    return row


def _task_row(task, checks, stock, arrivals, commitments, deadline):
    actions, pending = {}, {}

    def act(role, action):
        actions[action] = role

    def verify(role, action):
        pending[action] = role

    if task.status in ('DRAFT', 'PENDING_VALIDATION', 'PAUSED'):
        act('PMC', '核实任务审批或恢复条件')
    elif task.status == 'READY':
        verify('PMC', '按 ERP 开工流程确认放行条件')
    products = [_check_product(p, checks, act, verify) for p in task.products.all()]
    if not products:
        verify('PMC', '核实产品明细')
    if not deadline:
        verify('PMC', '核对分批交期和已覆盖数量')
    if not stock:
        verify('仓库', '按整单需求补核领料和可用库存')
    elif stock['state'] == 'SHORT':
        act('仓库和采购', '按可领库存缺口核实调配、到货和质检时间')
    elif stock['state'] == 'UNISSUED':
        act('仓库', '核对未领行的预留、待审和可领数量，安排备料')
    if not arrivals or not arrivals['complete_scope']:
        verify('采购', '补核普通采购、包材采购和到货依据')
    if arrivals and arrivals['items']:
        verify('采购', '核对同单未到、待检或待退材料是否影响首道工序')
    if not commitments or not commitments[1]:
        verify('厂长', '核对明日到期工作和巡检承诺')
    due_items = commitments[0].get(task.pk, []) if commitments else None
    if due_items:
        verify('厂长', '按明日承诺时间复查执行凭证')
    state = 'NEEDS_ACTION' if actions else 'VERIFY' if pending else 'READY'
    advice = {**actions, **pending} or {'开工前复核现场交接和人员到岗': '车间主管'}
    due, batch = deadline or (None, None)
    return {'task_number': task.task_number, 'href': f'/production-tasks/{task.pk}', 'status': task.status,
            'state': state, 'priority': {'NEEDS_ACTION': 'URGENT', 'VERIFY': 'IMPORTANT', 'READY': 'NORMAL'}[state],
            'delivery_date': str(due) if due else None, 'batch': batch, 'products': products, 'materials': stock,
            'purchase_pending': arrivals, 'commitments': due_items,
            'recommendations': [{'role': role, 'action': action} for action, role in advice.items()]}


def tomorrow_readiness(request, now, warnings, *, task_number='', page=1):
    permissions, sources = source_permissions(request)
    if not permissions['tasks']:
        raise PermissionDenied('没有生产任务读取权限。')
    today = now.date()
    day = today + timedelta(days=1)
    upcoming = production_tasks(request).filter(planned_start_date=day).exclude(status__in=['COMPLETED', 'CANCELLED'])
    tasks = upcoming.prefetch_related('products__unit').order_by('task_number')
    if task_number:
        tasks = tasks.filter(task_number=task_number.strip().upper())
    result = {'date': str(day), 'total': len(tasks), 'counts': dict.fromkeys(STATES, 0),
              'page': page, 'more': page * 20 < len(tasks), 'items': [],
              'basis': '按计划开工日核实当前凭证。已派人数仅指可核实的派工，不能推定到勤、产能或开工许可。'}
    if not tasks:
        return result
    products = [p for task in tasks for p in task.products.all()]
    boms = available('开工 BOM', warnings, lambda: _boms(request, products, warnings)) or {}
    plans, progress, coverage, outside = None, {}, {}, {}
    if permissions['schedules'] and resource_ids(request, SCHEDULE, 'WORKSHOP') is None:
        plans = available('开工排产', warnings, lambda: _schedules(request, tasks, sources['schedules']))
    else:
        warnings.append('排产范围不完整，未判断缺排、前道、派工和外发情况。')
    if plans:
        internal = [p for p in plans.values() if any(c.craft_type_snapshot == 'INTERNAL' for c in p.active_crafts)]
        if internal and permissions['reports'] and allowed_workshop_ids(
                request, for_work_reports=True, permission=brief.REPORT) is None:
            notes = set()
            progress = available('前道进度', warnings, lambda: _report_progress(request, internal, today, notes)) or {}
            warnings.extend(sorted(notes))
            coverage = available('开工派工', warnings, lambda: assignment_coverage(request, internal, day, warnings)) or {}
        elif internal:
            warnings.append('报工范围不完整，未推断前道完成和派工覆盖。')
        if any(c.craft_type_snapshot == 'EXTERNAL' for p in plans.values() for c in p.active_crafts):
            if permissions['outsourcing'] and resource_ids(request, OUTSOURCING_PERMISSION, 'CRAFT') is None:
                outside = available('开工外发', warnings, lambda: _outside(
                    request, tasks, plans, today, sources['outsourcing'], warnings)) or {}
            else:
                warnings.append('外发读取范围不完整，未推断回货情况。')
    stock = available('开工备料', warnings, lambda: _supply(request, upcoming, tasks, today, warnings)) or {}
    arrivals = available('开工采购', warnings, lambda: _arrivals(request, tasks, today, warnings)) or {}
    commitments = available('明日承诺', warnings, lambda: _commitments(request, tasks, day, warnings))
    deadlines = available('交期', warnings, lambda: _deliveries(request, tasks, permissions, sources, today, warnings)) or {}
    checks = plans, boms, progress, coverage, outside, day
    rows = [_task_row(t, checks, stock.get(t.pk), arrivals.get(str(t.pk)), commitments, deadlines.get(t.pk))
            for t in tasks]
    rows.sort(key=lambda r: (STATES.index(r['state']), r['delivery_date'] or '9999', r['task_number']))
    result['counts'].update(Counter(row['state'] for row in rows))
    result['items'] = rows[(page-1)*20:page*20]
    return result
