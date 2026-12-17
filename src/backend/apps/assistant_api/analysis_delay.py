"""按任务核对当前交期和可见业务证据。并存的风险只作为排查线索。"""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from apps.access_control.resource_scopes import resource_ids
from apps.production_tasks.dashboard import source_permissions
from apps.workflow.factory_access import manager_work, production_tasks
from apps.workflow.factory_selectors import OPEN, local_time, work_state
from . import inspection_materials, inspection_production
from .factory_sections import available
from .inspection_external import inspect_outsourcing

# 只输出可在 ERP 现场复核的事实和对应岗位。不能从同单多种异常推算损失或人员责任。
ADVICE = {
    'START_DELAY': ('生产计划员', '核实开工条件和车间实际开工时间。'),
    'UNSCHEDULED': ('生产计划员', '核对有效排产和各款计划入库日期，确认能否覆盖交付批次。'),
    'MISSING_BATCH': ('生产计划员', '核对分批交货的批次日期和数量，再计算交期。'),
    'STAGE_DELAY': ('车间主任', '核对在制数量、未报工量和下一道工序的接收条件。'),
    'INBOUND_PENDING': ('成品仓', '对照装配完工记录核实待入库数量和预计入库时间。'),
    'MATERIAL_UNISSUED': ('仓库', '区分已有待发、可领库存和真实缺口，再决定是否请采购跟进。'),
    'PURCHASE_OVERDUE': ('采购', '核实剩余到货量、分批到货时间及同料可用库存。'),
    'MATERIAL_PENDING_QUALITY': ('质检', '核对待检数量和放行时间，确认能否满足下一道工序。'),
    'MATERIAL_QUALITY_RETURN': ('采购与质检', '确认退货处置和补料时间，复查是否影响开工。'),
    'OUTSIDE_RETURN': ('外发负责人', '按部位确认未回量，询问能否分批先回，交由后道车间核实可开工量。'),
}
FALLBACK = ('生产计划员与成品仓', '先核对现场完工数、待入库数和登记时间，再排查工序或供应问题。')
FIELDS = ('stage', 'product', 'planned_date', 'last_report_date', 'missing', 'unit', 'number', 'craft', 'due',
          'factories', 'returned', 'quantities_by_unit', 'purchase_order_no', 'delivery_date', 'material_name',
          'specification', 'unreceived_quantity', 'unissued_quantity', 'pending_issue_quantity', 'max_issue_quantity',
          'stock_shortfall', 'pending_quality_quantity', 'return_quantity', 'reasons')


def _materials(request, today, numbers, warnings):
    scoped = production_tasks(request).filter(task_number__in=numbers)
    notes = set()
    items = list(inspection_materials._purchases(request, scoped, today, (), notes))
    items.extend(inspection_materials._unissued(request, scoped, today, (), notes, include_ongoing=True))
    warnings.extend(sorted(notes))
    return items


def _work(request, now, numbers):
    rows = manager_work(request).filter(production_task__task_number__in=numbers, task__status__in=OPEN)
    result = defaultdict(list)
    for row in rows.select_related('task', 'production_task').order_by('task__due_at', 'pk'):
        status = work_state(row)
        result[row.production_task.task_number].append({
            'id': str(row.pk), 'number': row.task.task_number, 'status': status,
            'due_at': local_time(row.task.due_at),
            'overdue': bool(status in OPEN and row.task.due_at and row.task.due_at <= now),
        })
    return result


def _details(number, rows, signals, works, today):
    gaps = [o.evidence for o in rows if o.rule == 'DELIVERY_GAP']
    gaps.sort(key=lambda gap: (gap['delivery_date'], gap['batch'] or 0, gap['products']))
    due = gaps[0]['delivery_date'] if gaps else None
    late = max(0, (today - date.fromisoformat(due)).days) if due else None
    impact = ('交期已过，确认入库量不足' if late else '今日到期，尚未足量入库' if due == str(today)
              else '交期前的生产准备存在风险' if due else '生产进度或交付资料需核实')
    facts, actions = [], []
    for rule, group in sorted(signals.items(), key=lambda pair: (min(i.severity != 'URGENT' for i in pair[1]), pair[0])):
        group.sort(key=lambda o: (o.severity != 'URGENT', o.key))
        examples = [{'fact': item.title, 'href': item.href,
                     'evidence': {k: item.evidence[k] for k in FIELDS if k in item.evidence}} for item in group[:3]]
        facts.append({'rule': rule, 'count': len(group), 'examples': examples})
        actions.append(ADVICE[rule])
    if any(gap.get('unfinished_stages') for gap in gaps) and 'STAGE_DELAY' not in signals:
        actions.append(ADVICE['STAGE_DELAY'])
    if any(gap.get('planned_by_due') is not None and Decimal(gap['planned_by_due']) < Decimal(gap['required_to_date'])
           for gap in gaps) and 'UNSCHEDULED' not in signals:
        actions.append(ADVICE['UNSCHEDULED'])
    follow = [] if works is None else works.get(number, [])
    return {'task_number': number, 'task_id': rows[0].evidence['task_id'], 'href': rows[0].href,
            'impact': impact, 'overdue_days': late, 'delivery_gaps': gaps, 'signals': facts,
            'conclusion': '同单线索需核实，不能据此认定延期原因。' if actions else '原因待核实。',
            'existing_work': None if works is None else follow[:5],
            'existing_work_count': len(follow) if works is not None else None,
            'recommendations': [{'role': role, 'action': action} for role, action in (actions or [FALLBACK])[:3]]}


def delay_analysis(request, now, warnings, *, task_number='', page=1):
    rows, notes = inspection_production.inspect(request, now, [])
    warnings.extend(notes)
    by_task = defaultdict(list)
    for item in rows:
        if item.active and (not task_number or item.task_number == task_number):
            by_task[item.task_number].append(item)

    def priority(number):
        items = by_task[number]
        day = min((i.evidence['delivery_date'] for i in items if i.rule == 'DELIVERY_GAP'), default='9999-12-31')
        return day, not any(i.severity == 'URGENT' for i in items), number

    ordered = sorted(by_task, key=priority)
    start = (page - 1) * 20
    selected = ordered[start:start + 20]
    groups = defaultdict(lambda: defaultdict(list))
    works = {}
    if selected:
        materials = available('延期物料', warnings, lambda: _materials(request, now.date(), selected, warnings))
        outside = available('延期外发', warnings, lambda: inspect_outsourcing(request, now, []))
        if outside:
            warnings.extend(outside[1])
        works = available('延期事项', warnings, lambda: _work(request, now, selected))
        for item in [*rows, *(materials or ()), *(outside[0] if outside else ())]:
            if item.active and item.task_number in selected and item.rule in ADVICE:
                groups[item.task_number][item.rule].append(item)

    task_counts = Counter(rule for observations in by_task.values() for rule in {o.rule for o in observations})
    permissions, _ = source_permissions(request)
    can_check = permissions['receipts'] and resource_ids(request, inspection_production.RECEIPT, 'WORKSHOP') is None
    return {'date': str(now.date()), 'tasks': len(ordered), 'by_production_rule': dict(task_counts),
            'overdue_tasks': sum(priority(n)[0] < str(now.date()) for n in ordered) if can_check else None,
            'basis': '逾期仅计可核实的交付缺口。备料按单行核实，不跨任务分配库存。同期线索须现场确认。',
            'items': [_details(n, by_task[n], groups[n], works, now.date()) for n in selected],
            'page': page, 'more': start + 20 < len(ordered)}
