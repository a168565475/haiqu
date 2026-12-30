"""成品概况。按生产任务的款计算缺口，旧单按整单计算。"""
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils.timezone import localdate
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import get_object_or_404

from apps.access_control import module_policy
from apps.access_control.resource_scopes import has_legacy_permission
from apps.access_control.role_policy import role_scopes
from apps.core.api.concurrency import require_matching_etag
from apps.core.audit import write_audit_log
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus

from .models import FinishedGoodsOutbound, FinishedGoodsOutboundLine, FinishedGoodsReceipt, LegacyFinishedOrder
from .receipt_permissions import receipt_record_workshops
from .selectors import (
    finished_goods_stock, require_inventory_overview, scoped_finished_outbounds,
    scoped_finished_receipts, scoped_inventory_records,
)

VIEW = 'inventory.view_finishedgoodsreceipt'
CONFIRM = 'inventory.confirm_finishedgoodsreceipt'
VIEW_OUT = 'inventory.view_finishedgoodsoutbound'
CHINA = ZoneInfo('Asia/Shanghai')
AGES = (('30', '30 天内'), ('90', '31–90 天'), ('180', '91–180 天'), ('365', '半年到一年'), ('more', '一年以上'))
PERIODS = ('late', 'week', 'next_week', 'later', 'undated')


def _key(number):
    return number.strip().upper().removeprefix('HT').strip()


def _product_names(products, fallback):
    for source in (products, (fallback,)):
        parts = (part.strip() for name in source if name for part in name.split('、'))
        names = dict.fromkeys(part for part in parts if part and part not in ('没写品名', '见原表图片'))
        if names:
            return names
    return {}


def _active_tasks():
    return ProductionTask.objects.filter(archived_at__isnull=True).exclude(status=ProductionTaskStatus.CANCELLED)


def _unrestricted(request, permission):
    scopes = role_scopes(request, permission)
    return (request.user.is_superuser or bool(scopes & {'MODULE', 'ALL'})
            or has_legacy_permission(request, permission) or (not module_policy.enabled() and not scopes))


def _period(day, today, sunday):
    if day is None:
        return 'undated'
    if day < today:
        return 'late'
    if day <= sunday:
        return 'week'
    return 'next_week' if day <= sunday + timedelta(days=7) else 'later'


@dataclass
class _Order:
    number: str
    task_id: str | None = None
    legacy_id: str | None = None
    ship_date: date | None = None
    ordered: int | None = None
    closed: bool = False
    produced: bool = False
    note: str = ''
    legacy_name: str = ''
    products: dict = field(default_factory=dict)
    lines: dict = field(default_factory=dict)
    stock: Counter = field(default_factory=Counter)
    shipped: Counter = field(default_factory=Counter)
    places: Counter = field(default_factory=Counter)
    receipt_ids: list = field(default_factory=list)
    has_task_stock: bool = False
    old_zones: Counter = field(default_factory=Counter)
    days: int = 0

    def line_key(self, line_id, product, color):
        if line_id in self.lines or not self.lines:
            return line_id
        # 没挂任务款的历史批次只归到唯一可识别的款，不能拿来抵其他颜色的缺口。
        if len(self.lines) == 1:
            return next(iter(self.lines))
        matches = [pk for pk, (_, name, shade) in self.lines.items() if shade == color and color]
        if len(matches) > 1:
            matches = [pk for pk in matches if self.lines[pk][1] == product]
        return matches[0] if len(matches) == 1 else None

    def quantities(self):
        stock, shipped = self.stock.total(), self.shipped.total()
        if self.lines:
            left = {pk: max(qty - self.shipped[pk], 0) for pk, (qty, _, _) in self.lines.items()}
            need = sum(left.values())
            ready = sum(min(qty, self.stock[pk]) for pk, qty in left.items())
        elif self.closed:
            need = ready = 0
        elif self.ordered is None:
            return dict(ordered=None, shipped=shipped, stock=stock, need=None, ready=None, short=None, extra=None)
        else:
            need = max(self.ordered - shipped, 0)
            ready = min(stock, need)
            if self.produced:
                # 已做完的旧单只等现货发出，缺失的历史出库记录不再形成生产缺口。
                need = ready
        return dict(ordered=self.ordered, shipped=shipped, stock=stock, need=need, ready=ready,
                    short=need - ready, extra=stock - ready)


