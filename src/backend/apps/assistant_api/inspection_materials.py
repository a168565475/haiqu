"""按领料需求和采购批次分别核对。采购收货、质检和实际发料是三个不同的事实。"""
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q

from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import resource_ids
from apps.boms.models import BomLine
from apps.inventory.public_stock_mode import public_issues_enabled
from apps.material_issues.catalog_requirements import catalog_requirement_rows
from apps.material_issues.material_flow import pipe_requirement_rows
from apps.material_issues.models import MaterialIssue, MaterialIssueLine, OrderMaterialRequirement
from apps.material_issues.public_issue_services import public_issue_quantity_context, public_line_quantities
from apps.material_issues.requirements import build_requirement_specs
from apps.material_issues.services import ELIGIBLE_TASK_STATUSES
from apps.material_issues.task_packaging import packaging_rows
from apps.procurement.models import PurchaseScope
from apps.procurement.purchase_scope import PACKAGING_PERMISSION
from apps.procurement.tracking_permissions import (
    VIEW_PERMISSION, accessible_packaging_tracking_task_ids, accessible_tracking_task_ids,
)
from apps.procurement.tracking_rules import decimal_value, quantity_text
from apps.procurement.tracking_selectors import arrival_rows
from apps.workflow.factory_access import VIEW, production_tasks
from .inspection_types import Observation


ISSUE_PERMISSION = 'material_issues.view_materialissue'
ISSUE_RULE = 'MATERIAL_UNISSUED'


def _arrival_rows(scope, ids, today, tracked):
    rows = arrival_rows(task_ids=ids, today=today, purchase_scope=scope)
    missing = {key for rule, key in tracked} - {row['purchase_order_line_id'] for row in rows}
    if missing:
        # 采购跟踪默认隐藏已办结的批次，只针对曾跟踪且仍可见的任务补查原行。
        task_ids = {item.evidence['production_task_id'] for item in tracked.values() if item.key in missing}
        visible = task_ids.intersection(map(str, ids))
        if visible:
            history = arrival_rows(task_ids=visible, today=today, purchase_scope=scope, include_history=True)
            rows.extend(row for row in history if row['purchase_order_line_id'] in missing)
    return rows


def _purchases(request, tasks, today, previous, warnings):
    scopes = ((PurchaseScope.STANDARD, VIEW_PERMISSION, accessible_tracking_task_ids),
              (PurchaseScope.PACKAGING, PACKAGING_PERMISSION, accessible_packaging_tracking_task_ids))
    tracked = {(item.rule, item.key): item for item in previous if item.rule != ISSUE_RULE}
    visible_scopes = [(scope, selector) for scope, code, selector in scopes if has_permission(request, code)]
    if not visible_scopes:
        warnings.add('没有采购跟踪读取权限，未核实到货和质检。')
        return
    for scope, selector in visible_scopes:
        ids = list(selector(request).filter(pk__in=tasks))
        if not ids:
            continue
        for row in _arrival_rows(scope, ids, today, tracked):
            key = row['purchase_order_line_id']
            if not row['source_reliable']:
                warnings.add('部分采购行的材料、数量或单位待核对，未据此判断到货或质检。')
                continue
            fields = ('production_task_id', 'purchase_order_no', 'purchase_order_line_id', 'material_name',
                      'unit', 'delivery_date', 'ordered_quantity', 'received_quantity', 'unreceived_quantity',
                      'pending_quality_quantity', 'accepted_quantity', 'return_quantity', 'return_pending')
            evidence = {name: row[name] for name in fields}
            href = next((action['path'] for action in row['actions'] if action['kind'] == 'view_order'), '')
            risks = {risk['code'] for risk in row['risks']}
            remaining = decimal_value(row['unreceived_quantity'])
            pending = decimal_value(row['pending_quality_quantity'])
            returned = decimal_value(row['return_quantity'])
            accepted = decimal_value(row['accepted_quantity'])
            if None in (remaining, pending, returned, accepted):
                warnings.add('部分采购行缺少可核实的收货或质检数量。')
                continue
            # 修改预计日期、取消收货或办结采购批次均不能代替真实到货或质检记录。
            waiting = tracked.get(('MATERIAL_PENDING_QUALITY', key))
            inspected = (pending == 0 and waiting is not None
                         and accepted + returned >= Decimal(waiting.evidence['received_quantity']))
            checks = (
                ('PURCHASE_OVERDUE', '采购逾期未到齐', 'IMPORTANT', 'OVERDUE' in risks, remaining == 0),
                ('MATERIAL_PENDING_QUALITY', '已到货，等待质检', 'NORMAL', pending > 0, inspected),
                ('MATERIAL_QUALITY_RETURN', '质检退货待处理', 'IMPORTANT',
                 row['return_pending'], returned > 0 and not row['return_pending']),
            )
            for rule, title, severity, active, verified in checks:
                if active or ((rule, key) in tracked and verified):
                    yield Observation(rule, key, title, severity, evidence, row['task_number'], href, active)


