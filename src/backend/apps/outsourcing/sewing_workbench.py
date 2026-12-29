"""车缝外协工作台，以委外总单为一个跟进对象。"""
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.db.models import F, Prefetch

from apps.access_control.resource_scopes import filter_crafts
from .models import TubeOutsourcingInput, TubeOutsourcingLine, TubePlanReceiptLine
from .sewing_assignments import unassigned_sewing_products
from .tube_selectors import VIEW_PERMISSION, powder_crafts, saved_orders_for_permission, visible_products


SEND = ('send', 'late_send', 'today_send', 'partial')
RETURN = ('working', 'soon', 'today', 'overdue', 'upcoming')
RETURN_REMINDER_DAYS = 3
URGENT_LIMIT = 6


def visible_sewing_orders(request):
    visible = saved_orders_for_permission(request, VIEW_PERMISSION)
    # 与详情页 require_saved_order_access 同时检查原单和工艺范围。
    return filter_crafts(visible, request, VIEW_PERMISSION).filter(
        plan__isnull=True, craft__outsourcing_code='SEWING').exclude(status='CANCELLED')


def unordered_tasks(request, today):
    """该开还没开外协单的任务，计划车缝回货日早的在前；可见范围和可开单状态与新建外发单一致。"""
    crafts = powder_crafts(request, VIEW_PERMISSION, category='cutting').filter(outsourcing_code='SEWING')
    visible = visible_products(request, VIEW_PERMISSION, category='cutting', crafts=crafts)
    return unordered_rows(unassigned_sewing_products().filter(pk__in=visible.order_by().values('pk')), today)


def unordered_rows(products, today):
    """没开单的产品按任务并成一行；late 是已过计划车缝回货日的张数。车缝和丝印共用。"""
    products = products.filter(product_line__production_task__status__in=('READY', 'IN_PRODUCTION'),
    ).order_by('sewing_return_date', 'product_line__line_number', 'pk').values(
        'pk', 'sewing_return_date', 'product_line__product_name_snapshot', 'product_line__production_task_id',
        'product_line__production_task__task_number', 'product_line__production_task__delivery_date')
    tasks = {}
    for row in products:
        task = tasks.setdefault(row['product_line__production_task_id'], {
            'task_id': row['product_line__production_task_id'],
            'task_number': row['product_line__production_task__task_number'],
            'delivery_date': row['product_line__production_task__delivery_date'],
            'sewing_return_date': row['sewing_return_date'], 'schedule_product_id': row['pk'],
            'product_count': 0, 'names': {}})
        task['product_count'] += 1
        task['names'][row['product_line__product_name_snapshot']] = None
    rows = sorted(({**task, 'products': '、'.join(task.pop('names'))} for task in tasks.values()),
                  key=lambda task: (task['sewing_return_date'], task['task_number']))
    return {'late': sum(task['sewing_return_date'] < today for task in rows), 'tasks': rows}


def shipment_rows(order_ids, period=None):
    # 新车缝总单发的是裁片；旧批次发的是原加工明细。
    active = {'order__actions__kind': 'DISPATCH', 'order__status__in': ('PROCESSING', 'COMPLETED')}
    if period:
        active['order__actions__actual_dispatch_date__range'] = period
    for model in (TubeOutsourcingInput, TubeOutsourcingLine):
        yield model.objects.filter(order__plan_id__in=order_ids, **active).annotate(root=F('order__plan_id')).order_by()


def receipt_lines(order_ids, period=None):
    filters = {'receipt__order_id__in': order_ids, 'received_quantity__gt': 0}
    if period:
        filters['receipt__receipt_date__range'] = period
    yield from TubePlanReceiptLine.objects.filter(receipt__voided_at__isnull=True, **filters).order_by().values_list(
        'receipt__order_id', 'order_line_id', 'order_line__factory_id', 'order_line__factory__name',
        'order_line__snapshot__unit', 'received_quantity', 'receipt_id', 'receipt__receipt_date').iterator()


