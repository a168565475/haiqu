"""整单原材料领料。金工按实物和下料规格领整根，裁剪、车缝和装配按库存材料和原单位合领。"""
from collections import defaultdict
from decimal import Decimal, ROUND_CEILING
from uuid import NAMESPACE_URL, UUID, uuid5

from rest_framework.exceptions import ValidationError

from apps.access_control.workshop_scopes import filter_task_products, require_task_workshop
from apps.boms.models import BomLine
from apps.core.api.concurrency import require_matching_etag
from apps.inventory.public_stock_cutover import stock_write_transaction
from apps.inventory.public_stock_mode import public_issues_enabled
from apps.outsourcing.material_flow import lock_request
from apps.production_scheduling.models import ProductionScheduleProduct
from apps.production_tasks.models import ProductionTask
from apps.workshop_config.models import Workshop
from . import cutting_task
from .assembly_tubes import MemberRequest
from .catalog_requirements import catalog_requirement_rows
from .material_flow import pipe_requirement_rows
from .models import MaterialIssue, MaterialIssueAction, MaterialIssueAuditEvent, MaterialIssueStatus
from .scopes import DIRECT_ISSUE_PERMISSION, PLAN_WORKSHOP_NAMES, TASK_CATEGORIES, TASK_LABELS
from .services import (MaterialIssueConflict, _payload_hash, _record_event, confirm_issue,
                       create_issue, preview_issue, return_issue, submit_issue, update_issue)

SCOPE = 'TASK_METAL'
ORDER_FIELDS = ('required_quantity', 'internal_issued_quantity', 'outsourcing_issued_quantity', 'pending_issue_quantity', 'order_remaining')


def is_raw_task(issue):
    return issue.assembly_batch.get('kind') in TASK_CATEGORIES


def candidates(task, workshop_id, request, permission, *, scope=SCOPE):
    require_task_workshop(request, permission, task.pk, workshop_id, owner_id=request.employee.pk)
    category = TASK_CATEGORIES[scope]
    workshop_name = PLAN_WORKSHOP_NAMES[category]
    label = TASK_LABELS[category]
    workshop = Workshop.objects.filter(pk=workshop_id, name=workshop_name, status='ACTIVE').first()
    if workshop is None:
        raise ValidationError({'workshop_id': f'{label}整单领料须选择{workshop_name}。'})
    allowed = filter_task_products(task.products.all(), request, permission)
    plans = ProductionScheduleProduct.objects.filter(product_line__in=allowed, schedule__production_task=task,
        schedule__record_status='ACTIVE', removed_at__isnull=True, crafts__removed_at__isnull=True,
        crafts__craft_type_snapshot='INTERNAL', crafts__plan_category=category, crafts__craft__workshop_id=workshop_id,
    ).select_related('product_line').order_by('product_line__line_number', 'line_number', 'pk').distinct()
    if category == 'SEWING':
        from apps.outsourcing.sewing_assignments import internal_sewing_products
        plans = plans.filter(pk__in=internal_sewing_products().values('pk'))
    packaging = None
    if category == 'ASSEMBLY':
        from .task_packaging import packaging_rows
        packaging = packaging_rows(task, workshop)
    if not plans and packaging and not packaging['items']:
        reason = packaging['blockers'][0]['detail'] if packaging['blockers'] else '没有可用的包材需求。'
        raise ValidationError({'production_task_id': f'本任务尚无厂内装配计划，{reason}'})
    if not plans and not packaging:
        raise ValidationError({'production_task_id': f'当前任务没有可办理的厂内{label}计划。'})
    public = public_issues_enabled()
    external = {str(pk) for pk in BomLine.objects.filter(section__bom__production_task=task,
        section__bom__archived_at__isnull=True, raw_values__purchase_required=False).values_list('pk', flat=True)}
    if scope != SCOPE:
        if plans:
            data, sources = cutting_task.candidates(task, plans, public, external, scope=scope)
        else:
            # 包材按任务领取，原先没有厂内装配计划的任务也能单独领包材。
            data, sources = {'items': [], 'blockers': []}, {}
        if packaging:
            data['items'].extend(packaging['items'])
            data['blockers'].extend(packaging['blockers'])
            data['source_revision_hash'] = _payload_hash([sorted(sources), packaging['source_revision_hash']])
        return data, sources, {plan.product_line_id for plan in plans}
    groups = defaultdict(list)
    blockers = []
    for plan in plans:
        rows, errors = pipe_requirement_rows(task.pk, plan.product_line_id, public_stock=public)
        if public:
            catalog, extra = catalog_requirement_rows(task.pk, plan.product_line_id)
            rows.extend(catalog)
            errors.extend(e for e in extra if e.get('section_code') == 'PROFILE')
        blockers.extend(errors)
        for row in rows:
            snap = row['conversion_snapshot']
            if snap.get('kind') != 'PIPE' or snap['bom_line_id'] in external:
                continue
            pool = snap.get('public_identity', {}).get('identity_key') or row['stock_item_id']
            key = (pool, str(snap['raw_bar_length_m']), str(snap['cutting_length_mm']), str(snap['pieces_per_bar']),
                   tuple(row['part_names']), row['unit'])
            groups[key].append((plan, row))
    items, sources = [], {}
    for key, members in groups.items():
        signature = [(r['requirement_id'], r['conversion_snapshot'].get('source_revision_hash') or _payload_hash(r['conversion_snapshot'])) for _, r in members]
        group_id = str(uuid5(NAMESPACE_URL, _payload_hash([str(task.pk), key, signature])))
        item = dict(members[0][1], requirement_id=group_id, stock_mode='PUBLIC_V2' if public else 'LEGACY')
        for field in ORDER_FIELDS:
            item[field] = str(sum(Decimal(r.get(field, 0)) for _, r in members))
        # 各款看到的是同一个公共库存余额，不能叠加可领库存。
        item['max_issue_quantity'] = str(max(Decimal(r['max_issue_quantity']) for _, r in members))
        item['product_order_remaining'] = item['order_remaining']
        items.append(item)
        sources[group_id] = members
    data = {'items': items, 'blockers': blockers, 'source_revision_hash': _payload_hash(sorted(sources))}
    return data, sources, {plan.product_line_id for plan in plans}


