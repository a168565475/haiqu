from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import Group, Permission
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionDeliveryBatch
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture
from apps.assistant_api.models import AssistantToken
from apps.access_control.models import RoleActionGrant

from .mcp_client import FactoryMcpClient

CACHES = {k: {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': f'assistant-test-{k}'}
          for k in ('default', 'configuration', 'wecom')}


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, CACHES=CACHES)
class FactoryMcpTests(PlanApiFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.role, _ = RoleProfile.objects.get_or_create(role_code='FACTORY_MANAGER', defaults={
            'display_name': '厂长', 'auth_group': Group.objects.create(name=f'factory-{uuid4()}')})
        self.assignment = EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=self.role,
            effective_from=timezone.now() - timedelta(days=1))
        self.muse = FactoryMcpClient.for_employee(self.employee, self.role)
        self.order = {'task_number': self.task.task_number, 'planned_dispatch_date': str(self.today),
            'expected_return_date': str(self.today), 'lines': [{'component_identity': self.component,
            'factory_name': self.factory.name, 'quantity': 20, 'unit_price': '1.25'}]}

    def test_identity_session_isolation_role_and_revocation(self):
        me = self.muse.tool('factory_me')
        self.assertEqual(me['status'], 200, me)
        self.assertEqual(me['data']['employee'], self.employee.display_name)
        self.assertIn('assistant:factory:act', me['data']['scopes'])
        web = FactoryMcpClient()
        web.force_login(self.user)
        params = {'name': 'factory_me', 'arguments': {}}
        self.assertEqual(web.rpc('tools/call', params).status_code, 401)
        AssistantToken.objects.update(revoked_at=timezone.now())
        self.assertEqual(self.muse.rpc('tools/call', params).status_code, 401)
        AssistantToken.objects.update(revoked_at=None)
        self.assignment.delete()
        self.assertEqual(self.muse.rpc('tools/call', params).status_code, 401)

    @override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'}, FACTORY_WORK_ENABLED=False)
    def test_tool_discovery_tracks_connection_scope(self):
        reads = {
            'factory_me', 'factory_daily_brief', 'factory_overview', 'factory_delivery_risks',
            'factory_production_progress', 'factory_material_shortages', 'factory_outsourcing_status',
            'factory_workforce_today', 'factory_action_items', 'factory_task_detail',
        }
        writes = {
            'factory_tube_create', 'factory_ack', 'factory_snooze', 'factory_assign',
            'factory_tube_dispatch', 'factory_tube_receive', 'factory_tube_quantity',
            'factory_punch_group', 'factory_punch_row', 'factory_task_submit', 'factory_task_pmc',
            'factory_task_start', 'factory_task_pause', 'factory_task_resume', 'factory_task_finish',
            'factory_task_cancel', 'factory_schedule_create', 'factory_schedule_update',
            'factory_schedule_void', 'factory_schedule_complete', 'factory_wage_create',
            'factory_wage_submit', 'factory_wage_approve', 'factory_assignment_adjust', 'factory_sample_review',
        }
        tools = self.muse.rpc('tools/list').json()['result']['tools']
        self.assertCountEqual([t['name'] for t in tools], reads | writes)
        for tool in tools:
            self.assertEqual(tool['annotations']['readOnlyHint'], tool['name'] in reads)
            self.assertEqual(tool['inputSchema']['type'], 'object')
        AssistantToken.objects.filter(employee=self.employee, purpose=AssistantToken.FACTORY).update(can_act=False)
        tools = self.muse.rpc('tools/list').json()['result']['tools']
        self.assertCountEqual([t['name'] for t in tools], reads)

    def test_daily_brief_projects_only_factory_fields(self):
        result = self.muse.tool('factory_daily_brief')
        self.assertEqual(result['status'], 200, result)
        self.assertEqual(set(result), {'status', 'generated_at', 'timezone', 'data', 'warnings', 'links'})
        for key in ['overview', 'delivery_risks', 'material_shortages', 'arrivals', 'outsourcing', 'workforce', 'action_items', 'tomorrow']:
            self.assertIn(key, result['data'])
        def check(row):
            if isinstance(row, list):
                for item in row:
                    check(item)
            if isinstance(row, dict):
                for key, value in row.items():
                    self.assertFalse(any(k in key for k in ('price','amount','customer','salary','freight','cost','currency')))
                    check(value)
        check(result)

    def test_attendance_matches_punches_to_report_by_employee(self):
        from apps.attendance.models import AttendanceMonth, AttendancePerson, AttendanceSyncRun
        from apps.wecom.models import WeComBinding
        from apps.wecom.selectors import get_config

        corp = get_config().corp_id
        month = AttendanceMonth.objects.create(corp_id=corp, month=self.today.strftime('%Y-%m'))
        run = AttendanceSyncRun.objects.create(period=month, status='SUCCESS', idempotency_key=uuid4())
        month.active_run = run
        month.save(update_fields=['active_run'])
        other = Employee.objects.create(employee_code='MUSE-UNREPORTED', display_name='出勤未报工', workshop=self.workshop)
        for i, (employee, punches) in enumerate([(self.worker, 0), (other, 2)]):
            user_id = f'muse-worker-{i}'
            WeComBinding.objects.create(corp_id=corp, user_id=user_id.upper(), employee=employee, source='MANUAL')
            person = AttendancePerson.objects.create(corp_id=corp, user_id=user_id)
            run.members.create(person=person, user_id=user_id, name=employee.display_name)
            run.records.create(kind='daily', step_index=0, row_index=i, user_id=user_id, date=self.today,
                payload={'group_name': '', 'schedule_name': '', 'checkin_count': punches, 'standard_work_sec': 0,
                         'regular_work_sec': 0, 'exceptions': []})
        response = self.muse.tool('factory_daily_brief')
        self.assertEqual(response['status'], 200)
        staff = response['data']['workforce']
        self.assertEqual(staff['present'], 1)
        self.assertEqual(staff['present_without_report'], [other.display_name])
        self.assertEqual(staff['reported_with_zero_punches'], [self.worker.display_name])

    def test_personal_plan_permission_creates_only_through_powder_plan_tool(self):
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='assistant_api', codename='create_powder_coating_plan'),
            Permission.objects.get(content_type__app_label='production_tasks', codename='view_all_productiontask'),
            Permission.objects.get(content_type__app_label='production_scheduling', codename='view_productionschedule'))
        web = APIClient()
        self.assertTrue(web.login(username=self.user.username, password='test'))
        self.assertEqual(web.post('/api/v1/tube-outsourcing-orders/', {}, format='json').status_code, 403)
        args = {'order': self.order, 'idempotency_key': 'narrow-plan'}
        preview = self.muse.tool('factory_tube_create', phase='preview', **args)
        self.assertEqual(preview['status'], 200, preview)
        args.update(phase='execute', confirmed=True, confirmation=preview['data']['confirmation'])
        self.assertEqual(self.muse.tool('factory_tube_create', **args)['status'], 201)
        self.assertEqual(self.muse.tool('factory_tube_create', **args)['status'], 200)
        self.assertEqual(TubeOutsourcingOrder.objects.count(), 1)

    def test_preview_then_create_replay_and_audit(self):
        page = self.plan_context()
        key = 'test-first-order'
        with CaptureQueriesContext(connection) as queries:
            preview = self.muse.tool('factory_tube_create', phase='preview', order=self.order, idempotency_key=key)
        self.assertEqual(preview['status'], 200, preview)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) for q in queries))
        data = preview['data']
        self.assertFalse(data['applied'])
        self.assertEqual(data['lines'][0]['part_name'], page['rows'][0]['part_name'])
        self.assertFalse(data['reserves_inventory'])
        body = {'phase': 'execute', 'confirmed': True, 'confirmation': data['confirmation'], 'order': self.order}
        notification = self.muse.post('/mcp/factory', {
            'jsonrpc': '2.0', 'method': 'tools/call',
            'params': {'name': 'factory_tube_create', 'arguments': {**body, 'idempotency_key': key}},
        }, format='json', HTTP_ACCEPT='application/json, text/event-stream')
        self.assertEqual(notification.status_code, 202)
        self.assertEqual(notification.content, b'')
        self.assertFalse(TubeOutsourcingOrder.objects.exists())
        refused = self.muse.tool('factory_tube_create', idempotency_key=key, **{**body, 'confirmed': False})
        self.assertEqual(refused['status'], 400, refused)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())
        self.assertEqual(self.muse.tool('factory_tube_create', **body)['status'], 400)
        self.assertEqual(self.muse.tool('factory_tube_create', idempotency_key='different', **body)['status'], 409)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())
        first = self.muse.tool('factory_tube_create', idempotency_key=key, **body)
        self.assertEqual(first['status'], 201, first)
        self.assertFalse(first['data']['replayed'])
        replay = self.muse.tool('factory_tube_create', idempotency_key=key, **body)
        self.assertEqual(replay['status'], 200, replay)
        self.assertTrue(replay['data']['replayed'])
        order = TubeOutsourcingOrder.objects.get()
        self.assertTrue(order.is_plan)
        self.assertEqual(order.lines.get().quantity, 20)
        self.assertTrue(AuditLog.objects.filter(object_id=order.pk, action='ASSISTANT_PLAN_CREATED',
            actor_employee=self.employee, after_data__source='factory_mcp').exists())
        self.assertEqual(replay['data']['order_number'], first['data']['order_number'])

    def test_dates_factories_price_and_scope(self):
        for change in [{'expected_return_date': str(self.today - timedelta(days=1))},
                {'lines': [{**self.order['lines'][0], 'factory_name':'不存在'}]},
                {'lines': [{**self.order['lines'][0], 'unit_price':None}]}]:
            result = self.muse.tool('factory_tube_create', phase='preview', idempotency_key='invalid',
                                    order={**self.order, **change})
            self.assertEqual(result['status'], 400, result)
        body = deepcopy(self.order)
        receipt = self.muse.tool('factory_tube_create', phase='preview', order=body, idempotency_key='changed')
        self.assertEqual(receipt['status'], 200, receipt)
        body['lines'][0]['quantity'] += 1
        changed = self.muse.tool('factory_tube_create', phase='execute', order=body, idempotency_key='changed',
                                 confirmed=True, confirmation=receipt['data']['confirmation'])
        self.assertEqual(changed['status'], 409, changed)
        AssistantToken.objects.update(can_act=False)
        denied = self.muse.tool('factory_tube_create', phase='preview', order=self.order, idempotency_key='denied')
        self.assertEqual(denied['status'], 403)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    def test_daily_counts_use_delivery_batch_and_scoped_page_sources(self):
        self.task.delivery_date = self.today + timedelta(days=30)
        self.task.delivery_method = 'SPLIT'
        self.task.save(update_fields=['delivery_date','delivery_method'])
        ProductionDeliveryBatch.objects.create(production_task=self.task, line_number=1, delivery_date=self.today, quantity=20)
        result = self.muse.tool('factory_daily_brief')
        self.assertEqual(result['status'], 200, result)
        data = result['data']
        self.assertEqual(data['overview']['due_today'], 1)
        self.assertEqual(data['delivery_risks'][0]['task_number'], self.task.task_number)
        self.assertEqual(data['delivery_risks'][0]['delivery_date'], self.today.isoformat())
        self.assertIsNotNone(data['material_shortages'])
        self.task.delivery_method = 'SINGLE'
        self.task.order_date = self.today - timedelta(days=7)
        self.task.delivery_date = self.today - timedelta(days=1)
        self.task.save(update_fields=['delivery_method', 'delivery_date', 'order_date'])
        single = self.muse.tool('factory_daily_brief')['data']
        self.assertEqual(single['overview']['due_today'], 0)
        self.assertEqual(single['overview']['overdue_tasks'], 1)
        self.assertIsNone(single['delivery_risks'][0]['batch'])

    def test_employee_without_create_permission_and_stale_preview(self):
        other = get_user_model().objects.create_user(username='factory-api-other')
        employee = Employee.objects.create(user=other, employee_code='FACTORY-OTHER', display_name='无外发权限')
        empty_role = RoleProfile.objects.create(role_code='MUSE_EMPTY', display_name='空岗位',
            auth_group=Group.objects.create(name='factory-no-grants'))
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=empty_role, effective_from=timezone.now())
        client = FactoryMcpClient.for_employee(employee, empty_role)
        args = {'order': self.order, 'idempotency_key': 'changed-part'}
        forbidden = client.tool('factory_tube_create', phase='preview', **args)
        self.assertEqual(forbidden['status'], 403)
        receipt = self.muse.tool('factory_tube_create', phase='preview', **args)['data']['confirmation']
        self.metal_bom_line.part_name = '预览后已改名'
        self.metal_bom_line.save(update_fields=['part_name'])
        confirmed = self.muse.tool('factory_tube_create', phase='execute', confirmed=True, confirmation=receipt, **args)
        self.assertEqual(confirmed['status'], 409, confirmed)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    @override_settings(ASSISTANT_RATE='1/min')
    def test_rate_limit_on_anonymous_requests(self):
        web = FactoryMcpClient()
        first = web.rpc('tools/list', REMOTE_ADDR='192.0.2.20')
        second = web.rpc('tools/list', REMOTE_ADDR='192.0.2.20')
        self.assertEqual(first.status_code, 401)
        self.assertEqual(second.status_code, 429)

    def test_factory_role_dashboard_and_preview_match_web_sources(self):
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        for app, code in [('outsourcing','add_outsourcingorder'), ('outsourcing','view_outsourcingorder'),
                ('production_tasks','view_productiontask'), ('production_tasks','view_all_productiontask'),
                ('workshop_reporting','view_workreport'), ('workshop_reporting','view_all_workreport')]:
            perm = Permission.objects.get(content_type__app_label=app, codename=code)
            self.role.auth_group.permissions.add(perm)
            RoleActionGrant.objects.get_or_create(role=self.role, permission=perm, scope='MODULE')
        web = APIClient()
        self.assertTrue(web.login(username=self.user.username, password='test'))
        page = web.get('/api/v1/production-dashboard/')
        self.assertEqual(page.status_code, 200, page.data)
        brief = self.muse.tool('factory_daily_brief')
        self.assertEqual(brief['status'], 200, brief)
        self.assertEqual(brief['data']['workforce']['report_count'], page.data['data']['sections']['reports']['data']['report_count'])
        self.assertEqual(brief['data']['outsourcing']['overdue'], page.data['data']['sections']['outsourcing']['data']['overdue_count'])
        preview = self.muse.tool('factory_tube_create', phase='preview', order=self.order, idempotency_key='page')
        self.assertEqual(preview['status'], 200, preview)
        source = self.plan_context(client=web)
        self.assertEqual(preview['data']['lines'][0]['part_name'], source['rows'][0]['part_name'])
