"""金工按实物填写一次，额度、领料依据和入库流水仍归原 BOM 行。"""
from collections import defaultdict
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from rest_framework.exceptions import NotFound, ValidationError

from apps.access_control.resource_scopes import current_permission
from apps.access_control.role_policy import filter_task_scope, has_role_scope
from apps.access_control.workshop_scopes import require_task_workshop
from apps.core.api.concurrency import PreconditionFailed
from apps.material_issues.processing_selectors import digest
from apps.production_scheduling.models import ProductionSchedule
from apps.workshop_reporting.models import WageTaskGroupColumn, task_wage_columns_available
from .processing_material_snapshots import tube_processing_not_enabled
from .receipt_permissions import receipt_plans_for_category
from .tube_processing_services import lock_tube_product_scope
from .tube_receipt_services import load_tube_receipt_context, tube_preview_data, uses_tube_receipt


def lock_receipt_products(receipt):
    ids = {row['product_line_id'] for row in receipt.source_snapshot.get('task_sources', [])}
    for product_id in sorted(ids or {str(receipt.schedule_product.product_line_id)}):
        lock_tube_product_scope(product_id)


def _group_id(task_id, fact):
    line = fact['line']
    # 目录库存的实物键不含部位名。弯管等加工要求不同的管件也不能互换。
    identity = fact['identity']
    key = [task_id, identity['identity_key'] if identity else line.pk, line.part_name.strip(),
           line.specification.strip(), line.notes.strip(), line.raw_material.strip()]
    return str(uuid5(NAMESPACE_URL, digest(key)))


def _sum(rows, field):
    values = [row[field] for row in rows if row[field] is not None]
    return str(sum(int(value) for value in values)) if values else None


def _combined_row(key, members):
    rows = [fact['row'] for _, fact in members]
    bases = [row['metal_processing'] for row in rows]
    operations, schemes = {}, {}
    for basis in bases:
        for operation in basis['operations']:
            entry = operations.setdefault(operation['operation_id'], dict(operation, quantity='0'))
            entry.pop('shared_quantity', None)
            entry['quantity'] = str(Decimal(entry['quantity']) + Decimal(operation['quantity']))
        schemes.update((scheme['id'], scheme) for scheme in basis['schemes'])
    # 各来源先独立取最小工序量。两款分别完成切管和弯管不能拼成一支成品。
    meta = dict(bases[0], basis_ready=any(b['basis_ready'] for b in bases),
                operations=list(operations.values()), schemes=list(schemes.values()))
    for field in ('issued', 'dispatched', 'reserved', 'reported_minimum', 'first_output_limit',
                  'current_remaining', 'can_receive'):
        meta[field] = _sum(bases, field)
    for field in ('blockers', 'future_blockers'):
        meta[field] = list(dict.fromkeys(message for basis in bases for message in basis[field]))
    return dict(rows[0], bom_line_id=key, component_key=key, component_identity=key,
                metal_processing=meta, required=_sum(rows, 'required'), received=_sum(rows, 'received'),
                can_receive=meta['can_receive'], usage=rows[0]['usage'] if len({r['usage'] for r in rows}) == 1 else '',
                processing_not_enabled_reason=tube_processing_not_enabled(members[0][1]['line']))


def require_task_receipt_access(request, task_id, workshop_id):
    # 同一排产单可能还有车缝等工艺，须按当前入库动作核对实际金工车间。
    permission = current_permission(request, 'inventory.view_internalsemifinishedreceipt')
    if has_role_scope(request, permission, 'FOLLOWED') and filter_task_scope(
            request, ProductionSchedule.objects.filter(production_task_id=task_id), permission).exists():
        return
    require_task_workshop(request, permission, task_id, workshop_id)


def load_task_tubes(request, task_id, *, lock=False, warehouse_direct=False):
    plans = receipt_plans_for_category(request, 'METAL', warehouse_direct=warehouse_direct).filter(
        schedule__production_task_id=task_id).order_by('product_line__line_number', 'line_number', 'pk')
    sources = {}
    for plan in plans:
        sources.setdefault(plan.product_line_id, plan.pk)
    if not sources:
        raise NotFound('没有可办理的金工计划。')
    if lock:
        for product_id in sorted(sources):
            lock_tube_product_scope(product_id)
    contexts, groups = [], defaultdict(list)
    for plan_id in sources.values():
        if not uses_tube_receipt(schedule_product_id=plan_id):
            raise ValidationError({'detail': '当前金工计划尚未启用按报工入库。'})
        context = load_tube_receipt_context(request, plan_id, lock=lock, warehouse_direct=warehouse_direct)
        contexts.append(context)
        for fact in context['facts'].values():
            groups[_group_id(task_id, fact)].append((context, fact))
    if len({c['craft'].workshop_id for c in contexts}) != 1:
        raise ValidationError({'detail': '不同车间的管材不能合在一张入库单。'})
    if not warehouse_direct:  # 仓库入口已按直收权限和实际金工车间限制每一款。
        require_task_receipt_access(request, task_id, contexts[0]['craft'].workshop_id)
    rows = {key: _combined_row(key, members) for key, members in groups.items()}
    revision = digest({'task': task_id, 'plans': [c['revision'] for c in contexts]})
    return contexts, groups, rows, revision


def _names(values):
    return '、'.join(dict.fromkeys(value for value in values if value))