def allocate(lines, available, sources):
    by_plan = defaultdict(list)
    selected = []
    pool_requests = defaultdict(Decimal)
    for line in lines:
        key, qty = str(line['requirement_id']), line['requested_quantity']
        item = available.get(key)
        if not item:
            raise MaterialIssueConflict('管材或下料规格已变化，请刷新后重新选择。')
        cuts = Decimal(item['conversion_snapshot']['pieces_per_bar'])
        if qty % cuts:
            raise ValidationError({'lines': '管材按整根领取，请重新填写根数。'})
        remaining = qty // cuts
        snapshot = item['conversion_snapshot']
        pool = (snapshot.get('public_identity', {}).get('identity_key') or item['stock_item_id'], snapshot['raw_bar_length_m'])
        pool_requests[pool] += remaining
        if pool_requests[pool] * cuts > Decimal(item['max_issue_quantity']):
            raise ValidationError({'lines': f"{item['material_name']}的整单领取根数超过当前可领库存。"})
        origins = []
        for index, (plan, row) in enumerate(sources[key]):
            # 以整根依次抵用各 BOM 的剩余用量，超需求部分沿用领料页的超领确认。
            need = (Decimal(row['order_remaining']) / cuts).to_integral_value(rounding=ROUND_CEILING)
            take = remaining if index == len(sources[key]) - 1 else min(remaining, need)
            if take:
                by_plan[plan].append({'requirement_id': UUID(row['requirement_id']), 'requested_quantity': take * cuts})
                origins.append(row['requirement_id'])
                remaining -= take
            if not remaining:
                break
        # 没有分摊到本次领取的款也属于整单订单量，保存当时的需求用于仓库核对。
        untouched = [r for _, r in sources[key] if r['requirement_id'] not in origins]
        selected.append({'id': key, 'origins': origins, 'quantity': str(qty),
                         'other_demand': {field: str(sum(Decimal(r.get(field, 0)) for r in untouched)) for field in ORDER_FIELDS}})
    return by_plan, selected


