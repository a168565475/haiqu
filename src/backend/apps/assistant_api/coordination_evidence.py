"""复核跟进任务的成品入库凭证，员工回复和生产任务状态不能代替入库。"""
from collections import defaultdict
from datetime import date

from django.utils import timezone

from apps.access_control.resource_scopes import resource_ids
from apps.production_tasks.dashboard import decimal_string, source_context, source_permissions
from apps.workflow.factory_access import production_tasks
from . import brief, inspection_production
from .factory_sections import available


SUGGESTIONS = {
    'VERIFIED': '全部目标已足量入库。请核对其他未结事项和跟进目标，再决定是否结束跟进。',
    'GAP': '请成品仓和车间按款核对实际完工、待入库量和补齐时间。',
    'UNKNOWN': '先核实交货资料、计量单位及入库凭证的可见范围，不能认定已完成。',
    'CANCELLED': '生产任务已取消，请核对关联工作的后续处理，不能记为已交付。',
}


def _result(state, items=None):
    return {'state': state, 'items': items or [], 'suggestion': SUGGESTIONS[state],
            'basis': '截至查询日的已确认生产入库量按款封顶。分批对照累计目标，实收与缺口不可跨批相加。'
                     '足量入库不代表按期交付或客户签收。'}


def _assess(current, targets, received, today, notes):
    if current.status == 'CANCELLED':
        return _result('CANCELLED')
    if not targets or not targets[0][-1]:
        notes.add('缺少产品明细或交付批次，无法核对整单交付目标。')
        return _result('UNKNOWN')

    # 一次交货逐款独立核实。分批交货没有款色分摊，最后一批必须累计覆盖整单。
    if current.delivery_method == 'SPLIT':
        _, _, _, _, final_target, products = targets[-1]
        if final_target != sum(p.quantity for p in products):
            notes.add('分批交付数量合计与整单数量不一致，请生产计划员核对全部批次。')
            return _result('UNKNOWN')
    items = []
    for _, due, batch, quantity, required, lines in targets:
        unit = lines[0].unit if len({p.unit_id for p in lines}) == 1 else None
        if not unit:
            notes.add('产品单位缺失或同一批次存在不同单位，无法合计入库量。')
        total = missing = None
        state = 'UNKNOWN'
        if unit and all(p.pk in received for p in lines):
            total = sum(received[p.pk] for p in lines)
            missing = max(required - total, 0)
            state = 'GAP' if missing else 'VERIFIED'
        items.append({
            'state': state, 'delivery_date': str(due), 'batch': batch,
            'products': [p.product_name_snapshot for p in lines],
            'line_number': None if batch is not None else lines[0].line_number,
            'unit': unit.unit_name if unit else None, 'quantity': decimal_string(quantity),
            'required_to_date': decimal_string(required),
            'received': decimal_string(total) if total is not None else None,
            'missing': decimal_string(missing) if missing is not None else None,
            'overdue_days': max((today - due).days, 0) if missing else None,
        })
    states = {row['state'] for row in items}
    return _result('UNKNOWN' if 'UNKNOWN' in states else 'GAP' if 'GAP' in states else 'VERIFIED', items)


def _read(request, tasks, today, warnings):
    permissions, sources = source_permissions(request)
    if not permissions['tasks']:
        warnings.append('缺少生产任务查看权限，无法复核交付。')
        return {}
    ids = {task.pk for task in tasks}
    scoped = production_tasks(request).filter(pk__in=ids)
    targets = defaultdict(list)
    visible = {}
    for target in brief.delivery_targets(scoped, date.max):
        current = target[0]
        visible[current.pk] = current
        targets[current.pk].append(target)
    if ids - visible.keys():
        visible.update({t.pk: t for t in scoped.exclude(pk__in=visible).prefetch_related('products')})
    if ids - visible.keys():
        warnings.append('部分生产任务已不在本人可见范围，无法复核交付。')
    notes, received = set(), {}
    if permissions['receipts'] and resource_ids(request, inspection_production.RECEIPT, 'WORKSHOP') is None:
        with source_context(request, sources['receipts']):
            received = inspection_production._receipts(request, list(visible.values()), today, notes)
    else:
        notes.add('成品入库读取范围不完整，实收与缺口留空。')
    results = {pk: _assess(task, targets[pk], received, today, notes) for pk, task in visible.items()}
    warnings.extend(sorted(notes))
    return results


def deliveries(request, tasks, now, warnings):
    """简报按可见任务批量核对，与单张详情、签名确认使用相同口径。"""
    result = available('协调交付复核', warnings, lambda: _read(request, tasks, timezone.localdate(now), warnings))
    return {task.pk: (result or {}).get(task.pk, _result('UNKNOWN')) for task in tasks}


def delivery_evidence(request, task, now, warnings):
    return deliveries(request, [task], now, warnings)[task.pk]
