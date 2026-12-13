from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import caches
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.models import RoleActionGrant
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture
from apps.samples.models import SampleRequest
from ..models import ActionReceipt, AssistantToken, SampleFollowUp
from .test_factory import BASE, CACHES


@override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS={"ack", "assign", "snooze"},
                   CACHES=CACHES, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class FactoryPhaseTwoTests(PlanApiFixture, APITestCase):
    def setUp(self):
        super().setUp()
        caches['configuration'].delete('assistant:ip:127.0.0.1')
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        self.role = self.make_role('MUSE_PHASE2_FACTORY', [
            'samples.review_sample_application', 'production_tasks.view_productiontask',
            'production_scheduling.view_productionschedule', 'inventory.view_finishedgoodsreceipt',
            'workshop_reporting.view_workreport', 'material_issues.view_materialissue', 'procurement.view_purchaseorder',
            'outsourcing.view_outsourcingorder', 'attendance.view_attendance'])
        self.muse = self.client_for(self.employee, self.role)
        self.recipient = Employee.objects.create(employee_code='MUSE-RECEIVER', display_name='有权跟进',
            user=get_user_model().objects.create_user('muse-phase2-receiver'))
        self.receiver = self.client_for(self.recipient, self.role)
        self.owner = Employee.objects.create(employee_code='MUSE-BOARD', display_name='生产只读',
            user=get_user_model().objects.create_user('muse-phase2-board'))
        self.owner_client = self.client_for(self.owner, self.make_role('MUSE_PHASE2_OWNER', ['production_tasks.view_productiontask']))
        self.sample = SampleRequest.objects.create(request_number='MUSE-P2-SAMPLE', owner_employee=self.employee,
            requested_by_employee=self.employee, requested_at=timezone.now(), status='DIRECTOR_REVIEW')
        self.task.status = 'IN_PRODUCTION'
        self.task.save(update_fields=['status'])

    def make_role(self, code, permissions):
        role = RoleProfile.objects.create(role_code=code, display_name=code, auth_group=Group.objects.create(name=code))
        for name in permissions:
            app, code = name.split('.')
            perm = Permission.objects.get(content_type__app_label=app, codename=code)
            role.auth_group.permissions.add(perm)
            RoleActionGrant.objects.create(role=role, permission=perm, scope='MODULE')
        return role

    def client_for(self, employee, role):
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer '+AssistantToken.issue(employee, role, can_act=True))
        return client

    def action(self, kind, *, client=None, key='trial', phase='preview', **params):
        return (client or self.muse).post(BASE+f'factory/action-items/{self.sample.pk}/{kind}',
            {'phase': phase, **params}, format='json', HTTP_IDEMPOTENCY_KEY=key)

    @override_settings(ASSISTANT_FACTORY_WRITE_OPERATIONS=frozenset())
    def test_follow_up_closed_even_for_action_token_and_reads_remain_available(self):
        self.assertEqual(self.muse.get(BASE+'factory/action-items').status_code, 200)
        for operation in ('ack', 'assign', 'snooze'):
            with self.subTest(operation=operation):
                self.assertEqual(self.action(operation).status_code, 403)
                self.assertEqual(self.action(operation, phase='execute', confirmed=True, confirmation='closed').status_code, 403)
        self.assertFalse(SampleFollowUp.objects.exists())
        self.assertFalse(ActionReceipt.objects.exists())

    def test_split_reads_scope_output_and_generation_time(self):
        for section in ['overview', 'delivery-risks', 'production-progress', 'material-shortages', 'outsourcing-status',
                        'workforce-today', 'action-items', f'tasks/{self.task.pk}']:
            with self.subTest(section=section):
                response = self.muse.get(BASE+'factory/'+section)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertIsNotNone(response.data['data'])
                self.assertEqual(set(response.data), {'generated_at','timezone','data','warnings','links'})
                self.assertFalse(any(x in response.content for x in (b'"unit_price"', b'"amount"', b'"customer_name"', b'"quotation"')))
        progress = self.muse.get(BASE+'factory/production-progress').data['data']
        self.assertEqual(progress[0]['id'], str(self.task.pk))
        self.assertTrue(progress[0]['products'][0]['operations'])
        self.assertIn('today_output_by_unit', progress[0]['products'][0])
        self.assertEqual(self.muse.get(BASE+'factory/delivery-risks?days=-1').status_code, 400)
        self.assertEqual(self.muse.get(BASE+f'factory/tasks/{uuid4()}').status_code, 404)
        self.assertEqual(self.owner_client.get(BASE+'factory/outsourcing-status').status_code, 403)
        self.assertEqual(self.owner_client.get(BASE+'factory/action-items').data['data']['items'], [])
        self.assertIsNone(self.owner_client.get(BASE+'factory/overview').data['data']['delivery_risk_tasks'])

    def test_all_actions_persist_replay_and_audit(self):
        for kind, params in [('ack', {}), ('snooze', {'remind_at': (timezone.now()+timedelta(hours=2)).isoformat()}),
                             ('assign', {'assignee_id': str(self.recipient.pk)})]:
            with self.subTest(kind=kind):
                with CaptureQueriesContext(connection) as sql:
                    preview = self.action(kind, key=kind, **params)
                self.assertEqual(preview.status_code, 200, preview.data)
                self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) for q in sql))
                proof = preview.data['data']['confirmation']
                self.assertEqual(self.action(kind, key=kind, phase='execute', confirmed=False, confirmation=proof, **params).status_code, 400)
                args = dict(key=kind, phase='execute', confirmed=True, confirmation=proof, **params)
                result = self.action(kind, **args)
                self.assertEqual(result.status_code, 200, result.data)
                receipt = result.data['data']
                follow = SampleFollowUp.objects.get(sample=self.sample)
                if kind == 'ack':
                    self.assertEqual(follow.acknowledged_by, self.employee)
                    self.assertIsNotNone(follow.acknowledged_at)
                elif kind == 'snooze':
                    self.assertEqual(follow.remind_at.isoformat(), params['remind_at'])
                    self.assertIsNone(follow.acknowledged_at)
                else:
                    self.assertEqual(follow.assignee, self.recipient)
                    self.assertIsNone(follow.remind_at)
                replay = self.action(kind, **args)
                self.assertTrue(replay.data['data']['replayed'])
                self.assertEqual(replay.data['data']['audit_id'], receipt['audit_id'])
                log = AuditLog.objects.get(pk=receipt['audit_id'], actor_employee=self.employee, action='ASSISTANT_'+kind.upper())
                self.assertEqual(log.after_data['source'], 'assistant_api')
                self.assertEqual(log.after_data['revision'], log.before_data['revision']+1)
                self.assertEqual(self.muse.get(BASE+'factory/action-items?remind_only=true').data['data']['count'], 0)
        follow = SampleFollowUp.objects.get(sample=self.sample)
        self.assertEqual(follow.assignee, self.recipient)
        self.assertEqual(follow.revision, 3)
        self.assertEqual(ActionReceipt.objects.count(), 3)
        self.assertEqual(self.receiver.get(BASE+'factory/action-items?remind_only=true').data['data']['count'], 1)
        self.sample.refresh_from_db()
        self.assertEqual(self.sample.status, 'DIRECTOR_REVIEW')

    def test_unfollowed_task_is_not_visible_in_list_detail_or_overview(self):
        grant = RoleActionGrant.objects.get(role__role_code='MUSE_PHASE2_OWNER')
        grant.scope = 'FOLLOWED'
        grant.save(update_fields=['scope'])
        self.assertEqual(self.owner_client.get(BASE+'factory/production-progress').data['data'], [])
        self.assertEqual(self.owner_client.get(BASE+f'factory/tasks/{self.task.pk}').status_code, 404)
        self.assertEqual(self.owner_client.get(BASE+'factory/overview').data['data']['in_production'], 0)

    @override_settings(TUBE_OUTSOURCING_ENABLED=True)
    def test_external_step_uses_authorized_order_and_risk_explains_quantity(self):
        self.task.delivery_method = 'SINGLE'
        self.task.delivery_date = self.today - timedelta(days=2)
        self.task.order_date = self.task.delivery_date - timedelta(days=1)
        self.task.save(update_fields=['delivery_method', 'delivery_date', 'order_date'])
        order = TubeOutsourcingOrder.objects.create(order_number='MUSE-OUTSIDE', is_plan=True,
            schedule_product=self.schedule_product, product_line=self.product_line, bom=self.bom, craft=self.spray,
            source_kind='METAL', planned_dispatch_date=self.today, expected_return_date=self.today,
            client_request_id=uuid4(), request_payload_hash='a'*64, source_revision_hash='b'*64,
            created_by_employee=self.employee, updated_by_employee=self.employee)
        products = self.muse.get(BASE+f'factory/tasks/{self.task.pk}').data['data']['products']
        step = next(s for p in products for s in p['operations'] if s['craft'] == self.spray.name)
        self.assertEqual(step['orders'], [{'number': order.order_number, 'status': '待外发'}])
        risk = self.muse.get(BASE+'factory/delivery-risks?days=0').data['data']['items'][0]
        self.assertEqual(risk['overdue_days'], 2)
        self.assertTrue(any(b['stage'] == '成品入库' and b['missing'] > 0 for b in risk['bottlenecks']))
        order.status = 'PROCESSING'
        order.save(update_fields=['status'])
        for due, group in [(self.today, 'due_today'), (self.today - timedelta(days=1), 'overdue')]:
            order.planned_dispatch_date = self.task.order_date
            order.expected_return_date = due
            order.save(update_fields=['planned_dispatch_date', 'expected_return_date'])
            summary = self.muse.get(BASE+'factory/outsourcing-status').data['data']
            self.assertEqual(summary['outside'], 1)
            self.assertEqual(summary[group], 1)
            self.assertEqual(summary['orders'][0]['due_group'], group)

    def test_archived_customer_sample_is_not_actionable(self):
        customer = self.task.customer_account
        self.sample.customer_account = customer
        self.sample.save(update_fields=['customer_account'])
        self.assertEqual(self.action('ack').status_code, 200)
        customer.archived_at = timezone.now()
        customer.save(update_fields=['archived_at'])
        self.assertEqual(self.muse.get(BASE+'factory/action-items').data['data']['count'], 0)
        self.assertEqual(self.action('ack').status_code, 404)

    def test_refuses_wrong_scope_ineligible_recipient_and_stale_confirmation(self):
        self.assertEqual(self.action('ack', client=self.owner_client).status_code, 403)
        self.assertEqual(self.action('assign', assignee_id=str(self.owner.pk)).status_code, 400)
        self.assertEqual(self.action('snooze', remind_at=(timezone.now()-timedelta(minutes=1)).isoformat()).status_code, 400)
        preview = self.action('ack').data['data']['confirmation']
        self.assertEqual(self.action('ack', key='other', phase='execute', confirmed=True, confirmation=preview).status_code, 409)
        self.assertEqual(self.action('ack', client=self.receiver, phase='execute', confirmed=True, confirmation=preview).status_code, 409)
        self.sample.save(update_fields=['updated_at'])
        self.assertEqual(self.action('ack', phase='execute', confirmed=True, confirmation=preview).status_code, 409)
        self.assertFalse(ActionReceipt.objects.exists())
        AssistantToken.objects.filter(employee=self.employee).update(can_act=False)
        self.assertEqual(self.action('ack').status_code, 403)

    def test_key_conflict_stale_follow_up_and_reminder_expiry(self):
        future = timezone.now()+timedelta(hours=1)
        params = {'remind_at': future.isoformat()}
        snooze = self.action('snooze', **params).data['data']['confirmation']
        ack = self.action('ack', key='ack').data['data']['confirmation']
        self.assertEqual(self.action('snooze', phase='execute', confirmed=True, confirmation=snooze, **params).status_code, 200)
        self.assertEqual(self.action('ack', key='ack', phase='execute', confirmed=True, confirmation=ack).status_code, 409)
        changed = self.action('ack').data['data']['confirmation']
        self.assertEqual(self.action('ack', phase='execute', confirmed=True, confirmation=changed).status_code, 409)
        SampleFollowUp.objects.filter(sample=self.sample).update(remind_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.muse.get(BASE+'factory/action-items?remind_only=true').data['data']['count'], 1)