def _assembly_set_counts(data, saved, selected, available):
    """只保留本单所选管材和车缝款色的参考数。款色名称取自领料范围。"""
    counts = data.get('assembly_set_counts', saved.get('assembly_set_counts'))
    if counts is None:
        return None
    parts = {}
    has_pipe = False
    for line in selected:
        row = available[line['id']]
        if row['line_type'] != 'SEMI':
            continue
        snapshot = row['conversion_snapshot']
        kind = snapshot.get('public_identity', {}).get('identity_snapshot', {}).get('semi_kind') or row.get('component_kind')
        if kind == 'PIPE' or snapshot.get('kind') == 'SEMI_PIPE_PIECES':
            has_pipe = True
        elif kind in ('SEWN_PART', '', None) and row.get('product_color_option'):
            option = row['product_color_option']
            parts[option['id']] = option['label']
    # 旧客户端只修改明细时，移除已取消的组，不能让其余已保存的参考数量丢失。
    explicit = 'assembly_set_counts' in data
    if explicit and counts.get('pipe') is not None and not has_pipe:
        raise ValidationError({'assembly_set_counts': '请先选择本次领取的管材。'})
    sewing = []
    for row in counts.get('sewing', []):
        key = str(row['product_line_id'])
        if key in parts:
            sewing.append({'product_line_id': key, 'label': parts[key], 'count': row['count']})
        elif explicit:
            raise ValidationError({'assembly_set_counts': '请按本次已选车缝部位的产品颜色填写数量。'})
    return {'pipe': counts.get('pipe') if has_pipe else None, 'sewing': sewing}


def _sewing_set_counts(data, saved, inputs, available, field, line_type):
    counts = data.get(field, saved.get(field))
    if counts is None:
        return None
    # 只认可这次所选辅料、裁片实际适用的产品行，名称以厂内排产为准。
    labels = {}
    for line in inputs:
        item = available.get(str(line['requirement_id']))
        if not item:
            raise MaterialIssueConflict('材料或排产来源已变化，请刷新后重新选择。')
        if line_type and item['line_type'] != line_type:
            continue
        for option in item['product_color_options']:
            labels[option['id']] = option['label']
    result = []
    for row in counts:
        key = str(row['product_line_id'])
        if key in labels:
            result.append({'product_line_id': key, 'label': labels[key], 'count': row['count']})
        elif field in data:
            group = {'RAW': '辅料', 'SEMI': '裁片', None: '辅料或裁片'}[line_type]
            raise ValidationError({field: f'请选择与本次车缝{group}对应的产品颜色。'})
    return result