def _ordinary_rows(task, specs):
    """与领料单使用同一可领量计算，包含待审领料及委外预留。仅组装内存对象。"""
    issue = MaterialIssue(production_task=task)
    saved = OrderMaterialRequirement.objects.in_bulk([spec['id'] for spec in specs])
    lines = []
    for spec in specs:
        required = sum(c['quantity'] for c in spec['contributions'] if c['bom_line'].purchase_required)
        if not required or spec['section_code'] == 'PACKAGING':
            continue
        req = saved.get(spec['id']) or OrderMaterialRequirement(id=spec['id'])
        req.required_quantity = required
        lines.append(MaterialIssueLine(issue=issue, requirement=req, raw_material=spec['raw_material'],
                                       unit=spec['unit'], requested_quantity=1))
    if not lines:
        return
    context = public_issue_quantity_context(issue, lines=lines)
    for line in lines:
        yield {'requirement_id': str(line.requirement_id), 'stock_item_id': str(line.raw_material_id),
               'unit': line.unit.unit_name, 'material_name': line.raw_material.material_name,
               'specification': line.raw_material.specification,
               **public_line_quantities(line, context=context, limit_to_order=False)}


def _requirements(task, public):
    _, specs, blockers, _ = build_requirement_specs(task.pk)
    blockers = [item for item in blockers if item['code'] != 'PIPE_SERVICE_REQUIRED']
    rows = list(_ordinary_rows(task, specs))
    external = {str(pk) for pk in BomLine.objects.filter(section__bom__production_task=task,
                section__bom__archived_at=None, raw_values__purchase_required=False).values_list('pk', flat=True)}
    for product in task.products.all():
        pipes, errors = pipe_requirement_rows(task.pk, product.pk, public_stock=public)
        catalog, catalog_errors = catalog_requirement_rows(task.pk, product.pk)
        blockers.extend(errors + catalog_errors)
        for row in pipes + catalog:
            if row['section_code'] == 'PACKAGING' or row['conversion_snapshot']['bom_line_id'] in external:
                continue
            if row.get('material_catalog_id') and not public:
                # 已保存的目录材料不能使用旧库存账。
                row['max_issue_quantity'] = None
            rows.append(row)
    packaging = packaging_rows(task, None)
    rows.extend(packaging['items'])
    blockers.extend(packaging['blockers'])
    return rows, blockers


def _identity(row):
    snapshot = row.get('conversion_snapshot', {})
    identity = snapshot.get('public_identity')
    if identity:
        return identity['stock_kind'], identity['identity_key']
    # 旧包材的 stock_item_id 是整单需求 ID，不能仅凭同名跨任务合并。
    return row['stock_item_id'], row['unit'], snapshot.get('raw_bar_length_m')


def _shared_demand(group, today):
    numbers = sorted({item.task_number for item, _, _, _ in group if item.active})
    # 每行的“最多可领”可能使用同一批库存。仅在库存身份、单位、管材换算完全一致时合算。
    balances = {(free, item.evidence['unit'], conversion) for item, _, free, conversion in group if item.active}
    shortage = None
    if len(numbers) > 1 and len(balances) == 1:
        free, _, _ = balances.pop()
        if free is not None:
            shortage = sum(remaining for item, remaining, _, _ in group if item.active) - free
    for item, remaining, _, _ in group:
        if item.active and len(numbers) > 1:
            item.evidence['same_material_tasks'] = numbers
            if remaining and shortage is not None and shortage > 0:
                item.evidence['shared_stock_shortfall'] = quantity_text(shortage)
                start = item.evidence['planned_start_date']
                severity = 'URGENT' if start and start <= today.isoformat() else 'IMPORTANT'
                item = replace(item, title='多单开工备料共用库存不足', severity=severity)
        yield item


