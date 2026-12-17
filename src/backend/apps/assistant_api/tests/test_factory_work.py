"""厂长 MCP 和员工本人 ERP 入口交叉验收。"""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import caches
from django.db import DatabaseError, connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.models import RoleActionGrant
from apps.audit.models import AuditLog
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.workflow.models import FACTORY_WORK_ORIGIN, BusinessTask, FactoryWork, TaskEvent
from apps.workshop_reporting.tests import test_workshop_reporting_api
from ..models import ActionReceipt, AssistantToken
from .mcp_client import FactoryMcpClient
from .test_factory import CACHES
from .test_factory_connection import exchange
from ..factory_access import invite

READS = {'factory_work_assignees', 'factory_work_list', 'factory_work_detail'}
WRITES = {'factory_work_create', 'factory_work_update', 'factory_work_remind', 'factory_work_verify'}


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False,
                   CACHES={name: {**cfg, 'LOCATION': 'work-mcp-' + name} for name, cfg in CACHES.items()},
                   FACTORY_MCP_ORIGIN='http://127.0.0.1:8080', MODULE_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True)
class FactoryWorkMcpTests(APITestCase):
    def setUp(self):
        test_workshop_reporting_api.WorkshopReportingApiTests.setUp(self)
        caches['configuration'].delete('assistant:ip:127.0.0.1')
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        self.role, _ = RoleProfile.objects.get_or_create(role_code='FACTORY_MANAGER', defaults={
            'display_name': '厂长', 'auth_group': Group.objects.create(name='factory-work-manager')})
        for name in ('production_tasks.view_productiontask', 'production_tasks.change_productiontask',
                     'workshop_reporting.view_workreport'):
            app, code = name.split('.')
            permission = Permission.objects.get(content_type__app_label=app, codename=code)
            self.role.auth_group.permissions.add(permission)
            RoleActionGrant.objects.update_or_create(role=self.role, permission=permission, defaults={'scope': 'MODULE'})
        EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=self.role, effective_from=timezone.now())
        self.muse = FactoryMcpClient.for_employee(self.employee, self.role)
        self.worker.user = get_user_model().objects.create_user('factory-worker')
        self.worker.save(update_fields=['user'])
        self.erp = APIClient()
        self.erp.force_login(self.worker.user)
        self.params = {'title': '核实来料', 'assignee_id': str(self.worker.pk), 'task_number': self.task.task_number,
                       'criteria': '核对到货数量并回复', 'due_at': (timezone.now() + timedelta(hours=2)).isoformat()}

    def visible(self):
        tools = self.muse.rpc('tools/list').json()['result']['tools']
        return {t['name']: t['annotations']['readOnlyHint'] for t in tools if t['name'].startswith('factory_work_')}

    @override_settings(FACTORY_COORDINATION_ENABLED=False)
    def test_discovery_and_direct_calls_respect_flag_connection_and_role(self):
        self.assertEqual(self.visible(), {name: name in READS for name in READS | WRITES})
        with override_settings(FACTORY_WORK_ENABLED=False, ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'}):
            self.assertEqual(self.visible(), {})
            for name in READS | WRITES:
                self.assertEqual(self.muse.tool(name)['status'], 403)
        AssistantToken.objects.filter(employee=self.employee).update(can_act=False)
        self.assertEqual(self.visible(), {name: True for name in READS})
        for name in WRITES:
            self.assertEqual(self.muse.tool(name)['status'], 403)
        other = RoleProfile.objects.create(role_code='WORK_OTHER', display_name='非厂长',
                                           auth_group=Group.objects.create(name='work-other'))
        EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=other, effective_from=timezone.now())
        self.muse = FactoryMcpClient.for_employee(self.employee, other)
        self.assertEqual(self.visible(), {})
        self.assertEqual(self.muse.tool('factory_work_create')['status'], 403)
        self.assertEqual(self.muse.tool('factory_work_list')['status'], 403)

    def preview(self, name, params, **kwargs):
        body = {'parameters': params, 'idempotency_key': str(uuid4()), **kwargs}
        with CaptureQueriesContext(connection) as sql:
            result = self.muse.tool(name, phase='preview', **body)
        self.assertEqual(result['status'], 200, result)
        self.assertFalse(result['data']['applied'])
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) or
                             'nextval(' in q['sql'].lower() for q in sql))
        return {**body, 'phase': 'execute', 'confirmed': True, 'confirmation': result['data']['confirmation']}

    def apply(self, name, params, **kwargs):
        body = self.preview(name, params, **kwargs)
        self.assertEqual(self.muse.tool(name, **{**body, 'confirmed': False})['status'], 400)
        first = self.muse.tool(name, **body)
        self.assertEqual(first['status'], 200, first)
        receipt = first['data']
        self.assertTrue(receipt['applied'])
        self.assertFalse(receipt['replayed'])
        events = TaskEvent.objects.filter(business_task_id=receipt['target_id'])
        count = events.count()
        repeat = self.muse.tool(name, **body)
        self.assertEqual(repeat['data'], {**receipt, 'replayed': True})
        self.assertEqual(events.count(), count)
        self.assertEqual(ActionReceipt.objects.filter(actor=self.employee, key=body['idempotency_key']).count(), 1)
        self.assertTrue(AuditLog.objects.filter(pk=receipt['audit_id'], object_id=receipt['target_id'],
                                               object_type='FACTORY_WORK', actor_employee=self.employee).exists())
        return receipt['result']

    def feedback(self, pk, action, note=''):
        url = f'/api/v1/factory-work/{pk}/'
        detail = self.erp.get(url)
        self.assertEqual(detail.status_code, 200, detail.data)
        response = self.erp.post(url + 'feedback/', {'action': action, 'note': note}, format='json',
                                 HTTP_IF_MATCH=detail['ETag'], HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_manager_and_employee_through_completion(self):
        found = self.muse.tool('factory_work_assignees', q=self.worker.display_name)
        self.assertEqual([row['id'] for row in found['data']['items']], [str(self.worker.pk)])
        task = self.apply('factory_work_create', self.params)
        pk = task['id']
        self.assertEqual(task['status'], 'PENDING')
        self.assertEqual(FactoryWork.objects.get(pk=pk).production_task, self.task)
        self.assertEqual(self.apply('factory_work_update', {'priority': 'HIGH', 'reason': '赶交期'}, id=pk)['priority'],
                         'HIGH')
        self.apply('factory_work_remind', {'note': '请回报最新进度'}, id=pk)
        self.assertEqual(self.feedback(pk, 'accept')['status'], 'IN_PROGRESS')
        self.assertEqual(self.feedback(pk, 'submit', '已核实到货100支')['status'], 'SUBMITTED')
        pending = self.muse.tool('factory_work_list', status='SUBMITTED', task_number=self.task.task_number)
        self.assertEqual([row['id'] for row in pending['data']['items']], [pk])
        detail = self.muse.tool('factory_work_detail', id=pk)['data']
        self.assertEqual(detail['result'], '已核实到货100支')
        self.assertNotIn(self.customer.account_name, str(detail))
        self.assertFalse(any(field in str(detail) for field in ('unit_price', 'amount', 'quotation', 'salary')))
        done = self.apply('factory_work_verify', {'decision': 'approve', 'note': '仓库已复核'}, id=pk)
        self.assertEqual(done['status'], 'COMPLETED')
        self.assertEqual(self.muse.tool('factory_work_list', status='OPEN')['data']['items'], [])
        self.assertEqual(FactoryWork.objects.count(), 1)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'IN_PRODUCTION')

    def test_stale_version_and_changed_arguments_or_key_require_fresh_preview(self):
        body = self.preview('factory_work_create', self.params)
        for change in ({'parameters': {**self.params, 'title': '换了任务'}}, {'idempotency_key': 'another'}):
            self.assertEqual(self.muse.tool('factory_work_create', **{**body, **change})['status'], 409)
        self.assertFalse(FactoryWork.objects.exists())
        pk = self.muse.tool('factory_work_create', **body)['data']['target_id']
        other = self.preview('factory_work_create', {**self.params, 'title': '重复键'},
                             idempotency_key=body['idempotency_key'])
        self.assertEqual(self.muse.tool('factory_work_create', **other)['status'], 409)
        change = self.preview('factory_work_update', {'priority': 'URGENT', 'reason': '交期紧'}, id=pk)
        self.feedback(pk, 'accept')
        self.assertEqual(self.muse.tool('factory_work_update', **change)['status'], 409)
        self.assertEqual(FactoryWork.objects.get(pk=pk).task.priority, 'NORMAL')

    def test_employee_cannot_verify_assigned_work_with_another_manager_connection(self):
        pk = self.apply('factory_work_create', self.params)['id']
        EmployeeRoleAssignment.objects.create(employee=self.worker, role_profile=self.role, effective_from=timezone.now())
        other = FactoryMcpClient.for_employee(self.worker, self.role)
        self.assertEqual(other.tool('factory_work_list')['data']['items'], [])
        self.assertEqual(other.tool('factory_work_detail', id=pk)['status'], 404)
        verify = {'id': pk, 'phase': 'preview', 'idempotency_key': 'verify',
                  'parameters': {'decision': 'approve', 'note': '同意'}}
        self.assertEqual(other.tool('factory_work_verify', **verify)['status'], 404)
        self.assertEqual(self.muse.tool('factory_work_verify', **verify)['status'], 409)
        self.assertEqual(FactoryWork.objects.get(pk=pk).task.status, 'PENDING')

    def test_losing_workshop_scope_hides_assignment_and_original_receipt(self):
        body = self.preview('factory_work_create', self.params)
        pk = self.muse.tool('factory_work_create', **body)['data']['target_id']
        RoleActionGrant.objects.filter(role=self.role, permission__codename='view_workreport').update(scope='WORKSHOP')
        self.assertEqual(self.muse.tool('factory_work_assignees', q=self.worker.display_name)['data']['items'], [])
        self.assertEqual(self.muse.tool('factory_work_detail', id=pk)['status'], 404)
        summary = self.muse.tool('factory_daily_brief')['data']['work_summary']
        self.assertEqual((summary['open'], summary['items']), (0, []))
        self.assertEqual(self.muse.tool('factory_work_create', **body)['status'], 404)
        self.assertEqual(FactoryWork.objects.count(), 1)

    def test_brief_and_list_track_real_employee_result_without_writing_or_double_counting(self):
        work = self.apply('factory_work_create', self.params)
        pk = work['id']
        self.feedback(pk, 'accept')
        self.feedback(pk, 'blocked', '等仓库提供清点记录')
        BusinessTask.objects.filter(pk=pk).update(due_at=timezone.now() - timedelta(minutes=1))
        with CaptureQueriesContext(connection) as sql:
            response = self.muse.tool('factory_daily_brief')
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                             or 'nextval(' in q['sql'].lower() for q in sql))
        self.assertEqual(response['status'], 200, response)
        summary = response['data']['work_summary']
        self.assertEqual([summary[k] for k in ('blocked', 'overdue', 'attention', 'open')], [1, 1, 1, 1])
        self.assertEqual([r['id'] for r in summary['items']], [pk])
        self.assertEqual(summary['items'][0]['task_number'], self.task.task_number)
        self.assertNotIn('等仓库提供清点记录', str(summary))
        overview = self.muse.tool('factory_overview')['data']['work_summary']
        self.assertEqual(overview, {k: v for k, v in summary.items() if k not in ('items', 'more')})
        pending = self.muse.tool('factory_action_items')['data']
        self.assertEqual(pending['work_summary'], summary)
        self.assertEqual(pending['count'], 0)
        self.assertNotIn('work_summary', self.muse.tool('factory_action_items', remind_only=True)['data'])
        self.feedback(pk, 'submit', '已核对齐料，实收 20 支')
        review = self.muse.tool('factory_daily_brief')['data']['work_summary']
        self.assertEqual([review[k] for k in ('submitted', 'ready_for_review', 'overdue', 'blocked')], [1, 1, 0, 0])
        self.assertNotIn('实收 20 支', str(review))
        self.apply('factory_work_verify', {'decision': 'approve', 'note': '结果符合要求'}, id=pk)
        done = self.muse.tool('factory_daily_brief')['data']['work_summary']
        self.assertEqual((done['open'], done['attention'], done['completed_today'], done['items']), (0, 0, 1, []))

    @override_settings(FACTORY_WORK_READER_ENABLED=True)
    def test_reader_and_primary_share_only_authorized_tracking_and_cannot_skip_confirmation(self):
        work = self.apply('factory_work_create', self.params)
        reader = FactoryMcpClient()
        reader.credentials(HTTP_AUTHORIZATION='Bearer ' + exchange(reader))
        paired = reader.tool('factory_connect', code=invite(self.employee, self.role, can_act=False, reader=True))
        self.assertEqual(paired['data']['daily_brief']['work_summary']['pending'], 1)
        self.assertEqual(reader.tool('factory_daily_brief')['data']['work_summary'],
                         self.muse.tool('factory_daily_brief')['data']['work_summary'])
        self.assertEqual(reader.tool('factory_work_detail', id=work['id'])['data']['number'], work['number'])
        for name in WRITES:
            self.assertEqual(reader.tool(name, phase='preview')['status'], 403)
        with override_settings(FACTORY_WORK_ENABLED=False):
            for name in ('factory_overview', 'factory_action_items', 'factory_daily_brief'):
                result = reader.tool(name)
                self.assertNotIn('work_summary', result['data'])
                self.assertNotIn('work_list', result['links'])
        self.assertEqual(self.muse.tool('factory_work_list')['data']['count'], 1)

    @override_settings(FACTORY_WORK_READER_ENABLED=False, FACTORY_INSPECTION_ENABLED=True,
                       FACTORY_COORDINATION_ENABLED=True)
    def test_primary_only_rollout_keeps_reader_out_of_work_including_first_brief(self):
        work = self.apply('factory_work_create', self.params)
        reader = FactoryMcpClient()
        reader.credentials(HTTP_AUTHORIZATION='Bearer ' + exchange(reader))
        paired = reader.tool('factory_connect', code=invite(self.employee, self.role, can_act=False, reader=True))
        self.assertNotIn('work_summary', paired['data']['daily_brief'])
        self.assertNotIn('coordination', paired['data']['daily_brief'])
        tools = reader.rpc('tools/list').json()['result']['tools']
        self.assertFalse(any(t['name'].startswith('factory_work_') for t in tools))
        for name in READS | WRITES | {'factory_work_ask'}:
            self.assertEqual(reader.tool(name, id=work['id'])['status'], 403)
        for name in ('factory_daily_brief', 'factory_action_items', 'factory_overview'):
            response = reader.tool(name)
            self.assertEqual(response['status'], 200)
            self.assertNotIn('work_summary', response['data'])
            self.assertNotIn('work_list', response['links'])
        self.assertEqual(self.muse.tool('factory_daily_brief')['data']['work_summary']['open'], 1)
        self.assertEqual(set(self.visible()), READS | WRITES | {'factory_work_ask'})

    def test_attention_pagination_due_date_and_owner_filters(self):
        tomorrow = timezone.localtime().replace(hour=0, minute=10, second=0, microsecond=0) + timedelta(days=1)
        for i in range(12):
            task = BusinessTask.objects.create(created_by_employee=self.employee, assignee_employee=self.worker,
                title=f'追踪回货 {i}', origin_code=FACTORY_WORK_ORIGIN, due_at=tomorrow + timedelta(minutes=i))
            FactoryWork.objects.create(task=task, criteria='核对数量')
        self.feedback(task.pk, 'accept')
        summary = self.muse.tool('factory_daily_brief')['data']['work_summary']
        self.assertEqual((summary['open'], summary['attention'], summary['due_tomorrow']), (12, 11, 12))
        self.assertTrue(summary['more'])
        self.assertEqual(len(summary['items']), 10)
        filters = {'assignee_id': str(self.worker.pk), 'due_on': tomorrow.date().isoformat()}
        self.assertEqual(self.muse.tool('factory_work_list', **filters, attention_only=True)['data']['count'], 11)
        self.assertEqual(self.muse.tool('factory_work_list', **filters, number=task.task_number)['data']['count'], 1)
        for other in ({'assignee_id': str(uuid4())}, {'due_on': timezone.localdate().isoformat()}):
            self.assertEqual(self.muse.tool('factory_work_list', **other)['data']['count'], 0)
        for invalid in ({'due_on': '2026-02-30'}, {'assignee_id': '未知员工'}, {'attention_only': 1}):
            self.assertEqual(self.muse.tool('factory_work_list', **invalid)['status'], 400)

    def test_work_source_unavailable_does_not_break_existing_brief_or_show_false_zero(self):
        with patch('apps.assistant_api.factory_tools.work_summary', side_effect=DatabaseError('internal')):
            response = self.muse.tool('factory_daily_brief')
        self.assertEqual(response['status'], 200)
        self.assertIsNone(response['data']['work_summary'])
        self.assertTrue(any('厂长工作安排' in note for note in response['warnings']))
        self.assertNotIn('internal', str(response['warnings']))
        self.assertIn('in_production', response['data']['overview'])

    def test_invalid_inputs_do_not_create_work(self):
        for field, value in [('criteria', ' '), ('due_at', '2099-01-01T12:00:00'),
                             ('due_at', '2020-01-01T12:00:00+08:00'), ('price', '10'), ('assignee_id', '张三')]:
            with self.subTest(field=field):
                result = self.muse.tool('factory_work_create', phase='preview', idempotency_key='invalid',
                                        parameters={**self.params, field: value})
                self.assertEqual(result['status'], 400, result)
        self.assertFalse(FactoryWork.objects.exists())
        self.assertFalse(ActionReceipt.objects.exists())
