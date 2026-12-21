"""用现有生产看板夹具验证车间任务、实际报工、派工与负荷的边界。"""
from datetime import timedelta
import json

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleGrantResource
from apps.access_control.tests.test_resource_scopes import grant_workshop_role
from apps.organizations.models import Employee
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.production_tasks.models import ProductionDeliveryBatch
from apps.production_tasks.tests import test_dashboard_api as dashboard
from apps.reference_data.models import ProductionUnit
from apps.workflow.factory_access import manager_context
from apps.workshop_config.models import Operation
from apps.workshop_reporting.models import (
    EmployeeWorkAssignment, WageSchemeLine, WorkItem, WorkReportLine,
)
from ..analysis_workshops import assignment_coverage, bottlenecks, workshop_load


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=True,
                   FACTORY_INSPECTION_STALE_DAYS=2)
class WorkshopAnalysisTests(dashboard.DashboardFixture, APITestCase):
    reporting_data = dashboard.ProductionDashboardApiTests.reporting_data
    receipt = dashboard.ProductionDashboardApiTests.receipt

    def setUp(self):
        super().setUp()
        self.now = timezone.localtime()
        self.grant('production_scheduling.view_productionschedule', 'workshop_reporting.view_workreport')
        self.shop = self.reporting_data()
        self.report_grants = grant_workshop_role(self.employee, ['workshop_reporting.view_workreport'], [self.shop])
        self.line = WageSchemeLine.objects.get(scheme__scheme_number='DASH-SCHEME')
        self.plan = self.line.scheme.schedule_product
        self.worker = WorkReportLine.objects.filter(work_item=self.line.work_item).first().workshop_employee

    def read(self, method=workshop_load, *, after=0, **args):
        self.notes = []
        with CaptureQueriesContext(connection) as sql:
            data = method(manager_context(self.employee), self.now + timedelta(days=after), self.notes, **args)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) or
                             'nextval(' in q['sql'].lower() for q in sql))
        self.assertNotRegex(json.dumps(data, ensure_ascii=False), 'price|amount|customer|quotation|currency|工价|看板工人')
        return data

    def assign(self, item):
        EmployeeWorkAssignment.objects.create(employee=self.worker, schedule_product=self.plan, work_item=item)

    def test_partial_report_assignment_and_last_report_use_existing_scope(self):
        data = self.read()
        row, = data['items']
        self.assertEqual((row['task_number'], row['workshop']), ('DASH-REPORT', self.shop.name))
        self.assertEqual(row['unassigned_count'], 1)
        job, = row['operations']
        self.assertEqual((job['today'], job['reported'], job['remaining']), ('15', '25', '75'))
        self.assertEqual(data['workshops'][0]['planned_by_unit'], {self.unit.unit_name: 100})
        self.assign(self.line.work_item)
        late = self.read(bottlenecks, after=2)['items'][0]
        self.assertEqual((late['unassigned_count'], late['employee_count']), (0, 1))
        self.assertEqual((late['operations'][0]['today'], late['operations'][0]['last_report_date']),
                         ('0', str(self.today)))
        self.assertTrue(late['operations'][0]['stale'])
        self.assertIn('已过工序计划日', late['signals'][0])
        self.assertTrue(late['suggestion'])
        self.assertEqual(late['priority'], 'URGENT')
        self.worker.workshop_status = 'LEFT'
        self.worker.save(update_fields=['workshop_status'])
        self.assertEqual(self.read()['items'][0]['unassigned_count'], 1)

    def test_multiple_operations_not_added_to_product_quantity_and_worker_deduplicated(self):
        first = self.line
        operation = Operation.objects.create(operation_number='AN-02', craft=first.work_item.craft,
                                             name='弯管', reporting_unit=self.unit)
        other = WorkItem.objects.create(product_line=self.plan.product_line, workshop=self.shop,
            craft=first.work_item.craft, operation=operation, unit=self.unit, identity_key='an-02', display_name='弯管')
        WageSchemeLine.objects.create(scheme=first.scheme, work_item=other, line_number=2,
            display_name_snapshot='弯管', craft_name_snapshot='看板金工', operation_name_snapshot='弯管',
            operation_number_snapshot='AN-02', unit_name_snapshot=self.unit.unit_name, required_quantity_snapshot=200,
            declared_price=1)
        self.assign(first.work_item)
        self.assign(other)
        data = self.read()
        self.assertEqual(data['workshops'][0]['planned_by_unit'], {self.unit.unit_name: 100})
        self.assertEqual(data['items'][0]['employee_count'], 1)
        self.assertCountEqual([op['remaining'] for op in data['items'][0]['operations']], ['75', '200'])
        coverage = assignment_coverage(manager_context(self.employee), [self.plan], self.today + timedelta(days=1), [])
        self.assertEqual(coverage[self.plan.pk], {'operation_count': 2, 'open_count': 2,
                                                 'unassigned_count': 0, 'employee_count': 1})

    def test_unreported_or_unauthorized_never_becomes_a_confirmed_delay(self):
        RoleGrantResource.objects.filter(grant__in=self.report_grants).delete()
        self.assertEqual(self.read()['items'], [])
        self.assertTrue(any('权限' in note for note in self.notes))
        self.assertEqual(assignment_coverage(manager_context(self.employee), [self.plan], self.today, []), {})
        self.grant('workshop_reporting.view_all_workreport')
        self.line.required_quantity_snapshot = None
        self.line.save(update_fields=['required_quantity_snapshot'])
        row, = self.read(bottlenecks, after=2)['items']
        self.assertTrue(row['progress_incomplete'])
        self.assertEqual(row['signals'], ['工序依据不完整'])
        self.assertEqual(assignment_coverage(manager_context(self.employee), [self.plan], self.today, []), {})
        self.user.user_permissions.clear()
        self.grant('production_tasks.view_productiontask')
        self.assertIsNone(self.read())
        self.assertTrue(self.notes)

    def test_missing_evidence_is_not_an_urgent_risk_even_when_past_due(self):
        plan = self.schedule(self.task('A-UNKNOWN', offset=-3)).products.get()
        ProductionScheduleProductCraft.objects.create(schedule_product=plan, craft=self.line.work_item.craft,
            craft_type_snapshot='INTERNAL', craft_name_snapshot='看板金工', plan_category='METAL')
        result = self.read(bottlenecks, after=2)
        self.assertEqual([row['priority'] for row in result['items']], ['URGENT', 'VERIFY'])
        for counts in (result, result['workshops'][0]):
            self.assertEqual((counts['risk_count'], counts['verify_count']), (1, 1))

    def test_complete_and_cancelled_excluded_from_candidates_and_foreign_tasks_hidden(self):
        self.line.required_quantity_snapshot = 25
        self.line.save(update_fields=['required_quantity_snapshot'])
        self.assertEqual(self.read(bottlenecks, after=2)['items'], [])
        self.grant('production_scheduling.view_all_productionschedule')
        other = Employee.objects.create(employee_code='LOAD-OTHER', display_name='其他人员')
        for name, actor, status in [('OTHER', other, 'IN_PRODUCTION'), ('CLOSED', self.employee, 'CANCELLED')]:
            plan = self.schedule(self.task(name, employee=actor, status=status)).products.get()
            ProductionScheduleProductCraft.objects.create(schedule_product=plan, craft=self.line.work_item.craft,
                craft_type_snapshot='INTERNAL', craft_name_snapshot='看板金工', plan_category='METAL')
        self.assertEqual(self.read(task_number='DASH-OTHER')['items'], [])
        self.assertEqual(self.read()['task_count'], 1)

    def test_split_order_prioritizes_first_uncovered_batch_using_confirmed_receipts(self):
        task = self.plan.schedule.production_task
        task.delivery_method = 'SPLIT'
        task.save(update_fields=['delivery_method'])
        for n, qty in ((1, 30), (2, 70)):
            ProductionDeliveryBatch.objects.create(production_task=task, line_number=n, quantity=qty,
                                                   delivery_date=self.today + timedelta(days=n))
        self.assertIsNone(self.read()['items'][0]['delivery_date'])
        self.grant('inventory.view_finishedgoodsreceipt')
        self.receipt(self.plan.product_line, 'LOAD-BATCH', 30)
        row, = self.read()['items']
        self.assertEqual((row['batch'], row['delivery_date']), (2, str(self.today + timedelta(days=2))))

    def test_different_units_and_full_summary_across_pages(self):
        second_unit = ProductionUnit.objects.create(unit_code='S-U', unit_name='看板套')
        for index in range(20):
            task = self.task(f'MORE-{index:02}')
            if index == 0:
                task.products.update(unit=second_unit)
            plan = self.schedule(task).products.get()
            ProductionScheduleProductCraft.objects.create(schedule_product=plan, craft=self.line.work_item.craft,
                craft_type_snapshot='INTERNAL', craft_name_snapshot='看板金工', plan_category='METAL')
        first, second = self.read(), self.read(page=2)
        self.assertEqual((len(first['items']), first['more'], len(second['items']), second['more']), (20, True, 1, False))
        self.assertEqual(first['workshops'], second['workshops'])
        self.assertEqual(second['workshops'][0]['planned_by_unit'], {self.unit.unit_name: 2000, second_unit.unit_name: 100})
        self.assertEqual(self.read(task_number='DASH-MORE-01')['total'], 1)
