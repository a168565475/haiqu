"""按预计回货日选单，以当期末有效发货、实收和加工点交接凭证复算履约。"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.utils import timezone

from apps.outsourcing.models import (
    OutsourcingFactoryAllocation, OutsourcingReturnLine, TubeOutsourcingInput, TubeOutsourcingLine,
)
from apps.outsourcing.sewing_groups import visible_group_plans
from apps.outsourcing.sewing_workbench import receipt_lines, shipment_rows
from apps.outsourcing.tube_kinds import output_unit
from apps.outsourcing.unified_selectors import unified_order_sources
from apps.production_tasks.dashboard import decimal_string, source_context, source_permissions
from .inspection_external import original_and_tube

PAGE_SIZE = 20


@dataclass
class _Part:
    due: date
    target: Decimal
    unit: str
    receipts: Counter = field(default_factory=Counter)
    transferred: int = 0


@dataclass
class _Order:
    pk: object
    number: str
    task_number: str
    kind: str
    due: date
    first_dispatch: date | None = None
    factories: dict = field(default_factory=dict)
    parts: dict = field(default_factory=dict)
    unknown: bool = False
    has_receipt: bool = False

    def receive(self, line, day, amount, *, transfer=False):
        self.has_receipt = True
        if line not in self.parts:
            self.unknown = True
            return
        part = self.parts[line]
        part.receipts[day] += amount
        if transfer:
            part.transferred += amount


def _originals(rows, end):
    # 老外发“已完成”是结清状态，回齐时间只看每条加工分配的累计回货。
    orders = {pk: _Order(pk, number, task, 'ORIGINAL', due, dispatch)
              for pk, number, task, due, dispatch in rows.order_by().values_list(
                  'pk', 'order_number', 'schedule__production_task__task_number',
                  'delivery_date', 'dispatch_record__dispatch_date').distinct()}
    if not orders:
        return []
    path = 'processing_item__order_product__order_id'
    allocations = OutsourcingFactoryAllocation.objects.filter(**{path + '__in': orders})
    for pk, order_id, factory, name, saved_name, target, unit in allocations.order_by().values_list(
            'pk', path, 'factory_id', 'factory__name', 'factory_snapshot__name', 'allocated_quantity', 'processing_item__unit_snapshot'):
        order = orders[order_id]
        if target > 0:
            order.parts[pk] = _Part(order.due, target, unit)
            order.factories[factory] = saved_name or name
    lines = OutsourcingReturnLine.objects.filter(return_record__order_id__in=orders, return_record__return_date__lte=end)
    for pk, line, day, quantity, factory, assigned in lines.order_by().values_list(
            'return_record__order_id', 'allocation_id', 'return_record__return_date', 'returned_quantity',
            'return_record__factory_id', 'allocation__factory_id'):
        order = orders[pk]
        if factory and assigned != factory:
            order.unknown = True
        else:
            order.receive(line, day, quantity)
    return list(orders.values())


def _tube_orders(request, rows, end):
    # 统一列表已按可见组员选好代表单。展开时只读取同一权限内的成员，发货子单不再计单。
    groups = {}
    by_plan = {}
    for pk, root, number, public, task, due in rows.order_by().values_list(
            'pk', 'sewing_group_id', 'order_number', 'sewing_group__order_number',
            'product_line__production_task__task_number', 'expected_return_date').distinct():
        order = _Order(pk, public or number, task, 'TUBE', due)
        groups[root or pk] = by_plan[pk] = order
    if not groups:
        return []
    members = visible_group_plans(request).filter(sewing_group_id__in=groups, is_plan=True).exclude(status='CANCELLED')
    for pk, root in members.values_list('pk', 'sewing_group_id'):
        by_plan[pk] = groups[root]

    # 总单逐部位按冻结 BOM 应回量，独立原单按实发数量。不能用一款多收抵另一款短收。
    parts = TubeOutsourcingLine.objects.filter(order_id__in=by_plan).order_by()
    for pk, plan_id, factory, name, saved_name, due, quantity, unit, required, is_plan, kind in parts.values_list(
            'pk', 'order_id', 'factory_id', 'factory__name', 'snapshot__factory_name', 'expected_return_date', 'quantity',
            'snapshot__unit', 'snapshot__order_required', 'order__is_plan', 'order__source_kind'):
        order = by_plan[plan_id]
        order.factories[factory] = saved_name or name
        try:
            target = Decimal(str(required)) if is_plan else Decimal(quantity)
        except InvalidOperation:
            order.unknown = True
            continue
        if not target.is_finite() or target <= 0:
            order.unknown = True
            continue
        order.parts[pk] = _Part(due or order.due, target, unit or output_unit(kind))

    period = (date.min, end)
    for sent in shipment_rows(list(by_plan), period):
        for plan_id, factory, name, day in sent.values_list(
                'root', 'factory_id', 'factory__name', 'order__actions__actual_dispatch_date').distinct():
            order = by_plan[plan_id]
            order.factories.setdefault(factory, name)
            order.first_dispatch = min(order.first_dispatch or day, day)
    # 沿用车缝工作台的有效回货过滤，剔除已撤销凭证，按更正后的业务日期重算。
    for plan_id, line, _, _, _, amount, _, day in receipt_lines(list(by_plan), period):
        by_plan[plan_id].receive(line, day, amount)
    # 丝印直接交给下一加工点也计入交付，和 plan_quantities 一致，按实发日截断。
    transfers = TubeOutsourcingInput.objects.filter(
        print_order_line__order_id__in=by_plan, print_order_line__order__source_snapshot__screen_print_pieces=True,
        order__status__in=['PROCESSING', 'COMPLETED'], order__actions__kind='DISPATCH',
        order__actions__actual_dispatch_date__lte=end)
    for plan_id, line, quantity, day in transfers.order_by().values_list(
            'print_order_line__order_id', 'print_order_line_id', 'quantity', 'order__actions__actual_dispatch_date'):
        by_plan[plan_id].receive(line, day, quantity, transfer=True)
    return list(groups.values())


def _evaluate(order, end, period_closed):
    remaining, late_days, latest, completed = False, 0, None, None
    missed_cutoff = False
    quantities = defaultdict(Counter)
    for part in order.parts.values():
        total, reached = Decimal(0), None
        for day, amount in sorted(part.receipts.items()):
            total += amount
            latest = max(latest or day, day)
            if total >= part.target and not reached:
                reached = day
        if reached:
            completed = max(completed or reached, reached)
        else:
            remaining = True
            if part.due == end and period_closed:
                missed_cutoff = True
        late_days = max(late_days, ((reached or end) - part.due).days)
        quantities[part.unit].update(target=part.target, received=total - part.transferred,
                                     transferred=part.transferred, missing=max(0, part.target - total))

    if not order.has_receipt and not order.first_dispatch:
        return None
    if order.unknown or not order.parts:
        status = 'UNKNOWN'
    elif remaining:
        status = 'OVERDUE' if late_days or missed_cutoff else 'DUE_TODAY'
    else:
        status = 'LATE_RETURNED' if late_days else 'ON_TIME'
    factory_id = next(iter(order.factories)) if len(order.factories) == 1 else None
    return {
        'task_number': order.task_number, 'id': str(order.pk), 'number': order.number, 'record_type': order.kind,
        'factory_id': str(factory_id) if factory_id else None, 'factory_name': order.factories.get(factory_id),
        'factory_count': len(order.factories), 'due': order.due.isoformat(), 'status': status,
        'first_dispatch': order.first_dispatch.isoformat() if order.first_dispatch else None,
        'last_delivery': latest.isoformat() if latest else None,
        'fulfilled_on': completed.isoformat() if status in ('ON_TIME', 'LATE_RETURNED') else None,
        'late_days': late_days if status != 'UNKNOWN' else None,
        'quantities': [{'unit': unit, **{key: decimal_string(value) for key, value in totals.items()}}
                       for unit, totals in sorted(quantities.items())] if status != 'UNKNOWN' else [],
    }


def _summary(items):
    counts = Counter(item['status'] for item in items)
    eligible = counts['ON_TIME'] + counts['OVERDUE'] + counts['LATE_RETURNED']
    rate = (Decimal(counts['ON_TIME'] * 100) / eligible).quantize(Decimal('.01'), rounding=ROUND_HALF_UP) if eligible else None
    return {
        'orders': len(items), 'eligible': eligible, 'unknown': counts['UNKNOWN'], 'on_time': counts['ON_TIME'],
        'on_time_rate': str(rate) if rate is not None else None, 'due_today': counts['DUE_TODAY'],
        'overdue': counts['OVERDUE'] + counts['LATE_RETURNED'], 'overdue_open': counts['OVERDUE'],
        'late_returned': counts['LATE_RETURNED'], 'returned': counts['ON_TIME'] + counts['LATE_RETURNED'],
        'outside': counts['OVERDUE'] + counts['DUE_TODAY'],
        'partial': sum(bool(item['last_delivery']) and item['status'] in ('OVERDUE', 'DUE_TODAY') for item in items),
    }


def outsourcing_performance(request, start, end, warnings, *, task_number='', page=1):
    permissions, sources = source_permissions(request)
    if not permissions['outsourcing']:
        warnings.append('缺少外发查看权限，无法统计加工厂履约。')
        return None
    with source_context(request, sources['outsourcing']):
        originals, tubes = original_and_tube(unified_order_sources(request, {}), warnings)
        originals = originals.filter(delivery_date__range=(start, end), dispatch_record__dispatch_date__lte=end)
        tubes = tubes.filter(expected_return_date__range=(start, end))
        if task_number:
            originals = originals.filter(schedule__production_task__task_number__iexact=task_number)
            tubes = tubes.filter(product_line__production_task__task_number__iexact=task_number)
        orders = _originals(originals.exclude(status='CANCELLED'), end)
        orders.extend(_tube_orders(request, tubes.exclude(status='CANCELLED'), end))

    items, by_factory = [], defaultdict(list)
    period_closed = end < timezone.localdate()
    for order in orders:
        item = _evaluate(order, end, period_closed)
        if not item:
            continue
        items.append(item)
        if item['factory_id']:
            by_factory[item['factory_id']].append(item)
    priority = ('OVERDUE', 'DUE_TODAY', 'UNKNOWN', 'LATE_RETURNED', 'ON_TIME')
    items.sort(key=lambda r: (priority.index(r['status']), -(r['late_days'] or 0), r['task_number'], r['number'], r['id']))
    summary = _summary(items)
    summary['unattributed'] = sum(not item['factory_id'] for item in items)
    factories = [{'factory_id': pk, 'factory_name': rows[0]['factory_name'], **_summary(rows)}
                 for pk, rows in by_factory.items()]
    factories.sort(key=lambda r: (-r['overdue'], -r['overdue_open'], -r['orders'], r['factory_name'], r['factory_id']))
    if summary['unattributed']:
        warnings.append('多厂或加工厂归属不明的订单仅计整单，不分摊到各厂。')
    if summary['unknown']:
        warnings.append('部分单据缺少可核实的应回量或回货分配，已排除在按期率分母外。')
    recommendations = []
    if summary['overdue_open']:
        recommendations.append('先核对超期未齐订单的实际发料和短收部位，请外发负责人确认余量回厂时间及后续排产影响。')
    if factories and factories[0]['overdue'] > 1:
        recommendations.append('优先复盘多单超期加工厂，逐单核对我方发货时间、材料交接、加工进度与收货登记。')
    if summary['late_returned']:
        recommendations.append('对已回齐的超期单复核延期环节，为下次排产预留交接时间。')
    offset = (page - 1) * PAGE_SIZE
    return {
        'start': str(start), 'end': str(end), 'summary': summary,
        'basis': '按单头预计回货日选取已发或有有效收货的单据，按各部位交期和截至期末的有效实收、转交核对。'
                 '历史期末当日到期未齐计未按期；今天到期未齐且无逾期部位的暂不计入按期率。超期反映订单进度，责任需核对。',
        'factories': factories[:PAGE_SIZE], 'factory_count': len(factories),
        'items': items[offset:offset + PAGE_SIZE], 'page': page, 'more': len(items) > offset + PAGE_SIZE,
        'recommendations': recommendations,
    }