def task_summary(contexts):
    products = [c['product'] for c in contexts]
    totals = defaultdict(int)
    for product in products:
        totals[product.unit_name] += product.quantity
    return dict(product=_names(p.product_name_snapshot for p in products),
                product_number=_names(p.product_number_snapshot for p in products),
                item_number=_names(p.item_number_snapshot for p in products), product_color='',
                schedule_number=_names(c['plan'].schedule.schedule_number for c in contexts),
                product_unit=products[0].unit_name if len(totals) == 1 else '',
                order_quantity=str(sum(totals.values())) if len(totals) == 1 else '',
                order_quantity_display=' / '.join(f'{qty:,} {unit}'.strip() for unit, qty in totals.items()))


def _show_task_schemes(rows):
    bases = [row['metal_processing'] for row in rows]
    schemes = {scheme['id']: scheme for basis in bases for scheme in basis['schemes']}
    if not schemes or not task_wage_columns_available():
        return
    # 只展示整单主编号，独立工价仍分别列出。未在可见范围内的工价不带入。
    ids = list(schemes)
    leaders = {str(pk): str(group) for pk, group in WageTaskGroupColumn.objects.filter(
        pk__in=ids, group_id__in=ids).values_list('pk', 'group_id')}
    for basis in bases:
        keys = dict.fromkeys(leaders.get(s['id'], s['id']) for s in basis['schemes'])
        basis['schemes'] = [schemes[key] for key in keys]


def task_tube_preview(request, task_id, *, warehouse_direct=False):
    contexts, _, rows, revision = load_task_tubes(request, task_id, warehouse_direct=warehouse_direct)
    _show_task_schemes(rows.values())
    data = tube_preview_data(contexts[0], request.employee)
    del data['schedule_product_id']
    data.update(task_summary(contexts), production_task_id=str(task_id), lines=list(rows.values()), etag=f'"{revision}"')
    data['metal_processing']['blockers'] = list(dict.fromkeys(m for c in contexts for m in c['blockers']))
    data['metal_processing']['future_blockers'] = [] if any(int(r['can_receive']) for r in rows.values()) else list(
        dict.fromkeys(m for row in rows.values() for m in row['metal_processing']['future_blockers']))
    return data


def allocate_task_tubes(task_context, entries):
    contexts, groups, rows, _ = task_context
    allocations = defaultdict(list)
    for entry in entries:
        key = str(entry['bom_line_id'])
        row = rows.get(key)
        if not row:
            raise ValidationError({'detail': '入库部位不属于当前金工任务。'})
        remaining = entry['quantity']
        if remaining > int(row['can_receive']):
            raise ValidationError({'detail': f'“{row["attributes"]["part_name"]}”本次最多可入{row["can_receive"]}支。'})
        # 一批可能仅用到一款的额度，回看时仍须显示该管件整单的进度。
        progress = {'required': row['required'], 'received_before': row['received'],
                    'received_after': str(int(row['received']) + remaining),
                    'input_quantity': str(remaining), 'input_unit': '支'}
        for context, fact in groups[key]:
            count = min(remaining, int(fact['row']['can_receive']))
            if count:
                allocations[context['plan'].pk].append({
                    'bom_line_id': fact['line'].pk, 'quantity': count, 'group_id': key, 'group_progress': progress,
                })
                remaining -= count
            if not remaining:
                break
    return [(c, allocations[c['plan'].pk]) for c in contexts if c['plan'].pk in allocations]


def task_source(context):
    return {'schedule_product_id': str(context['plan'].pk), 'product_line_id': str(context['product'].pk),
            'bom_id': str(context['bom'].pk), 'order_quantity': str(context['product'].quantity),
            'craft_id': str(context['craft'].pk), 'tube_basis_revision': context['tube_basis']['revision']}


def merge_receipt_rows(rows):
    """仅按申请时保存的合并行展示，原库存流水和 BOM 明细不变。"""
    grouped = {}
    for row in rows:
        key = row.pop('receipt_group_id', None) or row['id']
        if key not in grouped:
            grouped[key] = row
            continue
        target = grouped[key]
        target['quantity'] = str(Decimal(target['quantity']) + Decimal(row['quantity']))
        if 'input_quantity' in row:
            target['input_quantity'] = target['quantity']
    return list(grouped.values())


def confirmation_sources(request, receipt, lines):
    warehouse_direct = receipt.source_snapshot.get('warehouse_direct', False)
    sources = receipt.source_snapshot.get('task_sources')
    if not sources:
        context = load_tube_receipt_context(request, receipt.schedule_product_id, lock=True,
                                           exclude_receipt_id=receipt.pk, confirmation=True, warehouse_direct=warehouse_direct)
        yield context, lines, receipt.source_snapshot
        return
    by_plan = defaultdict(list)
    for line in lines:
        by_plan[line.input_snapshot['schedule_product_id']].append(line)
    if set(by_plan) != {s['schedule_product_id'] for s in sources}:
        raise PreconditionFailed('待收管材的原排产来源已变化，请核对原单。')
    for source in sources:
        plan_id = source['schedule_product_id']
        context = load_tube_receipt_context(request, plan_id, lock=True,
                                           exclude_receipt_id=receipt.pk, confirmation=True, warehouse_direct=warehouse_direct)
        if (str(context['task'].pk) != receipt.source_snapshot['production_task_id']
                or str(context['product'].pk) != source['product_line_id']):
            raise PreconditionFailed('待收管材所属生产任务或产品已变化。')
        for line in by_plan[plan_id]:
            fact = context['facts'].get(str(line.bom_line_id))
            if not fact or _group_id(context['task'].pk, fact) != line.input_snapshot['group_id']:
                raise PreconditionFailed('待收管材规格或加工要求已变化，请核对原单。')
        yield context, by_plan[plan_id], source
