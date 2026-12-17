"""明日准备分析使用已有生产、领料、采购、派工和外发流程的真实测试记录。"""
from copy import copy
from datetime import timedelta
from decimal import Decimal
import json
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from apps.inventory.models import MaterialStockBalance
from apps.material_issues.tests import test_material_issue_api as issue_tests
from apps.material_issues.tests.factories import ensure_stock_test_references, issue_review_client
from apps.organizations.models import Employee
from apps.procurement.models import PurchaseOrder
from apps.procurement.tests import test_tracking_queries as purchase_tests
from apps.procurement.tests.group_test_fixtures import ensure_group_test_reference_data
from apps.production_tasks.models import ProductionTask
from apps.production_tasks.tests import test_dashboard_api as dashboard
from apps.workflow.factory_access import manager_context
from apps.workflow.models import FactoryIssue
from apps.workshop_reporting.models import WageSchemeLine
from ..analysis_readiness import tomorrow_readiness
from ..inspection import scope_key
from . import test_factory_work as work
from .factory_plan_fixture import FactoryPlanFixture


class ReadinessChecks:
    def tomorrow(self, task):
        task.planned_start_date = timezone.localdate() + timedelta(days=1)
        task.planned_end_date = task.planned_start_date + timedelta(days=10)
        task.save(update_fields=['planned_start_date', 'planned_end_date'])
        return task

    def read(self, **filters):
        self.employee.refresh_from_db()
        self.warnings = []
        with CaptureQueriesContext(connection) as queries:
            data = tomorrow_readiness(manager_context(self.employee), timezone.localtime(), self.warnings, **filters)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                             or 'nextval(' in q['sql'].lower() for q in queries))
        self.assertNotRegex(json.dumps([data, self.warnings], ensure_ascii=False),
                            'customer|quotation|price|amount|supplier|currency|客户|金额|SECRET')
        self.assertEqual(sum(data['counts'].values()), data['total'])
        return data

    def one(self):
        row, = self.read()['items']
        return row


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class ReadinessScopeTests(ReadinessChecks, dashboard.DashboardFixture, APITestCase):
    reporting_data = dashboard.ProductionDashboardApiTests.reporting_data

    def test_no_evidence_is_not_zero_or_ready(self):
        task = self.tomorrow(self.task('PENDING', 5))
        self.schedule(task)
        row = self.one()
        self.assertEqual(row['state'], 'VERIFY')
        self.assertIsNone(row['products'][0]['scheduled'])
        self.assertIsNone(row['products'][0]['bom'])
        self.assertIsNone(row['materials'])
        self.assertIsNone(row['purchase_pending'])
        self.assertIsNone(row['commitments'])
        self.assertTrue(self.warnings)
        self.grant('production_scheduling.view_productionschedule', 'boms.view_bom')
        row = self.one()
        self.assertTrue(row['products'][0]['scheduled'])
        self.assertEqual(row['products'][0]['bom']['status'], 'MISSING')
        self.assertEqual(row['state'], 'NEEDS_ACTION')
        self.user.user_permissions.clear()
        with self.assertRaises(PermissionDenied):
            self.read()

    def test_scope_date_filter_and_totals_before_paging(self):
        for i in range(21):
            self.tomorrow(self.task(f'PAGE-{i:02}', 5))
        other = Employee.objects.create(employee_code='OTHER-READY', display_name='其他业务员')
        self.tomorrow(self.task('SECRET', 4, employee=other))
        self.tomorrow(self.task('END', 4, status='COMPLETED'))
        self.task('LATER', 10)
        first, second = self.read(), self.read(page=2)
        self.assertEqual((first['total'], first['counts']['VERIFY'], len(first['items']), first['more']),
                         (21, 21, 20, True))
        self.assertEqual((second['total'], len(second['items']), second['more']), (21, 1, False))
        self.assertEqual(self.read(task_number='DASH-SECRET')['total'], 0)
        self.assertEqual(self.read(task_number='dash-page-20')['items'], second['items'])

    def test_incomplete_stage_and_unknown_assignment_are_not_accepted_as_complete(self):
        self.grant('production_scheduling.view_productionschedule', 'workshop_reporting.view_workreport',
                   'workshop_reporting.view_all_workreport')
        self.reporting_data()
        self.tomorrow(ProductionTask.objects.get(task_number='DASH-REPORT'))
        lines = WageSchemeLine.objects.filter(scheme__product_line__production_task__task_number='DASH-REPORT')
        lines.update(order_quantity_snapshot=100)
        row = self.one()
        self.assertEqual(row['state'], 'NEEDS_ACTION')
        self.assertIs(row['products'][0]['prior_stages'][0]['complete'], False)
        lines.update(required_quantity_snapshot=None)
        row = self.one()
        self.assertIsNone(row['products'][0]['prior_stages'][0]['complete'])
        self.assertNotEqual(row['state'], 'READY')