def _orders(request, unrestricted):
    orders = {}
    tasks = _active_tasks()
    if not unrestricted:
        tasks = scoped_inventory_records(tasks, request, VIEW, task_lookup='')
    rows = tasks.order_by('delivery_date', 'task_number', 'products__line_number').values_list(
        'pk', 'task_number', 'status', 'delivery_date', 'products__pk', 'products__quantity',
        'products__product_name_snapshot', 'products__color_name_snapshot',
    )
    # 复用同一批有效任务，不依赖原单和子单的交期先后。
    split_parents = set()
    for _, number, *_ in rows:
        parent, _, suffix = _key(number).rpartition('-')
        if parent and suffix.isdecimal():
            split_parents.add(parent)

    for pk, number, status, day, line, qty, name, color in rows:
        key = _key(number)
        order = orders.setdefault(key, _Order(number, task_id=str(pk), ship_date=day))
        if status == ProductionTaskStatus.PENDING_VALIDATION and key in split_parents:
            # 保留原单号承接库存，也避免同号旧单重新带入需求。
            continue
        if line:
            order.lines[line] = (qty, name, color)
            order.ordered = (order.ordered or 0) + qty
            order.products[name] = None
    if unrestricted:
        for row in LegacyFinishedOrder.objects.all():
            order = orders.setdefault(_key(row.order_number), _Order(
                row.order_number, legacy_id=str(row.pk), ship_date=row.ship_date,
                ordered=row.order_quantity, closed=row.closed, produced=row.produced, note=row.note,
            ))
            order.legacy_name = row.product_name
    return orders


def _receipt_order(orders, number, line, name, color):
    key = _key(number)
    if key not in orders:
        orders[key] = _Order(number)
    order = orders[key]
    order.products[name] = None
    return order, order.line_key(line, name, color)


def _stock(request, orders, today):
    ages, zones = Counter(), Counter()
    rows = finished_goods_stock(request=request, exclude_sample=True).order_by('received_at', 'pk').values_list(
        'pk', 'task_number_snapshot', 'production_task_product_id', 'product_name_snapshot', 'actual_color',
        'location__zone__zone_name', 'location__location_number', 'remaining_quantity', 'received_at',
    )
    for pk, number, task_line_id, name, color, zone, location, qty, received_at in rows:
        order, line = _receipt_order(orders, number, task_line_id, name, color)
        order.stock[line] += qty
        order.places[zone, location, name, color] += qty
        # 出库看入库时实际挂的任务款，不能用计算缺口时推断出的款。
        if order.task_id and task_line_id is not None:
            order.has_task_stock = True
            order.receipt_ids.clear()
        elif not order.has_task_stock:
            order.receipt_ids.append(str(pk))
        days = (today - received_at.astimezone(CHINA).date()).days
        age = next((str(limit) for limit in (30, 90, 180, 365) if days <= limit), 'more')
        ages[age] += qty
        zones[zone] += qty
        if days > 90:
            order.old_zones[zone] += qty
            order.days = max(order.days, days)
    return dict(total=zones.total(), orders=0, old=ages['180'] + ages['365'] + ages['more'], extra=0, unknown=0,
                ages=[dict(key=key, name=name, quantity=ages[key]) for key, name in AGES],
                places=[dict(zone=zone, quantity=qty) for zone, qty in zones.most_common()])


def _shipments(request, orders, today, monday, unrestricted):
    # 单内已出和缺口按可见入库的全部出库明细算。出库看板另按整张出库单授权。
    receipts = scoped_finished_receipts(FinishedGoodsReceipt.objects.all(), request)
    headers = {}
    allowed = module_policy.has_permission(request, VIEW_OUT)
    if allowed:
        visible = scoped_finished_outbounds(FinishedGoodsOutbound.objects.all(), request)
        if not unrestricted:
            visible = visible.exclude(pk__in=FinishedGoodsOutboundLine.objects.exclude(
                receipt_id__in=receipts.values('pk')).values('outbound_id'))
        for pk, number, day, by in visible.order_by('-outbound_at', '-pk').values_list(
            'pk', 'outbound_number', 'shipment_date', 'responsible_name_snapshot',
        ):
            headers[pk] = dict(id=str(pk), number=number, date=day, by=by, quantity=0, order={})

    lines = FinishedGoodsOutboundLine.objects.filter(receipt_id__in=receipts.values('pk')).exclude(
        receipt__source_type='SAMPLE_INVENTORY').order_by().values_list(
            'outbound_id', 'receipt__task_number_snapshot', 'receipt__production_task_product_id',
            'receipt__product_name_snapshot', 'receipt__actual_color', 'outbound_quantity',
        )
    visible_totals = Counter()
    for pk, number, line, name, color, qty in lines:
        order, line = _receipt_order(orders, number, line, name, color)
        order.shipped[line] += qty
        if pk in headers:
            header = headers[pk]
            header['quantity'] += qty
            header['order'].setdefault(number, {})[name] = None
            visible_totals[_key(number)] += qty
    if not allowed:
        return None, visible_totals

    months = {}
    start = today.replace(day=1)
    for _ in range(12):
        months[start.isoformat()[:7]] = 0
        start = (start - timedelta(days=1)).replace(day=1)
    recent = []
    daily = weekly = 0
    for item in headers.values():
        day, qty = item['date'], item['quantity']
        if not qty:
            continue
        if day and day <= today:
            daily += qty if day == today else 0
            weekly += qty if day >= monday else 0
            month = day.isoformat()[:7]
            if month in months:
                months[month] += qty
        if len(recent) < 20:
            # 一张出库单可能含多张订单，各自只用本次出库的品名，缺失时再查已加载的旧单资料。
            products = {}
            for number, names in item['order'].items():
                products.update(_product_names(names, orders[_key(number)].legacy_name))
            recent.append({**item, 'order': '、'.join(item['order']), 'products': '、'.join(products)})
    return dict(today=daily, week=weekly, month=months[today.isoformat()[:7]],
                months=[dict(month=m, quantity=months[m]) for m in reversed(months)],
                recent=recent, partial=[]), visible_totals


