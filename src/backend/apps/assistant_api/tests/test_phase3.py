from uuid import uuid4
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import Resolver404, resolve
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.organizations.models import Employee
from apps.outsourcing.models import TubeOutsourcingOrder, TubePlanReceipt
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture
from apps.samples.models import SampleRequest
from apps.workshop_reporting.tests import test_punch_report_groups, test_workshop_reporting_api
from ..models import ActionReceipt
from ..write_catalog import OPERATIONS
from . import test_phase2
from .mcp_client import FactoryMcpClient
from .test_factory import CACHES


class ActionChecks:
    make_role = test_phase2.FactoryPhaseTwoTests.make_role
    client_for = test_phase2.FactoryPhaseTwoTests.client_for

    def setup_actors(self):
        codes = {code for code, _ in OPERATIONS.values()} | {
            'production_tasks.view_productiontask', 'production_tasks.change_productiontask', 'workshop_reporting.view_workreport',
            'workshop_reporting.view_wagescheme', 'production_scheduling.view_productionschedule',
            'outsourcing.view_outsourcingorder'}
        role = self.make_role('MUSE_PHASE3_OPERATIONS', codes)
        self.clients = []
        for label in ('first', 'second', 'read'):
            employee = Employee.objects.create(display_name='操作'+label, employee_code='P3-'+label.upper(),
                user=get_user_model().objects.create_user('p3-'+label))
            self.clients.append(self.client_for(employee, role if label!='read' else self.make_role('P3_READ', [])))
        caches['configuration'].delete('assistant:ip:127.0.0.1')

    def call(self, action, pk, params, key, index=0, **confirmation):
        name = 'factory_' + action.replace('-', '_')
        return self.clients[index].tool(name, id=str(pk), idempotency_key=key, parameters=params,
                                        phase='execute' if confirmation else 'preview', **confirmation)

    def apply(self, action, pk, params, index=0):
        key = str(uuid4())
        before = ActionReceipt.objects.count()
        with CaptureQueriesContext(connection) as queries:
            preview = self.call(action, pk, params, key, index)
        self.assertEqual(preview['status'], 200, (action,preview))
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) or
                             'nextval(' in q['sql'].lower() for q in queries))
        if action == 'wage-create':
            self.assertGreater(Decimal(preview['data']['after']['lines'][0]['required_quantity']), 0)
        proof = preview['data']['confirmation']
        self.assertEqual(self.call(action,pk,params,key,index,confirmation=proof,confirmed=False)['status'],400)
        first = self.call(action,pk,params,key,index,confirmation=proof,confirmed=True)
        self.assertEqual(first['status'],200,(action,first))
        receipt = first['data']
        self.assertTrue(receipt['applied'])
        replay = self.call(action,pk,params,key,index,confirmation=proof,confirmed=True)
        self.assertEqual(replay['status'],200,(action,replay))
        self.assertEqual(replay['data'],{**receipt,'replayed':True})
        self.assertEqual(ActionReceipt.objects.count(),before+1)
        self.assertEqual(AuditLog.objects.get(pk=receipt['audit_id']).after_data['source'],'factory_mcp')
        return receipt['result']


