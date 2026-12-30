from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.sales_policy import access_for
from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.audit.models import AuditLog
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct
from apps.reference_data.models import Currency, ProductionUnit
from apps.workshop_config.models import Workshop

from ..finished_overview import CHINA, VIEW, VIEW_OUT, finished_overview
from ..models import (
    FinishedGoodsOutbound, FinishedGoodsOutboundLine, FinishedGoodsReceipt, LegacyFinishedOrder,
    Warehouse, WarehouseLocation, WarehouseZone,
)

ROOT = '/api/v1/finished-goods-overview/'
TODAY = date(2026, 12, 30)


def noon(day):
    return datetime.combine(day, time(12), CHINA)


def detail(row):
    return f'/api/v1/legacy-finished-orders/{row.pk}/'


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class FinishedOverviewTests(ScopedActorMixin, APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='overview-reader')
        self.employee = Employee.objects.create(user=self.user, employee_code='OVERVIEW', display_name='张三')
        self.user.user_permissions.set(Permission.objects.filter(content_type__app_label='inventory', codename__in=[
            'view_finishedgoodsreceipt', 'confirm_finishedgoodsreceipt', 'view_finishedgoodsoutbound',
        ]))
        self.client.force_authenticate(self.user)
        warehouse = Warehouse.objects.create(warehouse_number='T9001', warehouse_name='测试仓', warehouse_type='FINISHED')
        zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name='一楼')
        self.location = WarehouseLocation.objects.create(zone=zone, location_number='A1-1-1')
        self.unit, _ = ProductionUnit.objects.get_or_create(unit_name='张', defaults={'unit_code': '03'})
        self.currency, _ = Currency.objects.get_or_create(code='CNY', defaults={
            'numeric_code': '156', 'chinese_name': '人民币', 'english_name': 'Yuan Renminbi',
        })

    def task(self, number='HTT9001', colors=('蓝色',), **kwargs):
        task = ProductionTask.objects.create(
            task_number=number, contract_number='C' + number, order_source='NEW', order_number='S' + number,
            order_date=TODAY, delivery_date=TODAY, salesperson=self.employee, currency=self.currency,
            includes_tax=False, order_tolerance_percent=0, is_repeat_order=False,
            preproduction_sample_required=False, delivery_method='SINGLE', **kwargs,
        )
        for index, color in enumerate(colors, 1):
            ProductionTaskProduct.objects.create(
                production_task=task, line_number=index, product_name_snapshot='测试椅', color_name_snapshot=color,
                product_number_snapshot='P9001', item_number_snapshot='I9001', specification_snapshot='标准款',
                quantity=10, unit=self.unit, currency=self.currency, unit_price=1, total_amount=10, exchange_rate=1,
            )
        return task

    def receipt(self, number, qty, *, line=None, days=0, color='蓝色', source='OFF_TASK', status='CONFIRMED'):
        return FinishedGoodsReceipt.objects.create(
            receipt_number=uuid4().hex.upper(), task_number_snapshot=number, order_number_snapshot=number,
            source_type='PRODUCTION_ORDER' if line else source, production_task_product=line, status=status,
            received_quantity=qty, remaining_quantity=qty, received_by_employee=self.employee,
            received_at=noon(TODAY - timedelta(days=days)), location=self.location, unit=self.unit,
            product_number_snapshot='P9001', item_number_snapshot='I9001', specification_snapshot='标准款',
            product_name_snapshot='测试椅', actual_color=color,
        )

    def ship(self, receipt, qty, day=TODAY, outbound=None):
        if outbound is None:
            outbound = FinishedGoodsOutbound.objects.create(
                outbound_number=uuid4().hex.upper(), shipment_date=day, outbound_at=noon(day or TODAY),
                responsible_name_snapshot='张三', outbound_by_employee=self.employee,
            )
        before = receipt.remaining_quantity
        receipt.remaining_quantity -= qty
        receipt.save(update_fields=['remaining_quantity'])
        FinishedGoodsOutboundLine.objects.create(
            outbound=outbound, receipt=receipt, outbound_quantity=qty, quantity_per_box=1, box_count=qty,
            tail_quantity=0, before_quantity=before, after_quantity=receipt.remaining_quantity,
        )
        return outbound

    def read(self, day=TODAY):
        with patch('apps.inventory.finished_overview.localdate', return_value=day):
            response = self.client.get(ROOT)
        self.assertEqual(response.status_code, 200, response.data)
        return response.json()['data']

    def test_merge_exact_number_task_takes_priority_and_keeps_both_sources(self):
        task = self.task()
        legacy = LegacyFinishedOrder.objects.create(order_number='T9001', order_quantity=99, closed=True)
        self.ship(self.receipt(task.task_number, 4, line=task.products.get()), 2)
        self.ship(self.receipt('T9001', 3, days=100), 1)
        self.receipt('T90010', 5)
        data = self.read()
        row, = data['orders']
        self.assertEqual((row['key'], row['number'], row['task_id']), ('T9001', 'HTT9001', str(task.pk)))
        self.assertEqual((row['legacy_id'], row['receipt_ids'], row['ship_date']), (None, [], str(TODAY)))
        self.assertEqual([row[k] for k in ('ordered', 'shipped', 'stock', 'need', 'ready', 'short', 'extra')],
                         [10, 3, 4, 7, 4, 3, 0])
        self.assertEqual(row['places'], [dict(zone='一楼', location='A1-1-1', product='测试椅', color='蓝色', quantity=4)])
        self.assertEqual(data['stock']['unknown'], 5)
        self.assertEqual(data['closed_orders'], [])
        self.assertEqual(data['old_stock'][0]['reason'], 'waiting')
        self.assertEqual(self.client.get(detail(legacy)).status_code, 404)
        self.assertEqual(self.client.patch(detail(legacy), {'closed': False}, format='json').status_code, 404)

    def test_task_outbound_uses_receipt_ids_only_when_all_stock_is_unlinked(self):
        old_only = self.task('HTT9601')
        self.ship(self.receipt(old_only.task_number, 1, line=old_only.products.get(), days=5), 1)
        first = self.receipt('T9601', 2, days=3)
        second = self.receipt('T9601', 3)

        mixed = self.task('HTT9602')
        self.receipt('T9602', 1, days=3)
        self.receipt(mixed.task_number, 2, line=mixed.products.get(), days=2)
        self.receipt('T9602', 3)

        request = SimpleNamespace(user=self.user, employee=self.employee)
        access_for(request)
        with self.assertNumQueries(5):
            data = finished_overview(request)
        rows = {row['task_id']: row for row in data['orders']}
        old_row = rows[str(old_only.pk)]
        self.assertEqual(old_row['receipt_ids'], [str(first.pk), str(second.pk)])
        self.assertEqual((old_row['stock'], old_row['ready']), (5, 5))
        mixed_row = rows[str(mixed.pk)]
        self.assertEqual(mixed_row['receipt_ids'], [])
        self.assertEqual((mixed_row['stock'], mixed_row['ready']), (6, 6))

    def test_shortage_by_line_and_inactive_tasks(self):
        task = self.task(colors=('蓝色', '红色'))
        self.task('HTT9002', status='CANCELLED')
        self.task('HTT9003', archived_at=noon(TODAY))
        blue, red = task.products.order_by('line_number')
        self.receipt(task.task_number, 16, line=blue)
        self.receipt(task.task_number, 4, line=red, color='红色')
        data = self.read()
        row, = data['orders']
        self.assertEqual((row['ready'], row['short'], row['extra']), (14, 6, 6))
        self.assertEqual(data['periods'][1], dict(key='week', orders=1, need=20, ready=14, short=6))
        self.assertEqual(data['stock']['extra'], 6)

    def test_produced_legacy_has_only_ready_demand_and_no_shortage(self):
        yesterday = TODAY - timedelta(days=1)
        for number, produced in [('T9501', True), ('T9502', True), ('T9503', False)]:
            LegacyFinishedOrder.objects.create(order_number=number, order_quantity=30, ship_date=yesterday,
                                               produced=produced)
        self.ship(self.receipt('T9501', 10), 4)
        self.ship(self.receipt('T9502', 4), 4)
        self.ship(self.receipt('T9503', 10), 4)
        data = self.read()
        rows = {row['key']: row for row in data['orders']}
        self.assertEqual(set(rows), {'T9501', 'T9503'})
        self.assertIs(rows['T9501']['leftover'], True)
        self.assertIs(rows['T9503']['leftover'], False)
        self.assertNotIn('produced', rows['T9501'])
        fields = ('need', 'ready', 'short', 'extra')
        self.assertEqual([rows['T9501'][k] for k in fields], [6, 6, 0, 0])
        self.assertEqual([rows['T9503'][k] for k in fields], [26, 6, 20, 0])
        self.assertEqual(data['periods'][0], dict(key='late', orders=2, need=32, ready=12, short=20))
        self.assertNotIn('T9502', [row['key'] for row in data['shipped']['partial']])

    def test_only_produced_late_or_undated_legacy_orders_are_leftovers(self):
        for index, offset in enumerate([None, -1, 0, 5, 20]):
            number = f'T960{index}'
            LegacyFinishedOrder.objects.create(order_number=number, order_quantity=10, produced=True,
                                               ship_date=TODAY + timedelta(days=offset) if offset is not None else None)
            self.receipt(number, 3)
        LegacyFinishedOrder.objects.create(order_number='T9605', order_quantity=10)
        LegacyFinishedOrder.objects.create(order_number='T9606', order_quantity=8, produced=True)
        task = self.task('HTT9606')
        task.order_date = task.delivery_date = TODAY - timedelta(days=1)
        task.save(update_fields=['order_date', 'delivery_date'])
        self.receipt(task.task_number, 3, line=task.products.get())
        rows = self.read()['orders']
        self.assertEqual({row['key']: (row['period'], row['leftover']) for row in rows}, {
            'T9600': ('undated', True), 'T9601': ('late', True), 'T9602': ('week', False),
            'T9603': ('next_week', False), 'T9604': ('later', False), 'T9605': ('undated', False),
            'T9606': ('late', False),
        })

    def test_product_names_cleaned_and_filled_without_extra_queries(self):
        for index, name in enumerate(['备用甲', '备用乙', '备用丙', '备用丁', '']):
            LegacyFinishedOrder.objects.create(order_number=f'T980{index}', product_name=name, order_quantity=20,
                                               closed=index == 2)

        def named_receipt(number, name):
            receipt = self.receipt(number, 5, days=100)
            receipt.product_name_snapshot = name
            receipt.save(update_fields=['product_name_snapshot'])
            return receipt

        outbound = self.ship(named_receipt('T9800', '没写品名'), 1)
        self.ship(named_receipt('T9800', '见原表图片'), 1, outbound=outbound)
        self.ship(named_receipt('T9801', '测试乙、没写品名、见原表图片'), 1, outbound=outbound)
        named_receipt('T9802', '见原表图片')
        named_receipt('T9804', '没写品名')
        request = SimpleNamespace(user=self.user, employee=self.employee)
        access_for(request)
        with patch('apps.inventory.finished_overview.localdate', return_value=TODAY), self.assertNumQueries(5):
            data = finished_overview(request)
        self.assertEqual({row['key']: row['products'] for row in data['orders']},
                         {'T9800': '备用甲', 'T9801': '测试乙', 'T9803': '备用丁', 'T9804': ''})
        self.assertEqual({row['key']: row['products'] for row in data['old_stock']},
                         {'T9800': '备用甲', 'T9801': '测试乙', 'T9802': '备用丙', 'T9804': ''})
        self.assertEqual(data['closed_orders'][0]['products'], '备用丙')
        self.assertEqual({row['key']: row['products'] for row in data['shipped']['partial']},
                         {'T9800': '备用甲', 'T9801': '测试乙'})
        self.assertCountEqual(data['shipped']['recent'][0]['products'].split('、'), ['备用甲', '测试乙'])

    def test_produced_legacy_extra_unknown_closed_and_task_priority(self):
        legacy = LegacyFinishedOrder.objects.create(order_number='T9501', order_quantity=8, produced=True)
        LegacyFinishedOrder.objects.create(order_number='T9502', produced=True)
        LegacyFinishedOrder.objects.create(order_number='T9503', order_quantity=10, produced=True, closed=True)
        LegacyFinishedOrder.objects.create(order_number='T9504', order_quantity=30, produced=True)
        self.task('HTT9504')
        self.ship(self.receipt('T9501', 12), 3)
        self.receipt('T9502', 5, days=100)
        self.receipt('T9503', 2)
        data = self.read()
        rows = {row['key']: row for row in data['orders']}
        self.assertEqual(set(rows), {'T9501', 'T9504'})
        self.assertEqual([rows['T9501'][k] for k in ('need', 'ready', 'short', 'extra')], [5, 5, 0, 4])
        self.assertEqual(rows['T9504']['short'], 10)
        self.assertEqual((data['stock']['extra'], data['stock']['unknown']), (6, 5))
        self.assertEqual(data['old_stock'][0]['reason'], 'unknown')
        self.assertNotIn('produced', self.client.get(detail(legacy)).json()['data'])

    def test_split_pending_parent_keeps_stock_without_counting_demand_twice(self):
        parent = self.task('HTT9401', colors=('蓝色', '红色', '白色'), status='PENDING_VALIDATION')
        for suffix in ('1', '2', '12'):
            self.task(f'HTT9401-{suffix}', status='IN_PRODUCTION')
        self.receipt(parent.task_number, 7, line=parent.products.get(line_number=1))
        LegacyFinishedOrder.objects.create(order_number='T9401', order_quantity=30)

        self.task('HTT9402', status='PENDING_VALIDATION')
        self.task('HTT9402-1', status='CANCELLED')
        self.task('HTT9402-2', archived_at=noon(TODAY))
        self.task('HTT9402-3A', status='IN_PRODUCTION')
        self.task('HTT9403', status='IN_PRODUCTION')
        self.task('HTT9403-1', status='IN_PRODUCTION')

        request = SimpleNamespace(user=self.user, employee=self.employee)
        access_for(request)
        with self.assertNumQueries(5):
            data = finished_overview(request)
        self.assertCountEqual([row['key'] for row in data['orders']], [
            'T9401-1', 'T9401-2', 'T9401-12', 'T9402', 'T9402-3A', 'T9403', 'T9403-1',
        ])
        self.assertEqual(sum(period['need'] for period in data['periods']), 70)
        self.assertEqual(data['stock']['total'], 7)

    def test_closed_orders_include_empty_orders_and_can_be_reopened(self):
        empty = LegacyFinishedOrder.objects.create(order_number='T9702', closed=True)
        row = LegacyFinishedOrder.objects.create(order_number='T9701', order_quantity=12, ship_date=TODAY, closed=True)
        self.ship(self.receipt('HTT9701', 8, days=120), 3)
        data = self.read()
        self.assertEqual(data['closed_orders'], [
            dict(legacy_id=str(row.pk), key='T9701', number='T9701', products='测试椅',
                 ship_date=str(TODAY), ordered=12, shipped=3, stock=5),
            dict(legacy_id=str(empty.pk), key='T9702', number='T9702', products='',
                 ship_date=None, ordered=None, shipped=0, stock=0),
        ])
        self.assertEqual(data['orders'], [])
        self.assertEqual(data['shipped']['partial'], [])
        self.assertEqual(data['old_stock'][0]['reason'], 'closed')

        url = detail(row)
        etag = self.client.get(url)['ETag']
        response = self.client.patch(url, {'closed': False}, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(response.status_code, 200, response.data)
        reopened = self.read()
        self.assertEqual([r['legacy_id'] for r in reopened['closed_orders']], [str(empty.pk)])
        self.assertEqual([r['legacy_id'] for r in reopened['orders']], [str(row.pk)])
        self.assertEqual(reopened['old_stock'][0]['reason'], 'waiting')

    def test_unknown_closed_overshipped_samples_and_age_boundaries(self):
        LegacyFinishedOrder.objects.create(order_number='T9001')
        LegacyFinishedOrder.objects.create(order_number='T9002', order_quantity=100, closed=True)
        LegacyFinishedOrder.objects.create(order_number='T9003', order_quantity=2)
        for days in [30, 31, 90, 91, 180, 181, 365, 366]:
            self.receipt('T9001', 1, days=days)
        self.receipt('T9002', 4, days=100)
        self.ship(self.receipt('T9003', 6, days=200), 5)
        self.ship(self.receipt('T9004', 30, source='SAMPLE_INVENTORY'), 10)
        self.receipt('T9005', 40, status='PENDING')
        data = self.read()
        self.assertEqual(data['orders'], [])
        self.assertEqual(data['shipped']['today'], 5)
        stock = data['stock']
        self.assertEqual([stock[k] for k in ('total', 'orders', 'old', 'unknown', 'extra')], [13, 3, 10, 8, 5])
        self.assertEqual([r['quantity'] for r in stock['ages']], [1, 2, 6, 3, 1])
        self.assertEqual([(r['quantity'], r['days'], r['reason']) for r in data['old_stock']],
                         [(5, 366, 'unknown'), (4, 100, 'closed'), (1, 200, 'extra')])

    def test_sunday_monday_and_undated(self):
        sunday = date(2027, 1, 3)
        for i, offset in enumerate([None, 8, 7, 1, 0, -1]):
            LegacyFinishedOrder.objects.create(order_number=f'T91{i}', order_quantity=3,
                                               ship_date=None if offset is None else sunday + timedelta(days=offset))
        data = self.read(sunday)
        self.assertEqual((data['week_start'], data['week_end']), ('2026-12-28', '2027-01-03'))
        self.assertEqual([r['period'] for r in data['orders']], ['late', 'week', 'next_week', 'next_week', 'later', 'undated'])
        self.assertEqual([r['orders'] for r in data['periods']], [1, 1, 2, 1, 1])
        monday = self.read(sunday + timedelta(days=1))
        self.assertEqual(monday['week_start'], '2027-01-04')
        self.assertEqual([r['orders'] for r in monday['periods']], [2, 2, 1, 0, 1])

    def test_shipments_by_document_and_missing_date(self):
        legacy = LegacyFinishedOrder.objects.create(order_number='T9001', order_quantity=40, note='张三')
        first = self.receipt('T9001', 15, days=190)
        second = self.receipt('T9001', 10)
        outbound = self.ship(first, 4)
        self.ship(second, 3, outbound=outbound)
        self.ship(first, 2, None)
        self.ship(first, 1, TODAY - timedelta(days=2))
        self.ship(first, 3, date(2026, 1, 1))
        data = self.read()
        row, = data['orders']
        self.assertEqual((row['legacy_id'], row['shipped'], row['note']), (str(legacy.pk), 13, '张三'))
        self.assertCountEqual(row['receipt_ids'], [str(first.pk), str(second.pk)])
        self.assertEqual(data['old_stock'][0]['reason'], 'waiting')
        shipped = data['shipped']
        self.assertEqual((shipped['today'], shipped['week'], shipped['month']), (7, 8, 8))
        self.assertEqual(len(shipped['months']), 12)
        self.assertEqual(shipped['months'][0], dict(month='2026-01', quantity=3))
        self.assertEqual(shipped['months'][1]['quantity'], 0)
        self.assertEqual(shipped['partial'][0]['shipped'], 13)
        self.assertEqual(len(shipped['recent']), 4)
        recent = next(r for r in shipped['recent'] if r['id'] == str(outbound.pk))
        self.assertEqual((recent['quantity'], recent['by'], recent['order']), (7, '张三', 'T9001'))

    def test_read_permissions_and_workshop_only(self):
        legacy = LegacyFinishedOrder.objects.create(order_number='T9001', order_quantity=15)
        closed = LegacyFinishedOrder.objects.create(order_number='T9701', closed=True)
        self.ship(self.receipt('T9001', 6), 2)
        self.scoped_actor()
        self.assertEqual(self.client.get(ROOT).status_code, 403)
        workshop = Workshop.objects.get_or_create(name='装配车间')[0]
        self.grant(VIEW, 'WORKSHOP', [workshop])
        self.assertEqual(self.client.get(ROOT).status_code, 403)
        self.assertEqual(self.client.get(detail(legacy)).status_code, 403)
        self.grant(VIEW)
        data = self.read()
        self.assertIsNone(data['shipped'])
        self.assertEqual(data['orders'][0]['need'], 13)
        self.assertEqual([r['legacy_id'] for r in data['closed_orders']], [str(closed.pk)])
        self.assertEqual(self.client.patch(detail(legacy), {'closed': True}, format='json').status_code, 403)

    def test_followed_does_not_reveal_legacy_other_tasks_or_mixed_outbound(self):
        task = self.task()
        other = self.task('HTT9002')
        legacy = LegacyFinishedOrder.objects.create(order_number='T9003', order_quantity=15)
        LegacyFinishedOrder.objects.create(order_number='T9701', closed=True)
        self.receipt('T9003', 6)
        mixed = self.ship(self.receipt(task.task_number, 5, line=task.products.get()), 1)
        self.ship(self.receipt(other.task_number, 10, line=other.products.get()), 1, outbound=mixed)
        self.scoped_actor()
        task.followers.add(self.scope_employee)
        self.grant(VIEW, 'FOLLOWED')
        self.grant(VIEW_OUT, 'FOLLOWED')
        data = self.read()
        self.assertEqual([r['key'] for r in data['orders']], ['T9001'])
        self.assertEqual(data['closed_orders'], [])
        self.assertEqual(data['stock']['total'], 4)
        self.assertEqual(data['shipped']['recent'], [])
        self.assertEqual(data['shipped']['partial'], [])
        self.assertEqual(self.client.get(detail(legacy)).status_code, 403)

    def test_edit_validation_etag_conflict_and_audit(self):
        row = LegacyFinishedOrder.objects.create(order_number='T9001', order_quantity=12)
        url = detail(row)
        read = self.client.get(url)
        self.assertEqual(read.status_code, 200)
        self.assertEqual(read.json()['data']['order_quantity'], 12)
        changes = dict(order_quantity=20, ship_date='2027-01-04', closed=True)
        self.assertEqual(self.client.patch(url, changes, format='json').status_code, 428)
        headers = {'HTTP_IF_MATCH': read['ETag']}
        for invalid in [{}, {'order_quantity': -1}, {'closed': True, 'note': '改备注'}, {'ship_date': '错误'}]:
            self.assertEqual(self.client.patch(url, invalid, format='json', **headers).status_code, 400)
        updated = self.client.patch(url, changes, format='json', **headers)
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertNotEqual(updated['ETag'], read['ETag'])
        self.assertEqual(self.client.patch(url, {'closed': False}, format='json', **headers).status_code, 412)
        row.refresh_from_db()
        self.assertEqual((row.order_quantity, row.ship_date, row.closed), (20, date(2027, 1, 4), True))
        log = AuditLog.objects.get(object_type='LEGACY_FINISHED_ORDER', object_id=row.pk)
        self.assertEqual((log.actor_employee, log.before_data['order_quantity']), (self.employee, 12))
        self.assertEqual({k: log.after_data[k] for k in changes}, changes)

    def test_fixed_query_count_after_permission_snapshot(self):
        request = SimpleNamespace(user=self.user, employee=self.employee)
        access_for(request)
        for i in range(21):
            task = self.task(f'HTT92{i}')
            self.ship(self.receipt(task.task_number, 6, line=task.products.get()), 1)
            LegacyFinishedOrder.objects.create(order_number=f'T93{i}', order_quantity=2)
            LegacyFinishedOrder.objects.create(order_number=f'T97{i}', closed=True)
            if i in (0, 20):
                with self.assertNumQueries(5):
                    data = finished_overview(request)
                self.assertEqual(len(data['orders']), (i + 1) * 2)
                self.assertEqual(len(data['closed_orders']), i + 1)
                self.assertEqual(len(data['shipped']['recent']), min(i + 1, 20))
