"""走 ERP 原发货、实收和普通外发流程造单；巡检只读取已有凭证。"""
from datetime import timedelta
import json
from uuid import uuid4

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.outsourcing.models import TubeOutsourcingLine, TubeOutsourcingOrder
from apps.outsourcing.tests import test_unified_orders
from apps.outsourcing.tests.test_material_flow import MaterialFlowFixture
from apps.outsourcing.tests.test_sewing_group import BASE, SewingGroupFixture
from apps.workflow.factory_access import manager_context
from apps.workshop_config.models import Craft
from ..inspection_external import inspect_outsourcing
from .factory_plan_fixture import FactoryPlanFixture


class ExternalScan:
    def scan(self, request, previous=(), *, after=0):
        now = timezone.localtime() + timedelta(days=after)
        with CaptureQueriesContext(connection) as sql:
            rows, warnings = inspect_outsourcing(request, now, previous)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) for q in sql))
        evidence = json.dumps([row.evidence for row in rows])
        for token in ('customer_name', 'price', 'amount', 'quotation'):
            self.assertNotIn(token, evidence)
        self.assertEqual(len(rows), len({r.key for r in rows}))
        return rows, warnings


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
                   FACTORY_INSPECTION_STALE_DAYS=2)
class InspectionTubeTests(ExternalScan, ScopedActorMixin, FactoryPlanFixture, APITestCase):
    def test_two_dispatches_and_two_real_receipts_track_only_the_parent_until_fulfilled(self):
        request = manager_context(self.employee)
        order = self.plan()
        self.assertEqual(self.scan(request)[0], [])
        for _ in range(2):
            order = self.write_plan(order, 'dispatch', self.dispatch_payload(quantity='100'))
        before = self.receipt_snapshot()
        rows, _ = self.scan(request)
        self.assertEqual(before, self.receipt_snapshot())
        issue, = rows
        self.assertTrue(issue.active)
        self.assertEqual((issue.rule, issue.key, issue.task_number),
                         ('OUTSIDE_RETURN', 'TUBE:' + order['id'], self.task.task_number))
        self.assertIn('外发今日应回未齐', issue.evidence['reasons'])
        self.assertEqual(issue.evidence['dispatched'], [{'unit': '支', 'quantity': '200'}])
        self.assertEqual(issue.evidence['first_dispatch'], str(self.today))
        self.assertEqual(issue.evidence['finished_inbound_date'], str(self.schedule_product.finished_inbound_date))
        overdue, _ = self.scan(request, rows, after=2)
        self.assertEqual(overdue[0].severity, 'URGENT')
        self.assertEqual(overdue[0].evidence['overdue_days'], 2)
        self.assertIn('发货后长时间无回货记录', overdue[0].evidence['reasons'])

        order = self.write_plan(order, 'receipt', self.receipt_payload(order, '80'))
        partial, _ = self.scan(request, overdue, after=2)
        progress, = partial
        self.assertTrue(progress.active)
        self.assertEqual(progress.key, issue.key)
        self.assertEqual(progress.evidence['returned'], [{'unit': '支', 'quantity': '80'}])
        self.assertEqual(progress.evidence['receipt_percent'], 40)
        self.assertIn('外发部分回货', progress.evidence['reasons'])
        self.assertNotIn('发货后长时间无回货记录', progress.evidence['reasons'])

        order = self.write_plan(order, 'receipt', self.receipt_payload(order, '120'))
        self.assertEqual(order['status'], 'COMPLETED')
        done, _ = self.scan(request, partial, after=2)
        closed, = done
        self.assertEqual((closed.key, closed.active, closed.evidence['receipt_percent']), (issue.key, False, 100))
        self.assertEqual(self.scan(request, after=2)[0], [])

    def test_same_factory_multiple_orders_and_downstream_schedule_conflict(self):
        self.dispatched()
        self.extra_product(2).dispatched()
        after = (self.schedule_product.finished_inbound_date - self.today).days + 1
        rows, _ = self.scan(manager_context(self.employee), after=after)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIn('回货与成品入库计划冲突', row.evidence['reasons'])
            self.assertEqual(row.evidence['multiple_overdue'], {self.factory.name: 2})

    def test_postponement_without_a_receipt_is_not_a_resolution(self):
        order = self.dispatched()
        request = manager_context(self.employee)
        previous, _ = self.scan(request)
        self.assertTrue(previous[0].active)
        changed = self.today + timedelta(days=1)
        plan = TubeOutsourcingOrder.objects.get(pk=order['id'])
        plan.lines.update(expected_return_date=changed)
        plan.expected_return_date = changed
        plan.save(update_fields=['expected_return_date'])
        current, _ = self.scan(request, previous)
        self.assertFalse(any(r.key == previous[0].key and not r.active for r in current))

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                       SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_craft_scope_is_enforced_even_when_rechecking_known_issue(self):
        self.dispatched()
        previous, _ = self.scan(manager_context(self.employee))
        self.assertEqual(len(previous), 1)
        self.scoped_actor()

        def restricted():
            request = self.scoped_request()
            request.parser_context = {}
            return self.scan(request, previous)

        rows, warnings = restricted()
        self.assertEqual(rows, [])
        self.assertTrue(any('外发查看权限' in note for note in warnings))
        other = Craft.objects.create(name='巡检其他工艺', craft_type='EXTERNAL', outsourcing_code='SEWING')
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [other])
        self.grant('outsourcing.confirm_return_outsourcingorder', 'CRAFT', [self.spray])
        self.assertEqual(restricted()[0], [])
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [self.spray])
        rows, warnings = restricted()
        self.assertEqual([row.key for row in rows], [previous[0].key])
        self.assertIsNone(rows[0].evidence['finished_inbound_date'])
        self.assertTrue(any('排产' in note for note in warnings))