@override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'},
                   CACHES=CACHES, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True,
                   TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class FactoryWriteTests(ActionChecks, PlanApiFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.setup_actors()

    @override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS=frozenset())
    def test_closed_environment_rejects_action_token_even_with_erp_permissions(self):
        self.assertEqual(self.call('task-pause', self.task.pk, {'reason':'停机'}, 'closed')['status'], 403)
        self.assertEqual(self.call('task-pause', self.task.pk, {'reason':'停机'}, 'closed',
                                   confirmed=True, confirmation='closed')['status'], 403)
        self.assertFalse(ActionReceipt.objects.exists())

    def test_each_operation_requires_erp_permission(self):
        for action in OPERATIONS:
            with self.subTest(action=action):
                self.assertEqual(self.call(action,uuid4(),{},str(uuid4()),2)['status'],403)
        self.assertEqual(ActionReceipt.objects.count(),0)

    def test_stale_version_and_altered_params(self):
        pk = self.task.pk
        params = {'reason':'设备检修'}
        proof = self.call('task-pause',pk,params,'v')['data']['confirmation']
        self.assertEqual(self.call('task-pause',pk,{'reason':'换班'},'v',confirmation=proof,confirmed=True)['status'],409)
        self.task.save(update_fields=['updated_at'])
        self.assertEqual(self.call('task-pause',pk,params,'v',confirmation=proof,confirmed=True)['status'],409)
        self.assertFalse(ActionReceipt.objects.exists())

    def test_task_start_pause_resume_finish(self):
        self.task.status='READY'
        self.task.save()
        self.apply('task-start',self.task.pk,{'waiver_reason':'验收放行'})
        for action,status in [('task-pause','PAUSED'),('task-resume','IN_PRODUCTION'),('task-finish','COMPLETED')]:
            self.apply(action,self.task.pk,{'reason':'单项确认'})
            self.task.refresh_from_db()
            self.assertEqual(self.task.status,status)

    @override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={'task-resume'})
    def test_operation_switch(self):
        self.assertEqual(self.call('task-pause', self.task.pk, {'reason':'停机'}, 'closed')['status'], 403)
        self.assertFalse(ActionReceipt.objects.exists())

    def test_start_needs_schedule_verified_bom_and_deposit_waiver(self):
        from apps.sales_orders.models import SalesOrder
        self.task.status = 'READY'
        self.task.sales_order = SalesOrder.objects.create(order_number='P3-DEPOSIT', source_type='DIRECT',
            customer_account=self.customer, salesperson=self.employee, order_date=self.today, currency_code='CNY',
            status='CONFIRMED', deposit_required=True)
        self.task.save()
        def denied(text):
            response = self.call('task-start', self.task.pk, {}, 'invalid')
            self.assertIn(response['status'], (400,409))
            self.assertIn(text,str(response))
            self.assertFalse(ActionReceipt.objects.exists())
        from django.db import transaction
        with transaction.atomic():
            self.schedule.record_status = 'VOID'
            self.schedule.voided_at = timezone.now()
            self.schedule.void_reason = '原排产作废'
            self.schedule.voided_by_employee = self.employee
            self.schedule.save()
            denied('排产')
            transaction.set_rollback(True)
        self.bom.status = 'PENDING_CONFIRMATION'
        self.bom.save(update_fields=['status'])
        denied('BOM')
        self.bom.status = 'VERIFIED'
        self.bom.save(update_fields=['status'])
        denied('订金')
        self.apply('task-start',self.task.pk,{'waiver_reason':'厂长确认先开工'})
        self.task.refresh_from_db()
        self.assertEqual(self.task.start_waiver_reason,'厂长确认先开工')

    def test_raw_dispatch_checks_quantities_factory_and_latest_bom(self):
        order = self.plan(quantity='200')
        form = self.dispatch_payload(source='RAW_PIPE',quantity='11')
        form.pop('client_request_id')
        form['lines'][0].pop('unit_price')
        def blocked():
            response = self.call('tube-dispatch',order['id'],form,'raw')
            self.assertIn(response['status'],(400,409),response)
            self.assertFalse(TubeOutsourcingOrder.objects.filter(plan_id=order['id']).exists())
            return str(response)
        message = blocked()
        self.assertTrue(any(word in message for word in ('整数倍','整根','整除')), message)
        form['lines'][0]['quantity'] = '20001'
        blocked()
        form['lines'][0]['quantity'] = '20'
        self.bom.status = 'PENDING_CONFIRMATION'
        self.bom.save(update_fields=['status'])
        self.assertIn('BOM',blocked())
        self.bom.status = 'VERIFIED'
        self.bom.save(update_fields=['status'])
        self.factory.status = 'DISABLED'
        self.factory.save(update_fields=['status'])
        self.assertIn('加工厂',blocked())

    def test_two_stock_sources_apply_one_movement_per_dispatch(self):
        from apps.inventory.models import PublicStockMovement
        self.receive(30)
        order = self.plan('RAW_PIPE', '200')
        invalid = {'lines': [{'order_line_id': order['lines'][0]['id'], 'quantity': '19'}]}
        self.assertEqual(self.call('tube-quantity',order['id'],invalid,'fraction')['status'],400)
        for source in ('RAW_PIPE','PUBLIC_SEMI'):
            payload = self.dispatch_payload(source, '20')
            payload.pop('client_request_id')
            payload['lines'][0].pop('unit_price')
            count = PublicStockMovement.objects.count()
            self.apply('tube-dispatch', order['id'], payload)
            self.assertEqual(PublicStockMovement.objects.count(), count + 1)

    def test_submit_cancel(self):
        self.task.status='DRAFT'
        self.task.save()
        self.apply('task-submit',self.task.pk,{})
        self.apply('task-cancel',self.task.pk,{'reason':'客户终止'})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status,'CANCELLED')

    @override_settings(PRODUCTION_TASK_PMC_APPROVAL_ENABLED=True)
    def test_pmc(self):
        from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
        role = RoleProfile.objects.filter(role_code='MERCHANDISER').first() or self.make_role('MERCHANDISER',[])
        EmployeeRoleAssignment.objects.create(employee=self.employee,role_profile=role,effective_from=timezone.now())
        self.task.status='DRAFT'
        self.task.includes_tax = True
        self.task.tax_rate = None
        self.task.save()
        self.apply('task-submit', self.task.pk, {})
        params={'follower_ids':[str(self.employee.pk)]}
        failed = self.call('task-pmc', self.task.pk, params, 'missing-tax', 1)
        self.assertEqual(failed['status'], 400)
        self.assertIn('tax_rate', failed['error']['field_errors'])
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'PENDING_VALIDATION')
        self.task.tax_rate = 3
        self.task.save(update_fields=['tax_rate', 'updated_at'])
        self.apply('task-pmc',self.task.pk,params,1)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status,'READY')

    def test_sample_review(self):
        sample=SampleRequest.objects.create(request_number='P3-TEST',requested_at=timezone.now(),
            requested_by_employee=self.employee,owner_employee=self.employee,status='DIRECTOR_REVIEW')
        outcome=self.apply('sample-review',sample.pk,{'decision':'approve','note':'确认打样'})
        sample.refresh_from_db()
        self.assertEqual(sample.status,outcome['status'])
        self.assertNotEqual(sample.status,'DIRECTOR_REVIEW')

    def test_tube_plan(self):
        order=self.plan(quantity='180')
        lines=[{'order_line_id':order['lines'][0]['id'],'quantity':'200'}]
        self.apply('tube-quantity',order['id'],{'lines':lines})
        dispatch=self.dispatch_payload(quantity='100')
        dispatch.pop('client_request_id')
        dispatch['lines'][0].pop('unit_price')
        self.apply('tube-dispatch',order['id'],dispatch)
        self.assertEqual(TubeOutsourcingOrder.objects.filter(plan_id=order['id']).count(),1)
        receipt=self.receipt_payload(order,'200')
        receipt.pop('client_request_id')
        self.apply('tube-receive',order['id'],receipt)
        self.assertEqual(TubePlanReceipt.objects.filter(order_id=order['id']).count(),1)
        self.assertEqual(TubeOutsourcingOrder.objects.get(pk=order['id']).status,'COMPLETED')
        unavailable = self.clients[0].rpc('tools/call', {
            'name': 'factory_tube_final_receive',
            'arguments': {'id': order['id'], 'phase': 'preview', 'parameters': receipt, 'idempotency_key': 'total-final'},
        })
        self.assertEqual(unavailable.json()['error']['code'], -32602)
        self.assertEqual(TubePlanReceipt.objects.filter(order_id=order['id']).count(), 1)

    def test_schedule_update_void_create(self):
        row={'product_line_id':str(self.product_line.pk),'planned_quantity':10,'craft_ids':[str(self.craft.pk)]}
        for key in ('material_inbound_date','metal_return_date','sewing_return_date','finished_inbound_date'):
            row[key]=str(self.today)
        self.apply('schedule-update',self.schedule.pk,{'items':[row]})
        self.apply('schedule-void',self.schedule.pk,{'reason':'调整排期'})
        result=self.apply('schedule-create',self.task.pk,{'items':[row],'waiver_reason':'生产放行'})
        self.assertNotEqual(result['schedule_id'],str(self.schedule.pk))

    def test_punch_confirmation(self):
        capture=test_punch_report_groups.PunchGroupTests.capture
        for action in ('punch-row','punch-group'):
            row=capture(self,1)
            params={'row_ids':[str(row.pk)],'date':str(row.work_date)} if action=='punch-group' else {}
            self.apply(action,self.task.pk if params else row.pk,params)
            row.refresh_from_db()
            self.assertIsNotNone(row.report_id)
            self.assertIsNotNone(row.confirmed_at)