@stock_write_transaction
def save(data, request, *, current=None, warehouse_direct=False):
    actor = request.employee
    scope = current.assembly_batch['kind'] if current else data['issue_scope']
    task_id = data.get('production_task_id', current.production_task_id if current else None)
    workshop_id = data.get('workshop_id', current.workshop_id if current else None)
    if current and (task_id != current.production_task_id or workshop_id != current.workshop_id):
        raise ValidationError('整单领料申请的生产任务和车间不能更换。')
    permission = 'material_issues.change_materialissue' if current else 'material_issues.add_materialissue'
    if warehouse_direct:
        permission = DIRECT_ISSUE_PERMISSION
    require_task_workshop(request, permission, task_id, workshop_id, owner_id=current.created_by_employee_id if current else actor.pk)
    fingerprint = _payload_hash(data)
    if current is None:
        lock_request(f'{TASK_CATEGORIES[scope].lower()}_task_issue', data['client_request_id'])
        existing = MaterialIssue.objects.filter(client_request_id=data['client_request_id']).first()
        if existing:
            if warehouse_direct:
                raise MaterialIssueConflict('本次发料标识已被使用，请核对原单。')
            if existing.created_by_employee_id == actor.pk and existing.assembly_batch.get('request_hash') == fingerprint:
                return existing
            raise MaterialIssueConflict('本次提交标识已用于另一份领料申请。')
    try:
        task = ProductionTask.objects.select_for_update().get(pk=task_id)
    except ProductionTask.DoesNotExist as exc:
        raise ValidationError({'production_task_id': '生产任务不存在，请刷新作业计划。'}) from exc
    options, sources, _ = candidates(task, workshop_id, request, permission, scope=scope)
    header = {k: data[k] for k in ('production_task_id', 'workshop_id', 'recipient_workshop_employee_id', 'issue_at', 'remark', 'reference_set_count') if k in data}
    if current:
        root = update_issue(issue_id=current.pk, validated_data=dict(header), actor_employee=actor, request=request)
    else:
        root = create_issue(validated_data=dict(header, client_request_id=data['client_request_id']), actor_employee=actor,
                            request=request, raw_task_header=True, warehouse_direct=warehouse_direct)
    inputs = data.get('lines')
    if inputs is None:
        inputs = [{'requirement_id': r['id'], 'requested_quantity': Decimal(r['quantity']),
                   'source_kind': r.get('source_kind', 'STOCK')} for r in root.assembly_batch.get('lines', [])]
    available = {r['requirement_id']: r for r in options['items']}
    sewing_counts = piece_counts = None
    if scope == 'TASK_SEWING':
        # 新单按辅料、裁片独立保存。只有单个数组的旧单仍在两类明细间共享。
        saved = root.assembly_batch
        piece_counts = _sewing_set_counts(data, saved, inputs, available, 'sewing_piece_set_counts', 'SEMI')
        sewing_counts = _sewing_set_counts(data, saved, inputs, available, 'sewing_set_counts',
                                           'RAW' if piece_counts is not None else None)
    if scope == SCOPE:
        by_plan, selected = allocate(inputs, available, sources)
    else:
        by_plan, selected = cutting_task.allocate(inputs, available, sources, sewing_counts=sewing_counts,
                                                  piece_counts=piece_counts)
    counts = _assembly_set_counts(data, root.assembly_batch, selected, available) if scope == 'TASK_ASSEMBLY' else None
    previous = {m.product_line_id: m for m in root.assembly_members.all()}
    members = []
    header = {k: getattr(root, k) for k in ('production_task_id', 'workshop_id', 'recipient_workshop_employee_id', 'issue_at', 'remark')}
    for plan, lines in by_plan.items():
        # 包材不分摊到某一款，作为同一装配单的整单成员参与审核和出库。
        product_id = plan.product_line_id if plan else None
        payload = dict(header, product_line_id=product_id, lines=lines)
        member = previous.pop(product_id, None)
        if member:
            member = update_issue(issue_id=member.pk, validated_data=payload, actor_employee=actor, request=MemberRequest(request, member))
        else:
            if plan:
                payload.update(plan_category=TASK_CATEGORIES[scope], schedule_product_id=plan.pk)
            else:
                payload['issue_scope'] = 'TASK_PACKAGING'
            payload['client_request_id'] = uuid5(root.pk, str(plan.pk) if plan else 'TASK_PACKAGING')
            member = create_issue(validated_data=payload, actor_employee=actor, request=request, warehouse_direct=warehouse_direct)
            member.assembly_root = root
            member.save(update_fields=['assembly_root'])
        members.append(str(member.pk))
    for removed in previous.values():
        if removed.lines.exists():
            update_issue(issue_id=removed.pk, validated_data={'lines': []}, actor_employee=actor, request=MemberRequest(request, removed))
    root.assembly_batch = {'kind': scope, 'members': members, 'lines': selected,
                           'request_hash': root.assembly_batch.get('request_hash', fingerprint)}
    if counts is not None:
        root.assembly_batch['assembly_set_counts'] = counts
    if sewing_counts is not None:
        root.assembly_batch['sewing_set_counts'] = sewing_counts
    if piece_counts is not None:
        root.assembly_batch['sewing_piece_set_counts'] = piece_counts
    root.save(update_fields=['assembly_batch'])
    return root


def current_members(root):
    return root.assembly_members.filter(pk__in=root.assembly_batch['members']).order_by('pk')