def _unissued(request, tasks, today, previous, warnings, *, include_ongoing=False):
    if not has_permission(request, ISSUE_PERMISSION) or resource_ids(request, ISSUE_PERMISSION, 'WORKSHOP') is not None:
        warnings.add('没有整单领料读取范围，未核实开工备料。')
        return
    can_stock = has_permission(request, 'inventory.view_materialstockbalance')
    tracked = {item.key: item for item in previous if item.rule == ISSUE_RULE}
    task_ids = {issue.evidence['production_task_id'] for issue in tracked.values()}
    tomorrow = today + timedelta(days=1)
    # 延期分析已按授权和到期任务限定查询，需核对更早开工的在产单。巡检仍只新增今明两天的事项。
    upcoming = Q(status__in=ELIGIBLE_TASK_STATUSES)
    if not include_ongoing:
        upcoming &= Q(planned_start_date__in=[today, tomorrow])
    public = public_issues_enabled()
    grouped = defaultdict(list)
    for task in tasks.filter(upcoming | Q(pk__in=task_ids)).prefetch_related('products'):
        rows, blockers = _requirements(task, public)
        if blockers:
            warnings.add(f'{task.task_number} 部分材料的 BOM、用量或库存依据待核对，只核实可计算行。')
        for row in rows:
            key = row['requirement_id']
            if key not in tracked and ((not include_ongoing and task.planned_start_date not in (today, tomorrow))
                                       or task.status not in ELIGIBLE_TASK_STATUSES):
                continue
            required = Decimal(row['required_quantity'])
            issued = Decimal(row['internal_issued_quantity']) + Decimal(row['outsourcing_issued_quantity'])
            gap = max(required - issued, Decimal(0))
            if not gap and (key not in tracked or blockers):
                continue
            start = task.planned_start_date
            evidence = {'production_task_id': str(task.pk), 'requirement_id': key,
                        'planned_start_date': start.isoformat() if start else None,
                        'material_name': row['material_name'], 'specification': row['specification'],
                        'unit': row['unit'], 'required_quantity': quantity_text(required),
                        'issued_quantity': quantity_text(issued), 'unissued_quantity': quantity_text(gap),
                        'pending_issue_quantity': row['pending_issue_quantity']}
            title, severity = '开工备料未领齐', 'NORMAL'
            remaining = Decimal(row['order_remaining'])
            free = decimal_value(row['max_issue_quantity']) if can_stock else None
            if not gap:
                title = '已领齐'
            elif not remaining:
                title = '开工备料待发，已有待审或预留数量'
            elif free is None:
                warnings.add('部分需求无可用库存读数，只核实领料缺口。')
            else:
                evidence['max_issue_quantity'] = quantity_text(free)
                shortage = max(remaining - free, Decimal(0))
                evidence['stock_shortfall'] = quantity_text(shortage)
                if shortage:
                    title = '开工备料未领齐，本行可领库存不足'
                    severity = 'URGENT' if start and start <= today else 'IMPORTANT'
            item = Observation(ISSUE_RULE, key, title, severity, evidence,
                               task.task_number, '/workshop/material-issues', active=gap > 0)
            if include_ongoing:
                # 延期分析只加载所选任务，不能把单页需求汇总成跨任务库存缺口。
                yield item
                continue
            # 整单包材最多可领量另受本单剩余额度限制，不据此推算多单总库存。
            if row.get('section_code') == 'PACKAGING':
                free = None
            grouped[_identity(row)].append((item, remaining, free, row.get('conversion_snapshot', {}).get('pieces_per_bar')))
    for group in grouped.values():
        yield from _shared_demand(group, today)


def inspect(request, now, previous):
    if not has_permission(request, VIEW):
        return [], ['没有生产任务读取权限，未核实物料。']
    tasks = production_tasks(request)
    warnings = set()
    observations = list(_purchases(request, tasks, now.date(), previous, warnings))
    observations.extend(_unissued(request, tasks, now.date(), previous, warnings))
    if {(item.rule, item.key) for item in previous} - {(item.rule, item.key) for item in observations}:
        warnings.add('有跟踪中的物料来源尚未核实，保留原事项。')
    return observations, sorted(warnings)