class RetiredFactoryRouteTests(SimpleTestCase):
    def test_factory_rest_routes_are_removed(self):
        target = uuid4()
        paths = [
            'me', 'outsourcing/tube-powder-coating', 'outsourcing/tube-powder-coating/preview',
            'factory/daily-brief', 'factory/overview', 'factory/delivery-risks', 'factory/production-progress',
            'factory/material-shortages', 'factory/outsourcing-status', 'factory/workforce-today',
            'factory/action-items', f'factory/tasks/{target}',
        ]
        paths.extend(f'factory/action-items/{target}/{action}' for action in ('ack', 'snooze', 'assign'))
        paths.extend(f'factory/operations/{action}/{target}' for action in [*OPERATIONS, 'tube-final-receive'])
        for path in paths:
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve('/api/assistant/v1/' + path)
        self.assertNotIn('tube-final-receive', OPERATIONS)
        for action in ('tube-dispatch', 'tube-receive', 'tube-quantity'):
            self.assertIn(action, OPERATIONS)


@override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'}, CACHES=CACHES, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class WageTests(ActionChecks, APITestCase):
    def setUp(self):
        test_workshop_reporting_api.WorkshopReportingApiTests.setUp(self)
        self.setup_actors()

    def test_wages(self):
        form=test_workshop_reporting_api.WorkshopReportingApiTests.scheme_payload(self)
        form.pop('product_line_id')
        for key in ('previous_price','revised_price'):
            form['lines'][0].pop(key)
        result=self.apply('wage-create',self.product_line.pk,form)
        pk=result['id']
        self.assertEqual(self.call('wage-submit',pk,{'declared_price':'2'},'edit-price')['status'],400)
        self.apply('wage-submit',pk,{})
        self.assertEqual(self.call('wage-approve',pk,{},'self')['status'],403)
        self.apply('wage-approve',pk,{},1)