@stock_write_transaction
def apply_action(issue, action, *, request, **kwargs):
    actor = request.employee
    confirm_id = kwargs.get('request_id')
    if confirm_id:
        lock_request('material_issue_confirm', confirm_id)
        if MaterialIssueAuditEvent.objects.filter(request_id=confirm_id).exists():
            return confirm_issue(issue_id=issue.pk, request_id=confirm_id, actor_employee=actor, request=request)
    root = MaterialIssue.objects.select_for_update().get(pk=issue.pk)
    permission = 'submit' if action is submit_issue else 'review'
    require_task_workshop(request, f'material_issues.{permission}_materialissue', root.production_task_id, root.workshop_id,
                         owner_id=root.created_by_employee_id, legacy_global='material_issues.view_all_materialissue')
    require_matching_etag(request, root)
    members = list(current_members(root))
    category = TASK_CATEGORIES[root.assembly_batch['kind']]
    if not members:
        raise ValidationError({'lines': f'请选择{TASK_LABELS[category]}材料并填写领取数量。' if category != 'METAL' else '请至少选择一种管材，填写领取根数。'})
    for member in members:
        payload = {'request_id': uuid5(confirm_id, str(member.pk))} if action is confirm_issue else kwargs
        updated = action(issue_id=member.pk, actor_employee=actor, request=MemberRequest(request, member), **payload)
    return finish_task_action(root, updated, actor, action, confirm_id, reason=kwargs.get('reason', ''))


def finish_task_action(root, updated, actor, action, confirm_id, *, reason=''):
    category = TASK_CATEGORIES[root.assembly_batch['kind']]
    root.status = updated.status
    if category != 'METAL' and action is confirm_issue:
        root.assembly_batch['issued_amounts'] = cutting_task.order_amounts(root)
    root.submitted_by_employee_id, root.submitted_at = updated.submitted_by_employee_id, updated.submitted_at
    root.issued_by_employee_id, root.issued_at = updated.issued_by_employee_id, updated.issued_at
    root.updated_by_employee = actor
    root.version += 1
    root.save()
    event = {submit_issue: MaterialIssueAction.SUBMITTED, return_issue: MaterialIssueAction.RETURNED,
             confirm_issue: MaterialIssueAction.ISSUED}[action]
    _record_event(root, event, actor, reason=reason, request_id=confirm_id,
                  request_hash=_payload_hash({'issue_id': root.pk, 'request_id': confirm_id}) if confirm_id else '',
                  snapshot_extra={f'{category.lower()}_task_members': root.assembly_batch['members']})
    if action is confirm_issue:
        from .notification_events import issue_issued
        issue_issued(root, actor)
    elif action is submit_issue:
        from apps.wecom.workshop_notifications import issue_submitted
        issue_submitted(root, actor)
    return root


def source_key(root, member, requirement_id):
    if member.issue_scope == 'TASK_PACKAGING':
        return str(requirement_id)
    if root.assembly_batch['kind'] != SCOPE:
        return cutting_task.source_key(member.product_line_id, requirement_id)
    return str(requirement_id)