class ReadinessStockTests(ReadinessChecks, APITestCase):
    _plan_source = issue_tests.MaterialIssueApiTests._plan_source
    _requirements = issue_tests.MaterialIssueApiTests._requirements
    _create_issue = issue_tests.MaterialIssueApiTests._create_issue

    def setUp(self):
        ensure_stock_test_references()
        issue_tests.MaterialIssueApiTests.setUp(self)
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='boms', codename='view_bom'))
        self.tomorrow(self.task)

    def test_unissued_is_not_a_stock_shortage_and_stock_permission_is_independent(self):
        row = self.one()
        self.assertEqual(row['materials']['state'], 'UNISSUED')
        self.assertEqual(Decimal(row['materials']['items'][0]['unissued_quantity']), 500)
        self.assertEqual(row['products'][0]['bom']['status'], 'VERIFIED')
        MaterialStockBalance.objects.filter(raw_material=self.raw_material).update(quantity=400)
        stock = self.one()['materials']
        self.assertEqual(stock['state'], 'SHORT')
        self.assertEqual(Decimal(stock['items'][0]['stock_shortfall']), 100)
        self.user.user_permissions.remove(Permission.objects.get(
            content_type__app_label='inventory', codename='view_materialstockbalance'))
        restricted = self.one()['materials']
        self.assertEqual(restricted['state'], 'UNISSUED')
        self.assertNotIn('stock_shortfall', restricted['items'][0])

    def test_issued_requires_actual_proof_and_latest_bom_is_checked_separately(self):
        draft = self._create_issue('500')
        url = f"/api/v1/material-issues/{draft.data['data']['id']}/"
        pending = self.client.post(url+'submit/', {}, format='json', HTTP_IF_MATCH=draft['ETag'])
        self.assertEqual(self.one()['materials']['state'], 'UNISSUED')
        result = issue_review_client().post(url+'confirm-issue/', {'request_id': str(uuid4())},
                                            format='json', HTTP_IF_MATCH=pending['ETag'])
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(self.one()['materials']['state'], 'ISSUED')
        newer = copy(self.bom)
        newer.pk, newer.version_number = uuid4(), 2
        newer.bom_number, newer.status = 'BOM-NEXT-2', 'PENDING_CONFIRMATION'
        newer.save(force_insert=True)
        row = self.one()
        self.assertEqual(row['products'][0]['bom'], {'status': 'PENDING_CONFIRMATION', 'version': 2})
        self.assertEqual(row['state'], 'NEEDS_ACTION')


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class ReadinessOutsideTests(ReadinessChecks, FactoryPlanFixture, APITestCase):
    def test_plan_outstanding_is_measured_against_bom_without_disclosing_order_terms(self):
        order = self.dispatched()
        self.write_plan(order, 'receipt', self.receipt_payload(order, '80'))
        self.tomorrow(self.task)
        snapshot = self.receipt_snapshot()
        product = self.one()['products'][0]
        line, = [line for part in product['outsourcing'] for line in part['items']]
        self.assertEqual(Decimal(line['remaining_quantity']), 120)
        self.assertEqual(self.receipt_snapshot(), snapshot)


@override_settings(PURCHASE_TRACKING_ENABLED=False, PURCHASE_TRACKING_POLICY_ENABLED=False)
class ReadinessArrivalsTests(ReadinessChecks, APITestCase):
    fixture = purchase_tests.TrackingQueryTests
    make_task = fixture.make_task
    make_product_line = fixture.make_product_line
    make_bom = fixture.make_bom
    get_source = fixture.get_source
    detail = fixture.detail
    batch_payload = fixture.batch_payload
    batch = fixture.batch
    inbound = fixture.inbound

    def test_open_purchase_is_not_counted_as_stock(self):
        ensure_group_test_reference_data()
        self.fixture.setUp(self)
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='production_tasks', codename='view_productiontask'))
        order = self.batch('100')
        line = PurchaseOrder.objects.get(pk=order['id']).lines.get()
        self.inbound(order, '60')
        self.tomorrow(self.task)
        line.delivery_date = self.task.planned_start_date
        line.save(update_fields=['delivery_date'])
        purchase, = self.one()['purchase_pending']['items']
        self.assertEqual(Decimal(purchase['unreceived_quantity']), 40)
        self.assertEqual(purchase['delivery_date'], str(self.task.planned_start_date))


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False, FACTORY_INSPECTION_ENABLED=True,
                   CACHES={name: {**cfg, 'LOCATION': 'readiness-' + name} for name, cfg in work.CACHES.items()},
                   FACTORY_MCP_ORIGIN='http://127.0.0.1:8080', MODULE_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True)
class ReadinessCommitmentTests(ReadinessChecks, APITestCase):
    preview = work.FactoryWorkMcpTests.preview
    apply = work.FactoryWorkMcpTests.apply

    def test_only_tomorrow_visible_promises_and_no_free_text(self):
        work.FactoryWorkMcpTests.setUp(self)
        self.tomorrow(self.task)
        now = timezone.localtime()
        due = now + timedelta(days=1)
        result = self.apply('factory_work_create', {**self.params, 'title': 'SECRET', 'due_at': due.isoformat()})
        current = scope_key(manager_context(self.employee))
        for key, scope, day in [('visible', current, due), ('hidden', 'other', due), ('later', current, due + timedelta(days=1))]:
            FactoryIssue.objects.create(manager=self.employee, scope=scope, domain='materials', rule='MATERIAL_UNISSUED',
                key=key, title='SECRET', task_number=self.task.task_number, severity='IMPORTANT', status='TRACKING',
                evidence={'commitment': {'target': '30', 'unit': '支'}}, first_seen_at=now, checked_at=now, due_at=day)
        commitments = self.one()['commitments']
        self.assertEqual(len(commitments), 2)
        self.assertEqual([c['work_number'] for c in commitments if 'work_number' in c], [result['number']])
        self.assertEqual([c['target'] for c in commitments if 'issue_id' in c], ['30'])