def quantity_row(name, factory, unit, target, actual):
    return {'name': name, 'factory_name': factory, 'unit': unit, 'target': str(target),
            'actual': str(actual), 'remaining': str(max(target - actual, 0))}


def return_flags(due, today):
    days = (due - today).days
    flags = {'working'}
    if days < 0:
        flags.add('overdue')
    elif days == 0:
        flags.add('today')
    elif days <= RETURN_REMINDER_DAYS:
        flags.add('soon')
    if 0 <= days < 7:
        flags.add('upcoming')
    return flags


def open_orders(request, today, *, for_dispatch=False):
    lines = TubeOutsourcingLine.objects.select_related('factory').only(
        'order_id', 'component_identity', 'quantity', 'snapshot', 'expected_return_date', 'factory__name')
    orders = list(visible_sewing_orders(request).exclude(status='COMPLETED')
        .select_related('product_line__production_task', 'sewing_group').prefetch_related(Prefetch('lines', queryset=lines))
        .annotate(piece_inputs=F('source_snapshot__sewing_inputs')).only(
            'order_number', 'sewing_group__order_number', 'is_plan', 'planned_dispatch_date', 'expected_return_date',
            'product_line__product_name_snapshot', 'product_line__production_task__task_number'))
    ids = [order.pk for order in orders]
    sent, received = Counter(), Counter()
    last_send, last_return = {}, {}
    for shipments in shipment_rows(ids):
        for root, factory, component, quantity, day in shipments.values_list(
                'root', 'factory_id', 'component_identity', 'quantity', 'order__actions__actual_dispatch_date').iterator():
            sent[root, factory, str(component)] += quantity
            last_send[root] = max(day, last_send.get(root, day))
    for root, line_id, _, _, _, quantity, _, day in receipt_lines(ids):
        received[line_id] += quantity
        last_return[root] = max(day, last_return.get(root, day))

    for order in orders:
        materials, parts = [], []
        for line in order.lines.all():
            snapshot = line.snapshot
            factory = snapshot.get('factory_name') or line.factory.name
            unit = snapshot.get('unit') or '套'  # 历史裁片整套外发流程。
            name = snapshot.get('part_name') or ''
            sent_to_part = 0
            if order.piece_inputs:
                for piece in snapshot.get('pieces', []):
                    actual = sent[order.pk, line.factory_id, piece['component_identity']]
                    target = line.quantity * piece['pieces_per_part']
                    if target > actual:
                        materials.append(quantity_row(piece['part_name'], factory, piece.get('unit') or '片', target, actual))
                    sent_to_part += actual
            else:
                sent_to_part = sent[order.pk, line.factory_id, str(line.component_identity)]
                if line.quantity > sent_to_part:
                    materials.append(quantity_row(name, factory, unit, line.quantity, sent_to_part))
            # 部位应回沿用总单完工口径。新总单可以分次发裁片，不能用裁片数减部位实收数。
            expected = int(Decimal(snapshot['order_required']))
            if (sent_to_part or received[line.pk]) and received[line.pk] < expected:
                parts.append({**quantity_row(name, factory, unit, expected, received[line.pk]),
                    'expected_return_date': line.expected_return_date or order.expected_return_date})

        flags = set()
        if materials:
            flags.add('send')
            if order.planned_dispatch_date < today:
                flags.add('late_send')
            elif order.planned_dispatch_date == today:
                flags.add('today_send')
            if order.pk in last_send:
                flags.add('partial')
        for due in {part['expected_return_date'] for part in parts}:
            flags.update(return_flags(due, today))
        if flags:
            yield flags, {'id': order.pk, 'order_number': order.public_order_number, 'is_plan': order.is_plan,
                'task_number': order.product_line.production_task.task_number,
                'product_name': order.product_line.product_name_snapshot,
                'planned_dispatch_date': order.planned_dispatch_date, 'expected_return_date': order.expected_return_date,
                'last_dispatch_date': last_send.get(order.pk), 'last_receipt_date': last_return.get(order.pk),
                'factories': sorted({row['factory_name'] for row in (materials if for_dispatch else parts)}),
                'materials': materials, 'parts': parts}