def merged_lines(root, by_source):
    by_unit = root.assembly_batch['kind'] != SCOPE
    if by_unit:
        amounts = root.assembly_batch.get('issued_amounts') or cutting_task.order_amounts(root)
    if root.status == MaterialIssueStatus.PENDING_REVIEW:
        # 单款预检排除了自己的占用。合单查看时也要排除同单其他款的占用。
        by_pool, by_member = defaultdict(Decimal), defaultdict(Decimal)
        unit_pools = {source: group['pool'] for group in root.assembly_batch['lines'] if not group.get('packaging')
                         for source in group['origins']} if by_unit else {}
        # 包材只有一份整单额度，沿用子单已核算的待审占用与库存上限。
        for source, part in by_source.items():
            if by_unit and source not in unit_pools:
                continue
            snap = part['conversion_snapshot']
            pool = unit_pools[source] if by_unit else (
                snap.get('public_identity', {}).get('identity_key') or snap.get('raw_material_id'), snap['raw_bar_length_m'])
            part['_stock_pool'] = pool
            cuts = Decimal(snap['pieces_per_bar']) if snap.get('kind') == 'PIPE' else 1
            quantity = Decimal(part['requested_quantity']) / cuts if by_unit else Decimal(part['bar_count'])
            by_pool[pool] += quantity
            by_member[pool, part['_member_id']] += quantity
        for source, part in by_source.items():
            if by_unit and source not in unit_pools:
                continue
            pool = part.pop('_stock_pool')
            sibling_pieces = by_pool[pool] - by_member[pool, part['_member_id']]
            if part['conversion_snapshot'].get('kind') == 'PIPE':
                sibling_pieces *= Decimal(part['conversion_snapshot']['pieces_per_bar'])
            pending_key = 'public_pending_quantity' if root.stock_mode == 'PUBLIC_V2' else 'pending_stock_quantity'
            if part.get(pending_key) is not None:
                pending = max(Decimal(part[pending_key]) - sibling_pieces, 0)
                part[pending_key] = str(pending)
                part['max_issue_quantity'] = str(max(Decimal(part['available_stock']) - pending, 0))
            elif part.get('max_issue_quantity') is not None:
                part['max_issue_quantity'] = str(min(Decimal(part['available_stock']), Decimal(part['max_issue_quantity']) + sibling_pieces))
    rows = []
    for index, group in enumerate(root.assembly_batch['lines'], 1):
        parts = [by_source[source] for source in group['origins']]
        row = dict(parts[0], id=group['id'], line_id=group['id'], requirement_id=group['id'],
                   line_number=index, requested_quantity=group['quantity'])
        row.pop('_member_id')
        if group.get('semi'):
            row.update(color=group['color'], source_kind=group['source_kind'])
            if group.get('tube_components'):
                row.update(amounts[group['id']])
        elif by_unit and not group.get('packaging'):
            row.update(amounts[group['id']], color=group['color'], specification=group['specification'])
        fields = ['issued_quantity', 'returned_quantity']
        if not by_unit:
            fields.extend(ORDER_FIELDS)
        if row['conversion_snapshot'].get('kind') == 'PIPE':
            fields.extend(('bar_count', 'meters'))
        for field in fields:
            if all(p.get(field) is not None for p in parts):
                row[field] = str(sum((Decimal(p[field]) for p in parts), Decimal(group.get('other_demand', {}).get(field, 0))))
        # 仅旧库分库区余额可以累加，多款管材使用的是同一份公共库存。
        if group.get('semi') and not group.get('tube_components') and len(parts) > 1:
            for field in ('available_stock', 'max_issue_quantity', 'pending_issue_quantity'):
                if all(p.get(field) is not None for p in parts):
                    row[field] = str(sum(Decimal(p[field]) for p in parts))
        elif by_unit and root.status == MaterialIssueStatus.ISSUED:
            for field in ('available_stock', 'max_issue_quantity'):
                if all(p.get(field) is not None for p in parts):
                    row[field] = str(min(Decimal(p[field]) for p in parts))
        for field in ('batch_allocations', 'public_stock_allocations'):
            row[field] = [allocation for p in parts for allocation in p.get(field, [])]
        if row.get('issued_quantity') is not None and 'returned_quantity' in row:
            row['net_issued_quantity'] = str(Decimal(row['issued_quantity']) - Decimal(row['returned_quantity']))
        if all('stock_before' in p and 'stock_after' in p for p in parts):
            row['stock_before'] = str(max(Decimal(p['stock_before']) for p in parts))
            row['stock_after'] = str(min(Decimal(p['stock_after']) for p in parts))
        rows.append(row)
    return rows


def preview(root):
    errors, by_source = [], {}
    for member in current_members(root):
        data = preview_issue(member)
        errors.extend(data['errors'])
        ids = {str(line.id): line for line in member.lines.all()}
        for row in data['lines']:
            line = ids[row['line_id']]
            by_source[source_key(root, member, line.requirement_id or line.semi_requirement_id or line.semi_finished_balance_id)] = dict(
                row, _member_id=member.pk, requested_quantity=str(line.requested_quantity))
    rows = merged_lines(root, by_source)
    return {'can_confirm': bool(rows) and not errors and root.status == MaterialIssueStatus.PENDING_REVIEW,
            'errors': errors, 'lines': rows}