@override_settings(TUBE_OUTSOURCING_ENABLED=False)
class InspectionRegularTests(ExternalScan, MaterialFlowFixture, APITestCase):
    raw_fabric = test_unified_orders.UnifiedOutsourcingOrderApiTests.raw_fabric

    def test_regular_order_partial_return_preserves_distinct_input_and_output_units(self):
        order_id = self.raw_fabric(returned=True)
        rows, _ = self.scan(manager_context(self.f.employee))
        item, = rows
        self.assertEqual(item.key, 'ORIGINAL:' + order_id)
        self.assertTrue(item.active)
        self.assertIn('外发部分回货', item.evidence['reasons'])
        self.assertEqual(item.evidence['dispatched'], [{'unit': '米', 'quantity': '150'}])
        self.assertEqual(item.evidence['returned'], [{'unit': '套', 'quantity': '1'}])


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class InspectionSewingTests(ExternalScan, SewingGroupFixture, APITestCase):
    def test_receipt_of_first_product_does_not_hide_other_product_in_same_group(self):
        created = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(created.status_code, 201, created.data)
        group = created.data['data']
        first, second = [row['id'] for row in group['sewing_products']]

        def receive(etag, pairs):
            products = [{'plan_id': pk, 'lines': [{'order_line_id': str(TubeOutsourcingLine.objects.get(order=pk).pk),
                         'received_quantity': qty, 'zone_id': str(self.semi_zone.pk)}]} for pk, qty in pairs]
            response = self.client.post(BASE + group['id'] + '/plan-receipt/', {
                'client_request_id': str(uuid4()), 'receipt_date': str(timezone.localdate()),
                'warehouse_id': str(self.semi_zone.warehouse_id), 'products': products,
            }, format='json', HTTP_IF_MATCH=etag)
            self.assertEqual(response.status_code, 200, response.data)
            return response['ETag']

        etag = receive(group['etag'], [(first, 100), (second, 10)])
        request = manager_context(self.employee)
        rows, _ = self.scan(request)
        alert, = rows
        self.assertTrue(alert.active)
        self.assertEqual(alert.evidence['receipt_percent'], 55)
        receive(etag, [(second, 90)])
        current, _ = self.scan(request, rows)
        resolved, = current
        self.assertEqual((resolved.key, resolved.active, resolved.evidence['receipt_percent']), (alert.key, False, 100))
