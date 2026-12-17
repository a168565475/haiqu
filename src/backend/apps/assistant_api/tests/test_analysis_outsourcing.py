"""用真实 ERP 回货、冲正和分批收发验证加工厂回货履约分析。"""
from datetime import timedelta
import json
from uuid import uuid4

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.outsourcing.models import OutsourcingFactory, OutsourcingFactoryCraft, OutsourcingOrder, TubeOutsourcingLine
from apps.outsourcing.tests import test_unified_orders
from apps.outsourcing.tests.test_material_flow import MaterialFlowFixture
from apps.outsourcing.tests.test_plan_record_corrections import CorrectionApiMixin
from apps.outsourcing.tests.test_sewing_group import BASE, SewingGroupFixture
from apps.workflow.factory_access import manager_context
from apps.workshop_config.models import Craft
from ..analysis_outsourcing import outsourcing_performance
from .factory_plan_fixture import FactoryPlanFixture


class PerformanceChecks:
    def analyse(self, employee, start, end, *, request=None, **filters):
        self.notes = []
        with CaptureQueriesContext(connection) as sql:
            result = outsourcing_performance(request or manager_context(employee), start, end, self.notes, **filters)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                             or 'nextval(' in q['sql'].lower() for q in sql))
        self.assertNotRegex(json.dumps(result), 'price|amount|customer|remark|quotation|currency|contract_number')
        return result


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class FactoryPerformanceTests(PerformanceChecks, ScopedActorMixin, CorrectionApiMixin, FactoryPlanFixture, APITestCase):
    def planned(self, due):
        payload = self.plan_order_payload(quantity='200')
        payload.update(planned_dispatch_date=str(due - timedelta(days=1)), expected_return_date=str(due))
        return self.post_order(payload).data['data']

    def test_period_uses_actual_business_date_and_first_fulfilment_not_latest_update(self):
        today = timezone.localdate()
        due = today - timedelta(days=3)
        order = self.planned(due)
        for _ in range(2):
            order = self.write_plan(order, 'dispatch', {**self.dispatch_payload(), 'actual_dispatch_date': str(due)})
        order = self.write_plan(order, 'receipt', {**self.receipt_payload(order, '80'), 'receipt_date': str(due)})
        partial_at = today - timedelta(days=2)
        final_at = today - timedelta(days=1)
        order = self.write_plan(order, 'receipt', {**self.receipt_payload(order, '120'), 'receipt_date': str(final_at)})
        self.write_plan(order, 'receipt', self.receipt_payload(order, '10'))
        before = self.receipt_snapshot()
        closed = self.analyse(self.employee, due, due)
        self.assertEqual((closed['summary']['overdue_open'], closed['summary']['eligible']), (1, 1))
        partial = self.analyse(self.employee, due, partial_at)
        self.assertEqual(partial['summary']['overdue_open'], 1)
        self.assertEqual(partial['summary']['partial'], 1)
        self.assertEqual(partial['items'][0]['quantities'][0]['missing'], '120')
        self.assertIsNone(partial['items'][0]['fulfilled_on'])
        finished = self.analyse(self.employee, due, today, task_number=self.task.task_number)
        row, = finished['items']
        self.assertEqual((row['number'], row['status'], row['late_days']), (order['order_number'], 'LATE_RETURNED', 2))
        self.assertEqual((row['fulfilled_on'], row['last_delivery']), (str(final_at), str(today)))
        self.assertEqual(finished['factories'][0]['on_time_rate'], '0.00')
        self.assertEqual(self.analyse(self.employee, partial_at, today)['summary']['orders'], 0)
        self.assertEqual(self.analyse(self.employee, due, today, task_number='NO-SUCH-TASK')['items'], [])
        self.assertEqual(before, self.receipt_snapshot())

    def test_untouched_future_receipts_and_voided_receipts_never_count_as_delivered(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        order = self.planned(yesterday)
        self.assertEqual(self.analyse(self.employee, yesterday, today)['summary']['orders'], 0)
        order = self.write_plan(order, 'receipt', self.receipt_payload(order, '200'))
        self.assertEqual(self.analyse(self.employee, yesterday, yesterday)['summary']['orders'], 0)
        changed = self.correct(order, self.correction_payload(order, 'RECEIPT', quantity=200))
        actual = self.analyse(self.employee, yesterday, yesterday)
        self.assertEqual(actual['summary']['on_time'], 1)
        self.assertEqual(actual['summary']['on_time_rate'], '100.00')
        self.correct(changed, self.correction_payload(changed, 'RECEIPT', operation='DELETE'))
        self.assertEqual(self.analyse(self.employee, yesterday, today)['items'], [])

    def test_same_factory_rate_excludes_today_unfinished_and_pagination_keeps_summary(self):
        today = timezone.localdate()
        due = today - timedelta(days=1)
        late = self.planned(due)
        self.write_plan(late, 'receipt', self.receipt_payload(late, '200'))
        other = self.extra_product(2)
        planned = other.plan()
        other.write_plan(planned, 'receipt', other.receipt_payload(planned, '200'))
        self.extra_product(3).dispatched()
        result = self.analyse(self.employee, due, today)
        company, = result['factories']
        self.assertEqual((company['orders'], company['eligible'], company['due_today']), (3, 2, 1))
        self.assertEqual((company['overdue'], company['on_time_rate']), (1, '50.00'))
        page = self.analyse(self.employee, due, today, page=2)
        self.assertEqual(page['items'], [])
        self.assertEqual(page['summary'], result['summary'])

    def test_multi_factory_order_is_never_counted_twice_or_assigned_to_one_factory(self):
        today = timezone.localdate()
        order = self.dispatched()
        other = OutsourcingFactory.objects.get(pk=self.factory.pk)
        other.pk, other.factory_number, other.name = uuid4(), 'TUBE-ANALYSIS-SECOND', '喷塑二厂'
        other.save(force_insert=True)
        OutsourcingFactoryCraft.objects.create(factory=other, craft=self.spray, craft_name_snapshot=self.spray.name)
        payload = self.dispatch_payload(quantity='10')
        payload['lines'][0]['factory_id'] = str(other.pk)
        order = self.write_plan(order, 'dispatch', payload)
        self.write_plan(order, 'receipt', self.receipt_payload(order, '10'))
        data = self.analyse(self.employee, today, today)
        self.assertEqual((data['summary']['orders'], data['summary']['unattributed']), (1, 1))
        self.assertEqual(data['factories'], [])
        self.assertIsNone(data['summary']['on_time_rate'])
        self.assertTrue(any('多厂' in warning for warning in self.notes))

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                       SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_missing_or_narrowed_outsourcing_scope_never_exposes_factory(self):
        today = timezone.localdate()
        self.dispatched()
        self.scoped_actor()

        def restricted():
            context = self.scoped_request()
            context.parser_context = {}
            return self.analyse(self.scope_employee, today, today, request=context)

        self.assertIsNone(restricted())
        self.assertTrue(any('查看权限' in warning for warning in self.notes))
        other = Craft.objects.create(name='履约其他工艺', craft_type='EXTERNAL', outsourcing_code='SEWING')
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [other])
        self.assertEqual(restricted()['items'], [])
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [self.spray])
        self.assertEqual(restricted()['factories'][0]['factory_name'], self.factory.name)