def finished_overview(request):
    if receipt_record_workshops(request, VIEW) is not None:
        require_inventory_overview(request, VIEW)
    today = localdate(timezone=CHINA)
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    unrestricted = _unrestricted(request, VIEW)
    orders = _orders(request, unrestricted)
    stock = _stock(request, orders, today)
    shipped, visible_totals = _shipments(request, orders, today, monday, unrestricted)
    periods = {key: dict(key=key, orders=0, need=0, ready=0, short=0) for key in PERIODS}
    pending, closed_orders, old = [], [], []
    for key, order in orders.items():
        amounts = order.quantities()
        identity = dict(key=key, number=order.number,
                        products='、'.join(_product_names(order.products, order.legacy_name)))
        if amounts['stock']:
            stock['orders'] += 1
            stock['extra'] += amounts['extra'] or 0
            if order.ordered is None:
                stock['unknown'] += amounts['stock']
        if order.closed:
            closed_orders.append(dict(**identity, legacy_id=order.legacy_id, ship_date=order.ship_date,
                                      ordered=order.ordered, shipped=amounts['shipped'], stock=amounts['stock']))
        if order.days:
            if order.closed:
                reason = 'closed'
            elif amounts['need'] is None:
                reason = 'unknown'
            else:
                reason = 'waiting' if amounts['need'] else 'extra'
            old.append(dict(**identity, quantity=order.old_zones.total(), days=order.days,
                            zones='、'.join(order.old_zones), reason=reason))
        if not amounts['need']:
            continue
        period = _period(order.ship_date, today, sunday)
        periods[period]['orders'] += 1
        for field_name in ('need', 'ready', 'short'):
            periods[period][field_name] += amounts[field_name]
        places = [dict(zone=z, location=loc, product=name, color=color, quantity=qty)
                  for (z, loc, name, color), qty in order.places.most_common()]
        leftover = bool(order.legacy_id and order.produced and period in ('late', 'undated'))
        pending.append(dict(**identity, **amounts, period=period, leftover=leftover, ship_date=order.ship_date, places=places,
                            task_id=order.task_id, legacy_id=order.legacy_id, receipt_ids=order.receipt_ids, note=order.note))
    pending.sort(key=lambda row: (row['ship_date'] or date.max, row['number']))
    closed_orders.sort(key=lambda row: row['number'])
    if shipped is not None:
        fields = ('key', 'number', 'products', 'ordered', 'shipped', 'stock', 'short')
        shipped['partial'] = [{k: row[k] for k in fields} for row in pending
                              if row['shipped'] and visible_totals[row['key']] == row['shipped']]
    old.sort(key=lambda row: (-row['quantity'], row['number']))
    return dict(as_of=today, week_start=monday, week_end=sunday, stock=stock, periods=list(periods.values()),
                orders=pending, closed_orders=closed_orders, old_stock=old[:50], shipped=shipped)


def legacy_order(request, pk, *, lock=False):
    permission = CONFIRM if lock else VIEW
    if not _unrestricted(request, permission):
        raise PermissionDenied('当前权限不能查看或修改旧单资料。')
    rows = LegacyFinishedOrder.objects.select_for_update() if lock else LegacyFinishedOrder.objects.all()
    row = get_object_or_404(rows, pk=pk)
    key = _key(row.order_number)
    if any(_key(number) == key for number in _active_tasks().order_by().values_list('task_number', flat=True)):
        raise NotFound('该单已关联生产任务，请在任务单中维护。')
    return row


def legacy_data(row):
    return dict(id=str(row.pk), order_number=row.order_number, order_quantity=row.order_quantity,
                ship_date=row.ship_date, closed=row.closed, note=row.note)


@transaction.atomic
def update_legacy_order(request, pk, changes):
    row = legacy_order(request, pk, lock=True)
    require_matching_etag(request, row)
    before = legacy_data(row)
    for name, value in changes.items():
        setattr(row, name, value)
    row.save(update_fields=[*changes, 'updated_at'])
    write_audit_log(object_type='LEGACY_FINISHED_ORDER', object_id=row.pk, action='UPDATED',
                    actor_employee=request.employee, before_data=before, after_data=legacy_data(row), request=request)
    return row
