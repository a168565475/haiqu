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

BASE = '/api/assistant/v1/'
PLAN = BASE + 'outsourcing/tube-powder-coating'
CACHES = {k: {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': f'assistant-test-{k}'}
          for k in ('default', 'configuration', 'wecom')}


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, CACHES=CACHES)
class FactoryApiTests(PlanApiFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.role, _ = RoleProfile.objects.get_or_create(role_code='FACTORY_MANAGER', defaults={
            'display_name': '厂长', 'auth_group': Group.objects.create(name=f'factory-{uuid4()}')})
        self.assignment = EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=self.role,
            effective_from=timezone.now() - timedelta(days=1))
        secret = AssistantToken.issue(self.employee, self.role, can_act=True)
        self.muse = APIClient()
        self.muse.credentials(HTTP_AUTHORIZATION=f'Bearer {secret}')
        self.order = {'task_number': self.task.task_number, 'planned_dispatch_date': str(self.today),
            'expected_return_date': str(self.today), 'lines': [{'component_identity': self.component,
            'factory_name': self.factory.name, 'quantity': 20, 'unit_price': '1.25'}]}

    def test_identity_session_isolation_role_and_revocation(self):
        me = self.muse.get(BASE+'me')
        self.assertEqual(me.status_code, 200, me.data)
        self.assertEqual(me.data['data']['employee'], self.employee.display_name)
        self.assertIn('assistant:factory:act', me.data['data']['scopes'])
        web = APIClient()
        web.force_login(self.user)
        self.assertEqual(web.get(BASE+'me').status_code, 401)
        AssistantToken.objects.update(revoked_at=timezone.now())
        self.assertEqual(self.muse.get(BASE+'me').status_code, 401)
        AssistantToken.objects.update(revoked_at=None)
        self.assignment.delete()
        self.assertEqual(self.muse.get(BASE+'me').status_code, 401)

    def test_daily_brief_projects_only_factory_fields(self):
        result = self.muse.get(BASE+'factory/daily-brief')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(set(result.data), {'generated_at', 'timezone', 'data', 'warnings', 'links'})
        for key in ['overview', 'delivery_risks', 'material_shortages', 'arrivals', 'outsourcing', 'workforce', 'action_items', 'tomorrow']:
            self.assertIn(key, result.data['data'])
        def check(row):
            if isinstance(row, list):
                for item in row:
                    check(item)
            if isinstance(row, dict):
                for key, value in row.items():
                    self.assertFalse(any(k in key for k in ('price','amount','customer','salary','freight','cost','currency')))
                    check(value)
        check(result.data)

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
        response = self.muse.get(BASE+'factory/daily-brief')
        self.assertEqual(response.status_code, 200)
        staff = response.data['data']['workforce']
        self.assertEqual(staff['present'], 1)
        self.assertEqual(staff['present_without_report'], [other.display_name])
        self.assertEqual(staff['reported_with_zero_punches'], [self.worker.display_name])

    def test_personal_plan_permission_creates_only_through_powder_plan_endpoint(self):
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='assistant_api', codename='create_powder_coating_plan'),
            Permission.objects.get(content_type__app_label='production_tasks', codename='view_all_productiontask'),
            Permission.objects.get(content_type__app_label='production_scheduling', codename='view_productionschedule'))
        web = APIClient()
        self.assertTrue(web.login(username=self.user.username, password='test'))
        self.assertEqual(web.post('/api/v1/tube-outsourcing-orders/', {}, format='json').status_code, 403)
        preview = self.muse.post(PLAN+'/preview', self.order, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        body = {'confirmed': True, 'order': self.order, 'confirmation': preview.data['data']['confirmation']}
        headers = {'HTTP_IDEMPOTENCY_KEY': 'narrow-plan'}
        self.assertEqual(self.muse.post(PLAN, body, format='json', **headers).status_code, 201)
        self.assertEqual(self.muse.post(PLAN, body, format='json', **headers).status_code, 200)
        self.assertEqual(TubeOutsourcingOrder.objects.count(), 1)

    def test_preview_then_create_replay_and_audit(self):
        page = self.plan_context()
        with CaptureQueriesContext(connection) as queries:
            preview = self.muse.post(PLAN+'/preview', self.order, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) for q in queries))
        data = preview.data['data']
        self.assertEqual(data['lines'][0]['part_name'], page['rows'][0]['part_name'])
        self.assertFalse(data['reserves_inventory'])
        body = {'confirmed': True, 'confirmation': data['confirmation'], 'order': self.order}
        headers = {'HTTP_IDEMPOTENCY_KEY': 'test-first-order'}
        refused = self.muse.post(PLAN, {**body,'confirmed':False}, format='json', **headers)
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())
        self.assertEqual(self.muse.post(PLAN, body, format='json').status_code, 400)
        first = self.muse.post(PLAN, body, format='json', **headers)
        self.assertEqual(first.status_code, 201, first.data)
        replay = self.muse.post(PLAN, body, format='json', **headers)
        self.assertEqual(replay.status_code, 200, replay.data)
        order = TubeOutsourcingOrder.objects.get()
        self.assertTrue(order.is_plan)
        self.assertEqual(order.lines.get().quantity, 20)
        self.assertTrue(AuditLog.objects.filter(object_id=order.pk, action='ASSISTANT_PLAN_CREATED',
            actor_employee=self.employee, after_data__source='assistant_api').exists())
        self.assertEqual(replay.data['data']['order_number'], first.data['data']['order_number'])

    def test_dates_factories_price_and_scope(self):
        for change in [{'expected_return_date': str(self.today - timedelta(days=1))},
                {'lines': [{**self.order['lines'][0], 'factory_name':'不存在'}]},
                {'lines': [{**self.order['lines'][0], 'unit_price':None}]}]:
            result = self.muse.post(PLAN+'/preview', {**self.order, **change}, format='json')
            self.assertEqual(result.status_code, 400, result.data)
        body = deepcopy(self.order)
        receipt = self.muse.post(PLAN+'/preview', body, format='json')
        self.assertEqual(receipt.status_code, 200, receipt.data)
        body['lines'][0]['quantity'] += 1
        changed = self.muse.post(PLAN, {'order':body,'confirmed':True,'confirmation':receipt.data['data']['confirmation']},
            format='json', HTTP_IDEMPOTENCY_KEY='changed')
        self.assertEqual(changed.status_code, 409, changed.data)
        AssistantToken.objects.update(can_act=False)
        self.assertEqual(self.muse.post(PLAN+'/preview', self.order, format='json').status_code, 403)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    def test_daily_counts_use_delivery_batch_and_scoped_page_sources(self):
        self.task.delivery_date = self.today + timedelta(days=30)
        self.task.delivery_method = 'SPLIT'
        self.task.save(update_fields=['delivery_date','delivery_method'])
        ProductionDeliveryBatch.objects.create(production_task=self.task, line_number=1, delivery_date=self.today, quantity=20)
        result = self.muse.get(BASE+'factory/daily-brief')
        self.assertEqual(result.status_code, 200, result.data)
        data = result.data['data']
        self.assertEqual(data['overview']['due_today'], 1)
        self.assertEqual(data['delivery_risks'][0]['task_number'], self.task.task_number)
        self.assertEqual(data['delivery_risks'][0]['delivery_date'], self.today)
        self.assertIsNotNone(data['material_shortages'])
        self.task.delivery_method = 'SINGLE'
        self.task.order_date = self.today - timedelta(days=7)
        self.task.delivery_date = self.today - timedelta(days=1)
        self.task.save(update_fields=['delivery_method', 'delivery_date', 'order_date'])
        single = self.muse.get(BASE+'factory/daily-brief').data['data']
        self.assertEqual(single['overview']['due_today'], 0)
        self.assertEqual(single['overview']['overdue_tasks'], 1)
        self.assertIsNone(single['delivery_risks'][0]['batch'])

    def test_employee_without_create_permission_and_stale_preview(self):
        other = get_user_model().objects.create_user(username='factory-api-other')
        employee = Employee.objects.create(user=other, employee_code='FACTORY-OTHER', display_name='无外发权限')
        empty_role = RoleProfile.objects.create(role_code='MUSE_EMPTY', display_name='空岗位',
            auth_group=Group.objects.create(name='factory-no-grants'))
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=empty_role, effective_from=timezone.now())
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer '+AssistantToken.issue(employee, empty_role, can_act=True))
        forbidden = client.post(PLAN+'/preview', self.order, format='json')
        self.assertEqual(forbidden.status_code, 403)
        receipt = self.muse.post(PLAN+'/preview', self.order, format='json').data['data']['confirmation']
        self.metal_bom_line.part_name = '预览后已改名'
        self.metal_bom_line.save(update_fields=['part_name'])
        confirmed = self.muse.post(PLAN, {'confirmed':True,'confirmation':receipt,'order':self.order},
            format='json', HTTP_IDEMPOTENCY_KEY='changed-part')
        self.assertEqual(confirmed.status_code, 409, confirmed.data)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    @override_settings(ASSISTANT_RATE='1/min')
    def test_rate_limit_on_anonymous_requests(self):
        web = APIClient()
        first = web.get(BASE+'me', REMOTE_ADDR='192.0.2.20')
        second = web.get(BASE+'me', REMOTE_ADDR='192.0.2.20')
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
        brief = self.muse.get(BASE+'factory/daily-brief')
        self.assertEqual(brief.status_code, 200, brief.data)
        self.assertEqual(brief.data['data']['workforce']['report_count'], page.data['data']['sections']['reports']['data']['report_count'])
        self.assertEqual(brief.data['data']['outsourcing']['overdue'], page.data['data']['sections']['outsourcing']['data']['overdue_count'])
        preview = self.muse.post(PLAN+'/preview', self.order, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        source = self.plan_context(client=web)
        self.assertEqual(preview.data['data']['lines'][0]['part_name'], source['rows'][0]['part_name'])