@override_settings(TUBE_OUTSOURCING_ENABLED=False)
class OriginalPerformanceTests(PerformanceChecks, MaterialFlowFixture, APITestCase):
    raw_fabric = test_unified_orders.UnifiedOutsourcingOrderApiTests.raw_fabric

    def test_legacy_uses_allocation_output_units_not_input_meters(self):
        today = timezone.localdate()
        pk = self.raw_fabric(returned=True)
        OutsourcingOrder.objects.filter(pk=pk).update(delivery_date=today)
        result = self.analyse(self.f.employee, today, today)
        row, = result['items']
        self.assertEqual(row['id'], pk)
        total, = row['quantities']
        self.assertEqual((total['unit'], total['target'], total['received'], total['missing']), ('套', '100', '1', '99'))


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class GroupPerformanceTests(PerformanceChecks, SewingGroupFixture, APITestCase):
    def test_group_counted_once_and_overage_cannot_cover_other_part(self):
        today = timezone.localdate()
        response = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        group = response.data['data']
        products = []
        for product, amount in zip(group['sewing_products'], [130, 70]):
            pk = product['id']
            line = TubeOutsourcingLine.objects.get(order=pk)
            products.append({'plan_id': pk, 'lines': [{'order_line_id': str(line.pk),
                             'received_quantity': amount, 'zone_id': str(self.semi_zone.pk)}]})
        received = self.client.post(BASE + group['id'] + '/plan-receipt/', {
            'client_request_id': str(uuid4()), 'receipt_date': str(today),
            'warehouse_id': str(self.semi_zone.warehouse_id), 'products': products,
        }, format='json', HTTP_IF_MATCH=group['etag'])
        self.assertEqual(received.status_code, 200, received.data)
        result = self.analyse(self.employee, today, today)
        row, = result['items']
        self.assertEqual((row['quantities'][0]['received'], row['quantities'][0]['missing']), ('200', '30'))
        self.assertEqual(result['summary']['partial'], 1)