def urgent_rows(order, today):
    """一张总单可能同时欠发料和欠回货，到期的各列一行。"""
    base = {key: order[key] for key in ('id', 'order_number', 'task_number', 'product_name')}
    if order['materials'] and order['planned_dispatch_date'] <= today:
        yield {**base, 'action': 'send', 'date': order['planned_dispatch_date'],
               'factories': sorted({row['factory_name'] for row in order['materials']})}
    due = [part for part in order['parts'] if part['expected_return_date'] <= today]
    if due:
        yield {**base, 'action': 'return', 'date': min(part['expected_return_date'] for part in due),
               'factories': sorted({part['factory_name'] for part in due})}


def overview(request, today):
    urgent = []
    counts = dict.fromkeys([*SEND, *RETURN[:-1]], 0)
    upcoming = Counter()
    for flags, order in open_orders(request, today):
        for key in flags - {'upcoming'}:
            counts[key] += 1
        urgent.extend(urgent_rows(order, today))
        upcoming.update({part['expected_return_date'] for part in order['parts']
            if 0 <= (part['expected_return_date'] - today).days < 7})
    urgent.sort(key=lambda row: (row['date'], row['task_number'], row['order_number'], row['action']))
    return {'as_of': today, 'counts': counts, 'urgent': urgent[:URGENT_LIMIT],
            'unordered': unordered_tasks(request, today), 'upcoming': [
        {'date': day, 'count': upcoming[day]} for day in (today + timedelta(days=i) for i in range(7))]}


def workbench_items(request, today, category, day):
    sending = category in SEND
    rows = []
    for flags, row in open_orders(request, today, for_dispatch=sending):
        if category not in flags:
            continue
        if not sending:
            parts = [part for part in row['parts'] if category in return_flags(part['expected_return_date'], today)
                     and (day is None or part['expected_return_date'] == day)]
            if not parts:
                continue
            row.update(parts=parts, expected_return_date=min(part['expected_return_date'] for part in parts),
                       factories=sorted({part['factory_name'] for part in parts}))
        rows.append(row)
    due = 'planned_dispatch_date' if sending else 'expected_return_date'
    return sorted(rows, key=lambda row: (row[due], row['task_number'], row['order_number']))


def quantity_totals(totals):
    return [{'unit': unit, 'quantity': str(value)} for unit, value in sorted(totals.items())]


def activity(request, today, period):
    start_month = {'month': today.month, 'quarter': (today.month - 1) // 3 * 3 + 1, 'year': 1}[period]
    start = today.replace(month=start_month, day=1)
    ids = visible_sewing_orders(request).order_by().values('pk')
    sent_orders, sent_factories = set(), set()
    for shipments in shipment_rows(ids, (start, today)):
        for root, factory in shipments.values_list('root', 'factory_id').distinct().iterator():
            sent_orders.add(root)
            sent_factories.add(factory)
    factories, returns, events = {}, set(), set()
    totals = Counter()
    for root, _, factory, name, unit, quantity, event, _ in receipt_lines(ids, (start, today)):
        returns.add(root)
        events.add(event)
        group = factories.setdefault(factory, {'id': factory, 'name': name, 'orders': set(), 'totals': Counter()})
        group['orders'].add(root)
        group['totals'][unit or '套'] += quantity
        totals[unit or '套'] += quantity
    ranked = [{'id': f['id'], 'name': f['name'], 'order_count': len(f['orders']), 'quantities': quantity_totals(f['totals'])}
              for f in factories.values()]
    # 有多个单位时不把件、套相加排名，改按有回货的单数排序。
    ranked.sort(key=lambda f: (-(int(f['quantities'][0]['quantity']) if len(totals) == 1 else f['order_count']), f['name'], str(f['id'])))
    return {'start_date': start, 'end_date': today, 'dispatch_orders': len(sent_orders),
            'dispatch_factories': len(sent_factories), 'receipt_orders': len(returns),
            'receipt_factories': len(ranked), 'receipt_events': len(events), 'factories': ranked, 'quantities': quantity_totals(totals)}
