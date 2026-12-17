from datetime import timedelta
import json

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.production_tasks.models import ProductionDeliveryBatch, ProductionTask
from apps.production_tasks.tests import test_dashboard_api as dashboard
from apps.reference_data.models import ProductionUnit
from apps.workshop_config.models import Craft, Workshop
from apps.workshop_reporting.models import WageSchemeLine, WorkshopPlanExecution
from apps.workflow.factory_access import manager_context
from ..inspection_production import inspect


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False,
                   ASSISTANT_DELIVERY_RISK_DAYS=7, FACTORY_INSPECTION_STALE_DAYS=2)
class InspectionProductionTests(dashboard.DashboardFixture, APITestCase):
    receipt = dashboard.ProductionDashboardApiTests.receipt
    reporting_data = dashboard.ProductionDashboardApiTests.reporting_data

    def setUp(self):
        super().setUp()
        self.now = timezone.localtime()
        self.grant('production_scheduling.view_productionschedule', 'inventory.view_finishedgoodsreceipt')

    def scan(self, previous=(), *, after=0):
        with CaptureQueriesContext(connection) as sql:
            rows, warnings = inspect(manager_context(self.employee), self.now + timedelta(days=after), previous)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) for q in sql))
        evidence = json.dumps([row.evidence for row in rows])
        for token in ('customer_name', 'amount', 'price', 'quotation'):
            self.assertNotIn(token, evidence)
        self.assertEqual(len(rows), len({(row.rule, row.key) for row in rows}))
        return rows, warnings

    def test_single_task_schedule_gap_becomes_overdue_and_only_actual_receipt_clears_it(self):
        task = self.task('SINGLE', 3)
        plan = self.schedule(task).products.get()
        plan.planned_quantity = 60
        plan.save(update_fields=['planned_quantity'])
        self.task('TOO-FAR', 8)
        self.task('DRAFT', -2, 'DRAFT')
        rows, _ = self.scan()
        gap, = (r for r in rows if r.rule == 'DELIVERY_GAP')
        self.assertEqual((gap.severity, gap.evidence['planned_by_due']), ('IMPORTANT', '60'))
        self.receipt(plan.product_line, 'PART', 40)
        late, _ = self.scan([gap], after=4)
        same, = (r for r in late if r.key == gap.key)
        self.assertEqual((same.severity, same.evidence['missing']), ('URGENT', '60'))
        task.status = 'COMPLETED'
        task.save(update_fields=['status'])
        current, _ = self.scan([gap], after=4)
        self.assertTrue(next(r for r in current if r.key == gap.key).active)
        self.receipt(plan.product_line, 'REST', 60)
        current, _ = self.scan([gap], after=4)
        self.assertFalse(next(r for r in current if r.key == gap.key).active)

    def test_split_uses_cumulative_batch_quantity_and_skips_missing_batch(self):
        task = self.task('SPLIT', 40)
        task.delivery_method = 'SPLIT'
        task.save(update_fields=['delivery_method'])
        rows, _ = self.scan()
        self.assertEqual({r.rule for r in rows}, {'MISSING_BATCH', 'UNSCHEDULED'})
        for n, qty in [(1, 30), (2, 70)]:
            ProductionDeliveryBatch.objects.create(production_task=task, line_number=n, quantity=qty,
                                                    delivery_date=self.today - timedelta(days=2-n))
        self.receipt(task.products.get(), 'BATCH-1', 30)
        current, _ = self.scan(rows)
        self.assertFalse(next(r for r in current if r.rule == 'MISSING_BATCH').active)
        gap, = (r for r in current if r.rule == 'DELIVERY_GAP')
        self.assertEqual((gap.evidence['batch'], gap.evidence['missing'], gap.severity), (2, '70', 'URGENT'))

    def test_missing_authorization_does_not_infer_zero_or_resolve_an_existing_shortfall(self):
        task = self.task('READY', -1, 'READY')
        task.planned_start_date = self.today
        task.save(update_fields=['planned_start_date'])
        rows, _ = self.scan()
        self.assertEqual({r.rule for r in rows}, {'START_DELAY', 'UNSCHEDULED', 'DELIVERY_GAP'})
        self.user.user_permissions.clear()
        self.grant('production_tasks.view_productiontask')
        remaining, warnings = self.scan(rows)
        self.assertEqual({r.rule for r in remaining}, {'START_DELAY'})
        self.assertTrue(any('成品入库' in w for w in warnings))
        self.assertTrue(any('排产' in w for w in warnings))

    def test_unit_mismatch_is_unknown_and_not_a_zero_balance_or_a_resolution(self):
        task = self.task('UNIT')
        self.schedule(task)
        rows, _ = self.scan()
        self.assertEqual([r.rule for r in rows], ['DELIVERY_GAP'])
        receipt = self.receipt(task.products.get(), 'MISMATCH', 100)
        receipt.unit = ProductionUnit.objects.create(unit_code='INSPECTION-BOX', unit_name='巡检箱')
        receipt.save(update_fields=['unit'])
        current, warnings = self.scan(rows)
        self.assertEqual(current, [])
        self.assertTrue(any('单位' in w for w in warnings))

    def test_reports_drive_tomorrow_warning_and_stale_stage(self):
        self.grant('workshop_reporting.view_workreport', 'workshop_reporting.view_all_workreport')
        self.reporting_data()
        task = ProductionTask.objects.get(task_number='DASH-REPORT')
        task.delivery_date = self.today + timedelta(days=1)
        task.save(update_fields=['delivery_date'])
        WageSchemeLine.objects.filter(scheme__product_line__production_task=task).update(order_quantity_snapshot=100)
        rows, _ = self.scan()
        gap, = (r for r in rows if r.rule == 'DELIVERY_GAP')
        self.assertEqual(gap.evidence['unfinished_stages'], ['金工'])
        lines = WageSchemeLine.objects.filter(scheme__product_line__production_task=task)
        lines.update(required_quantity_snapshot=None)
        uncertain, warnings = self.scan(rows)
        self.assertFalse(any(r.rule == 'DELIVERY_GAP' for r in uncertain))
        self.assertTrue(any('完成依据' in w for w in warnings))
        lines.update(required_quantity_snapshot=100)
        current, _ = self.scan(rows, after=2)
        delay, = (r for r in current if r.rule == 'STAGE_DELAY')
        self.assertEqual(delay.evidence['last_report_date'], str(self.today))

    def test_assembly_report_does_not_substitute_for_confirmed_receipt(self):
        self.grant('workshop_reporting.view_workreport', 'workshop_reporting.view_all_workreport')
        task = self.task('ASSEMBLY', 5)
        plan = self.schedule(task).products.get()
        workshop, _ = Workshop.objects.get_or_create(name='装配车间')
        craft = Craft.objects.create(craft_type='INTERNAL', workshop=workshop, name='装配巡检', plan_category='ASSEMBLY')
        ProductionScheduleProductCraft.objects.create(schedule_product=plan, craft=craft,
            craft_type_snapshot='INTERNAL', craft_name_snapshot=craft.name, plan_category='ASSEMBLY')
        WorkshopPlanExecution.objects.create(schedule_product=plan, craft=craft, status='COMPLETED',
                                             completed_at=self.now, completed_by_employee=self.employee)
        rows, _ = self.scan(after=1)
        self.assertEqual([r.rule for r in rows], ['INBOUND_PENDING'])
        self.receipt(plan.product_line, 'ASSEMBLY-RECEIPT', 100)
        current, _ = self.scan(rows, after=1)
        self.assertFalse(current[0].active)