@override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'}, CACHES=CACHES, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class AssignmentTests(ActionChecks, APITestCase):
    from apps.workshop_reporting.tests.test_employee_assignment_writes import EmployeeAssignmentWriteTests as source
    create_approved_scheme = source.create_approved_scheme
    scheme_payload = source.scheme_payload

    def test_adjust(self):
        from apps.workshop_reporting.models import EmployeeWorkAssignment
        self.source.setUp(self)
        self.setup_actors()
        employee = self.people[0]
        self.apply('assignment-adjust',employee.pk,{'category':'ASSEMBLY','add':[{**self.item,'production_line':1}]})
        self.assertTrue(EmployeeWorkAssignment.objects.filter(employee=employee,production_line=1).exists())
        self.apply('assignment-adjust',employee.pk,{'category':'ASSEMBLY','remove':[self.item]})
        self.assertFalse(EmployeeWorkAssignment.objects.filter(employee=employee).exists())
        actor = Employee.objects.get(employee_code='P3-FIRST')
        actor.workshop = self.workshop
        actor.save(update_fields=['workshop'])
        response = self.call('assignment-adjust',employee.pk,{'category':'ASSEMBLY','add':[{**self.item,'production_line':1}]},'other')
        self.assertEqual(response['status'],403)


@override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'}, CACHES=CACHES, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class ScheduleCompletionTests(ActionChecks, APITestCase):
    from apps.production_scheduling.tests.test_schedule_complete_api import ScheduleCompleteApiTests as source
    authenticate = source.authenticate
    seed_completed_craft = source.seed_completed_craft

    def test_complete(self):
        self.source.setUp(self)
        self.setup_actors()
        self.assertEqual(self.call('schedule-complete',self.schedule.pk,{'reason':'核实进度'},'incomplete')['status'],409)
        self.source.seed_completed_progress(self)
        self.apply('schedule-complete',self.schedule.pk,{'reason':'四项完成'})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status,'COMPLETED')


@override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'}, CACHES=CACHES, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class ConcurrentWriteTests(ActionChecks, PlanApiFixture, TransactionTestCase):
    def test_same_confirmation_commits_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections

        self.setup_actors()
        sample = SampleRequest.objects.create(request_number='P3-CONCURRENT', requested_at=timezone.now(),
            requested_by_employee=self.employee, owner_employee=self.employee, status='DIRECTOR_REVIEW')
        action, params, key = 'sample-review', {'decision':'approve','note':'确认'}, str(uuid4())
        preview = self.call(action,sample.pk,params,key)
        self.assertEqual(preview['status'],200,preview)
        data = {'phase':'execute','confirmed':True,'confirmation':preview['data']['confirmation'],'parameters':params}
        barrier = Barrier(2)
        credentials = self.clients[0]._credentials.copy()

        def submit(_):
            close_old_connections()
            try:
                client = FactoryMcpClient()
                client.credentials(**credentials)
                barrier.wait(timeout=10)
                return client.tool('factory_sample_review', id=str(sample.pk), idempotency_key=key, **data)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            outcomes = list(workers.map(submit, range(2)))
        self.assertEqual([outcome['status'] for outcome in outcomes], [200, 200], outcomes)
        receipts = [outcome['data'] for outcome in outcomes]
        self.assertEqual({r['replayed'] for r in receipts},{False,True})
        self.assertEqual(receipts[0]['audit_id'],receipts[1]['audit_id'])
        self.assertEqual(ActionReceipt.objects.filter(key=key).count(),1)
        self.assertEqual(AuditLog.objects.filter(object_id=sample.pk,object_type='MUSE_FACTORY_OPERATION').count(),1)
