"""跟进任务只凭已确认的成品入库核实，覆盖按款和分批两种口径。"""
from datetime import timedelta
import json
from unittest.mock import patch

from django.db import DatabaseError, connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionDeliveryBatch, ProductionTaskProduct
from apps.production_tasks.tests import test_dashboard_api as dashboard
from apps.reference_data.models import ProductionUnit
from apps.workflow.factory_access import manager_context
from ..coordination_evidence import delivery_evidence


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class CoordinationEvidenceTests(dashboard.DashboardFixture, APITestCase):
    receipt = dashboard.ProductionDashboardApiTests.receipt

    def setUp(self):
        super().setUp()
        self.grant('inventory.view_finishedgoodsreceipt')
        self.now = timezone.localtime()

    def evidence(self, task):
        self.notes = []
        with CaptureQueriesContext(connection) as sql:
            result = delivery_evidence(manager_context(self.employee), task, self.now, self.notes)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                             or 'nextval(' in q['sql'].lower() for q in sql))
        self.assertNotRegex(json.dumps(result), r'price|amount|currency|customer|contract|quotation')
        return result

    def extra(self, task, unit):
        return ProductionTaskProduct.objects.create(
            production_task=task, line_number=2, product_name_snapshot='第二款', quantity=50, unit=unit,
            currency=self.currency, unit_price=1, total_amount=50, exchange_rate=1)

    def split(self, task, quantities):
        task.delivery_method = 'SPLIT'
        task.save(update_fields=['delivery_method'])
        for i, qty in enumerate(quantities, 1):
            ProductionDeliveryBatch.objects.create(production_task=task, line_number=i, quantity=qty,
                                                   delivery_date=self.today + timedelta(days=3 - 2 * i))

    def test_completed_single_requires_each_product_never_offsets_over_receipt(self):
        task = self.task('DONE', -2, status='COMPLETED')
        self.receipt(task.products.get(), 'MORE', 160)
        second = self.extra(task, self.unit)
        data = self.evidence(task)
        self.assertEqual(data['state'], 'GAP')
        first, last = data['items']
        self.assertEqual((first['received'], first['state']), ('100', 'VERIFIED'))
        self.assertEqual((last['received'], last['missing'], last['overdue_days']), ('0', '50', 2))
        self.receipt(second, 'BALANCE', 50)
        data = self.evidence(task)
        self.assertEqual(data['state'], 'VERIFIED')
        self.assertIn('客户签收', data['basis'])

    def test_pending_and_future_receipts_excluded(self):
        task = self.task('PENDING')
        product = task.products.get()
        self.receipt(product, 'CONFIRMED', 10)
        pending = self.receipt(product, 'WAIT', 90)
        pending.status = 'PENDING'
        pending.save(update_fields=['status'])
        future = self.receipt(product, 'FUTURE', 90)
        future.received_at = self.now + timedelta(days=1)
        future.save(update_fields=['received_at'])
        item, = self.evidence(task)['items']
        self.assertEqual((item['state'], item['received'], item['missing']), ('GAP', '10', '90'))

    def test_split_order_by_due_date_including_future_batches(self):
        task = self.task('BATCH', 20)
        self.split(task, [70, 30])
        product = task.products.get()
        self.receipt(product, 'PART', 45)
        data = self.evidence(task)
        self.assertEqual(data['state'], 'GAP')
        early, late = data['items']
        self.assertEqual((early['batch'], early['required_to_date'], early['state']), (2, '30', 'VERIFIED'))
        self.assertEqual((late['batch'], late['quantity'], late['required_to_date'], late['missing']),
                         (1, '70', '100', '55'))
        self.receipt(product, 'REST', 55)
        self.assertEqual(self.evidence(task)['state'], 'VERIFIED')

    def test_no_or_inconsistent_batches_never_prove_delivery(self):
        for key, quantities in [('NONE', []), ('SHORT', [40]), ('MORE', [20, 100])]:
            with self.subTest(key):
                task = self.task(key)
                self.split(task, quantities)
                self.receipt(task.products.get(), key, 100)
                self.assertEqual(self.evidence(task)['state'], 'UNKNOWN')
                self.assertTrue(self.notes)

    def test_units_must_match_receipt_and_batch(self):
        task = self.task('UNIT')
        unit = ProductionUnit.objects.create(unit_code='COORD-SET', unit_name='跟进套')
        wrong = self.receipt(task.products.get(), 'WRONG', 100)
        wrong.unit = unit
        wrong.save(update_fields=['unit'])
        self.receipt(self.extra(task, unit), 'VALID', 50)
        data = self.evidence(task)
        self.assertEqual(data['state'], 'UNKNOWN')
        self.assertEqual([row['received'] for row in data['items']], [None, '50'])
        self.split(task, [150])
        item, = self.evidence(task)['items']
        self.assertEqual((item['state'], item['unit'], item['missing']), ('UNKNOWN', None, None))

    def test_cancellation_and_hidden_task(self):
        task = self.task('CANCEL', status='CANCELLED')
        self.assertEqual(self.evidence(task)['state'], 'CANCELLED')
        hidden = self.task('HIDDEN', employee=Employee.objects.create(employee_code='E-HIDDEN', display_name='其他员工'))
        result = self.evidence(hidden)
        self.assertEqual((result['state'], result['items']), ('UNKNOWN', []))

    def test_receipt_source_unavailable_or_permission_lost_not_counted_as_zero(self):
        task = self.task('DENIED')
        self.receipt(task.products.get(), 'FULL', 100)
        with patch('apps.assistant_api.inspection_production.record_queryset', side_effect=DatabaseError):
            self.assertEqual(self.evidence(task)['state'], 'UNKNOWN')
            self.assertTrue(any('来源暂不可用' in s for s in self.notes))
        self.user.user_permissions.clear()
        self.grant('production_tasks.view_productiontask')
        data = self.evidence(task)
        self.assertEqual(data['state'], 'UNKNOWN')
        self.assertIsNone(data['items'][0]['received'])
        self.assertIsNone(data['items'][0]['missing'])
        self.assertTrue(self.notes)
