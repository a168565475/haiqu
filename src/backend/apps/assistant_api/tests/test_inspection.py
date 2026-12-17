"""从实际 MCP 连接、员工接口和巡检命令验收异常生命周期。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from io import StringIO
import json
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import DatabaseError, connection, connections
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleActionGrant
from apps.audit.models import AuditLog
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.workflow.tests.test_factory_notifications import WorkNotificationFixture
from apps.wecom.models import NotificationDelivery, NotificationEvent
from apps.wecom.notification_selectors import recipient_payload, unread_count
from apps.workflow.factory_access import manager_context
from apps.workflow.models import BusinessTask, FactoryInspection, FactoryIssue
from ..factory_access import invite
from ..inspection import inspect_manager
from ..models import ActionReceipt, AssistantToken
from . import test_factory_work as work
from .factory_plan_fixture import FactoryPlanFixture
from .mcp_client import FactoryMcpClient
from .test_factory_connection import exchange

TOOLS = {'factory_inspection', 'factory_issue_list', 'factory_issue_detail',
         'factory_issue_track', 'factory_issue_update', 'factory_issue_review'}


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_INSPECTION_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False,
                   CACHES={name: {**cfg, 'LOCATION': 'inspection-' + name} for name, cfg in work.CACHES.items()},
                   FACTORY_MCP_ORIGIN='http://127.0.0.1:8080', MODULE_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True, FACTORY_INSPECTION_ACK_HOURS=2,
                   FACTORY_INSPECTION_ESCALATE_HOURS=24)
class InspectionMcpTests(APITestCase):
    preview = work.FactoryWorkMcpTests.preview
    apply = work.FactoryWorkMcpTests.apply
    feedback = work.FactoryWorkMcpTests.feedback

    def setUp(self):
        work.FactoryWorkMcpTests.setUp(self)
        self.now = timezone.localtime()
        self.task.status = 'READY'
        self.task.save(update_fields=['status'])

    def scan(self, **delta):
        return inspect_manager(manager_context(self.employee), now=self.now + timedelta(**delta))

    def issue(self):
        return FactoryIssue.objects.get(rule='START_DELAY')

    def write(self, op, **params):
        name = 'factory_issue_' + op
        body = self.preview(name, params, id=str(self.issue().pk))
        self.assertEqual(self.muse.tool(name, **{**body, 'confirmed': False})['status'], 400)
        result = self.muse.tool(name, **body)
        self.assertEqual(result['status'], 200, result)
        receipt = result['data']
        self.assertTrue(receipt['applied'])
        self.assertEqual(self.muse.tool(name, **body)['data'], {**receipt, 'replayed': True})
        self.assertEqual(ActionReceipt.objects.filter(actor=self.employee, key=body['idempotency_key']).count(), 1)
        self.assertTrue(AuditLog.objects.filter(pk=receipt['audit_id'], object_id=self.issue().pk,
                                               actor_employee=self.employee, object_type='FACTORY_ISSUE').exists())
        return receipt['result']

    def test_command_readonly_then_once_idempotency_brief_and_actual_inbox(self):
        self.assertIsNone(self.muse.tool('factory_inspection')['data'])
        output = StringIO()
        with CaptureQueriesContext(connection) as sql:
            call_command('process_factory_inspections', once=True, dry_run=True, stdout=output)
        self.assertEqual(json.loads(output.getvalue())['counters']['rules']['START_DELAY'], 1)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) for q in sql))
        self.assertFalse(FactoryInspection.objects.exists())
        self.assertFalse(FactoryIssue.objects.exists())
        call_command('process_factory_inspections', once=True, stdout=StringIO())
        call_command('process_factory_inspections', once=True, stdout=StringIO())
        issue = self.issue()
        self.assertEqual((issue.version, issue.status), (1, 'NEW'))
        self.assertEqual(AuditLog.objects.filter(object_type='FACTORY_ISSUE', object_id=issue.pk).count(), 1)
        self.assertEqual(unread_count(self.employee.pk), 1)
        self.assertEqual(unread_count(self.worker.pk), 0)
        event = NotificationEvent.objects.get(event_code='FACTORY_INSPECTION')
        self.assertEqual(recipient_payload(event.recipients.get(), self.user)['event_name'], '厂长巡检')
        self.assertFalse(NotificationDelivery.objects.filter(channel='WECOM').exists())
        summary = self.muse.tool('factory_inspection')['data']
        self.assertEqual(summary['attention'], 1)
        self.assertEqual(self.muse.tool('factory_daily_brief')['data']['inspection'], summary)
        listed = self.muse.tool('factory_issue_list', task_number=self.task.task_number, attention_only=True)
        self.assertEqual(listed['data']['items'][0]['id'], str(issue.pk))
        self.assertEqual(self.muse.tool('factory_issue_list', since=issue.attention_at.isoformat())['data']['items'], [])
        detail = self.muse.tool('factory_issue_detail', id=str(issue.pk))['data']
        self.assertEqual(detail['events'][0]['action'], 'DETECT')
        for field in ('customer', 'price', 'amount', 'quotation', 'currency', 'contract_number'):
            self.assertNotIn(field, json.dumps([summary, listed, detail]))

    @override_settings(FACTORY_INSPECTION_SILENT=True)
    def test_silent_inspection_keeps_muse_attention_and_audit_without_any_delivery(self):
        call_command('process_factory_inspections', once=True, stdout=StringIO())
        issue = self.issue()
        self.assertEqual(issue.severity, 'URGENT')
        self.assertIsNotNone(issue.attention_at)
        self.assertTrue(AuditLog.objects.filter(object_type='FACTORY_ISSUE', object_id=issue.pk, action='DETECT').exists())
        self.assertEqual(self.muse.tool('factory_inspection')['data']['attention'], 1)
        self.assertFalse(NotificationEvent.objects.filter(event_code='FACTORY_INSPECTION').exists())
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_track_update_then_real_review_only_closes_when_started(self):
        self.scan()
        due = self.now + timedelta(hours=1)
        tracked = self.write('track', note='现场核实', due_at=due.isoformat())
        self.assertEqual(tracked['status'], 'TRACKING')
        self.assertEqual(unread_count(self.employee.pk), 0)
        self.write('update', note='已联系车间')
        self.assertEqual(self.write('review')['status'], 'TRACKING')
        body = self.preview('factory_issue_review', {}, id=str(self.issue().pk))
        self.task.status = 'IN_PRODUCTION'
        self.task.save(update_fields=['status'])
        self.assertEqual(self.muse.tool('factory_issue_review', **body)['status'], 409)
        self.assertEqual(self.issue().status, 'TRACKING')
        self.assertEqual(self.write('review', note='复查开工状态')['status'], 'RESOLVED')
        self.assertEqual(self.muse.tool('factory_issue_list', status='RESOLVED')['data']['items'][0]['id'], tracked['id'])
        self.assertEqual(self.muse.tool('factory_inspection')['data']['open'], 0)

    def test_worker_submission_does_not_resolve_production_issue_or_accept_work(self):
        assignment = self.apply('factory_work_create', self.params)
        pk = assignment['id']
        self.scan()
        self.write('track', note='关联跟进人', work_id=pk)
        self.feedback(pk, 'accept')
        self.feedback(pk, 'submit', '已处理，请核对')
        self.scan(minutes=1)
        issue = self.issue()
        self.assertEqual((issue.status, issue.work_status), ('TRACKING', 'SUBMITTED'))
        self.assertIsNotNone(issue.attention_at)
        self.assertTrue(AuditLog.objects.filter(object_id=issue.pk, action='MISMATCH').exists())
        self.task.status = 'IN_PRODUCTION'
        self.task.save(update_fields=['status'])
        self.scan(minutes=2)
        self.assertEqual(self.issue().status, 'RESOLVED')
        self.assertEqual(self.muse.tool('factory_work_detail', id=pk)['data']['status'], 'SUBMITTED')
        self.task.status = 'READY'
        self.task.save(update_fields=['status'])
        self.scan(minutes=3)
        self.assertEqual(self.issue().pk, issue.pk)
        self.assertEqual(self.issue().status, 'NEW')
        self.assertIsNone(self.issue().work_id)

    def test_timeouts_only_once_and_old_preview_loses_version(self):
        self.scan()
        self.write('track', note='十分钟后复查', due_at=(self.now + timedelta(minutes=10)).isoformat())
        saved = self.preview('factory_issue_update', {'note': '稍后跟进'}, id=str(self.issue().pk))
        self.scan(minutes=9)
        self.assertIsNone(self.issue().attention_at)
        self.scan(minutes=10)
        self.scan(minutes=11)
        self.assertEqual(AuditLog.objects.filter(object_id=self.issue().pk, action='ESCALATE').count(), 1)
        self.assertEqual(NotificationEvent.objects.filter(event_code='FACTORY_INSPECTION').count(), 2)
        self.assertEqual(self.muse.tool('factory_issue_update', **saved)['status'], 409)
        self.assertEqual(self.muse.tool('factory_inspection')['data']['escalated'], 1)

    def test_double_postponement_and_repeated_check_keep_the_same_alert(self):
        self.scan()
        for hour in (1, 2, 3):
            due = (self.now + timedelta(hours=hour)).isoformat()
            self.write('track' if hour == 1 else 'update', note='约定处理时间', due_at=due)
        issue = self.issue()
        self.assertEqual(issue.delay_count, 2)
        self.assertIsNotNone(issue.attention_at)
        self.scan(minutes=5)
        self.write('update', note='补充记录', due_at=due)
        self.assertEqual(self.issue().attention_at, issue.attention_at)
        self.assertEqual(self.issue().severity, 'URGENT')

    def test_unknown_source_never_closes_or_issues_false_success(self):
        self.scan()
        version = self.issue().version
        with patch('apps.assistant_api.inspection_production.inspect', side_effect=DatabaseError):
            result = self.scan(minutes=2)
            self.assertTrue(any('来源暂不可用' in s for s in result['warnings']))
            self.assertTrue(any('缺少核实依据' in s for s in result['warnings']))
            response = self.muse.tool('factory_issue_review', id=str(self.issue().pk), phase='preview',
                                      idempotency_key=str(uuid4()), parameters={})
            self.assertEqual(response['status'], 409)
        self.assertEqual((self.issue().version, self.issue().status), (version, 'NEW'))

    def test_unaccepted_overdue_and_actual_feedback(self):
        work_id = self.apply('factory_work_create', self.params)['id']
        BusinessTask.objects.filter(pk=work_id).update(created_at=self.now - timedelta(hours=3))
        self.scan()
        item = FactoryIssue.objects.get(domain='work')
        self.assertTrue(item.evidence['unaccepted'])
        self.scan(hours=3)
        self.assertEqual(FactoryIssue.objects.get(pk=item.pk).severity, 'URGENT')
        self.feedback(work_id, 'accept')
        self.feedback(work_id, 'submit', '已反馈处理结果')
        self.scan(hours=4)
        self.assertEqual(FactoryIssue.objects.get(pk=item.pk).status, 'RESOLVED')

    def test_no_duplicate_on_untracked_timeout_and_inbox_disappears_after_role_loss(self):
        self.scan()
        self.scan(hours=25)
        self.scan(hours=26)
        self.assertEqual(AuditLog.objects.filter(object_id=self.issue().pk, action='ESCALATE').count(), 1)
        self.assertEqual(unread_count(self.employee.pk), 1)
        self.erp.force_login(self.user)
        inbox = self.erp.get('/api/v1/notifications/inbox/')
        self.assertEqual(inbox.status_code, 200)
        self.assertTrue(any(row['event_code'] == 'FACTORY_INSPECTION' for row in inbox.data['data']))
        EmployeeRoleAssignment.objects.filter(employee=self.employee, role_profile=self.role).delete()
        self.assertEqual(unread_count(self.employee.pk), 0)
        self.assertEqual(self.muse.rpc('tools/list').status_code, 401)

    def test_invalid_association_and_no_confirmation_leave_issue_and_work_unchanged(self):
        self.scan()
        params = {key: value for key, value in self.params.items() if key != 'task_number'}
        assignment = self.apply('factory_work_create', params)
        pk = str(self.issue().pk)
        result = self.muse.tool('factory_issue_track', phase='preview', id=pk, idempotency_key=str(uuid4()),
                                parameters={'work_id': assignment['id'], 'note': '核对任务'})
        self.assertEqual(result['status'], 400)
        self.assertEqual(self.issue().version, 1)
        self.assertEqual(BusinessTask.objects.get(pk=assignment['id']).business_version, assignment['version'])

    def test_role_reader_scope_replay_and_switch(self):
        self.scan()
        tools = {t['name'] for t in self.muse.rpc('tools/list').json()['result']['tools']}
        self.assertTrue(TOOLS.issubset(tools))
        with override_settings(FACTORY_INSPECTION_ENABLED=False):
            for name in TOOLS:
                self.assertEqual(self.muse.tool(name)['status'], 403)
            self.assertNotIn('inspection', self.muse.tool('factory_daily_brief')['data'])
        reader = FactoryMcpClient()
        reader.credentials(HTTP_AUTHORIZATION='Bearer ' + exchange(reader))
        paired = reader.tool('factory_connect', code=invite(self.employee, self.role, can_act=False, reader=True))
        self.assertNotIn('inspection', paired['data']['daily_brief'])
        for name in TOOLS:
            self.assertEqual(reader.tool(name)['status'], 403)
        pk = str(self.issue().pk)
        args = self.preview('factory_issue_track', {'note': '安排跟进', 'due_at': self.params['due_at']}, id=pk)
        self.assertEqual(self.muse.tool('factory_issue_track', **args)['status'], 200)
        RoleActionGrant.objects.filter(role=self.role, permission__codename='view_workreport').update(scope='WORKSHOP')
        self.assertEqual(self.muse.tool('factory_issue_detail', id=pk)['status'], 404)
        self.assertEqual(self.muse.tool('factory_issue_track', **args)['status'], 409)
        self.assertIsNone(self.muse.tool('factory_inspection')['data'])
        AssistantToken.objects.filter(employee=self.employee).update(can_act=False)
        self.assertEqual(self.muse.tool('factory_issue_update', id=pk)['status'], 403)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, FACTORY_WORK_ENABLED=True,
                   FACTORY_INSPECTION_ENABLED=True, FACTORY_MCP_ORIGIN='http://127.0.0.1:8080',
                   CACHES={name: {**cfg, 'LOCATION': 'inspection-tube-' + name} for name, cfg in work.CACHES.items()})
class InspectionTargetTests(FactoryPlanFixture, APITestCase):
    preview = work.FactoryWorkMcpTests.preview

    def test_promised_partial_return_then_final_auto_resolution(self):
        role, _ = RoleProfile.objects.get_or_create(role_code='FACTORY_MANAGER', defaults={
            'display_name': '厂长', 'auth_group': Group.objects.create(name='inspection-target')})
        EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=role, effective_from=timezone.now())
        self.muse = FactoryMcpClient.for_employee(self.employee, role)
        order = self.plan()
        order = self.write_plan(order, 'dispatch', self.dispatch_payload(quantity='100'))
        now = timezone.localtime()
        context = manager_context(self.employee)
        inspect_manager(context, now=now)
        issue = FactoryIssue.objects.get(rule='OUTSIDE_RETURN')
        params = {'due_at': (now + timedelta(hours=1)).isoformat(), 'note': '先回 100 支',
                  'promised_quantity': '100', 'unit': '支'}
        tool = 'factory_issue_track'
        bad = self.muse.tool(tool, id=str(issue.pk), phase='preview', idempotency_key=str(uuid4()),
                             parameters={**params, 'unit': '米'})
        self.assertEqual(bad['status'], 400)
        args = self.preview(tool, params, id=str(issue.pk))
        result = self.muse.tool(tool, **args)
        self.assertEqual(result['status'], 200, result)
        update = self.preview('factory_issue_update', {'note': '调整复查时间，数量不变',
                              'due_at': (now + timedelta(minutes=65)).isoformat()}, id=str(issue.pk))
        self.assertEqual(self.muse.tool('factory_issue_update', **update)['status'], 200)
        order = self.write_plan(order, 'receipt', self.receipt_payload(order, '80'))
        inspect_manager(context, now=now + timedelta(minutes=65))
        issue.refresh_from_db()
        self.assertEqual(issue.evidence['commitment']['missing'], '20')
        self.assertIsNotNone(issue.escalated_at)
        order = self.write_plan(order, 'receipt', self.receipt_payload(order, '20'))
        for minute in (70, 80):
            inspect_manager(context, now=now + timedelta(minutes=minute))
        issue.refresh_from_db()
        self.assertEqual(issue.status, 'TRACKING')
        self.assertIsNone(issue.escalated_at)
        self.assertTrue(issue.evidence['commitment']['met'])
        self.assertEqual(AuditLog.objects.filter(object_id=issue.pk, action='TARGET_MET').count(), 1)
        self.write_plan(order, 'receipt', self.receipt_payload(order, '100'))
        inspect_manager(context, now=now + timedelta(hours=2))
        issue.refresh_from_db()
        self.assertEqual(issue.status, 'RESOLVED')


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_INSPECTION_ENABLED=True, FACTORY_INSPECTION_INTERVAL=600,
                   CACHES={name: {**cfg, 'LOCATION': 'inspection-watch-' + name} for name, cfg in work.CACHES.items()})
class InspectionWorkerTests(WorkNotificationFixture, TransactionTestCase):
    def test_two_scans_and_periodic_worker_share_one_issue_and_one_inbox_alert(self):
        barrier = Barrier(2)

        def check():
            try:
                barrier.wait(timeout=10)
                call_command('process_factory_inspections', once=True, stdout=StringIO())
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            threads = [pool.submit(check) for _ in range(2)]
            for thread in threads:
                thread.result(timeout=25)
        # 仅跳过两轮之间的十分钟等待，真实执行数据库扫描、去重与站内提醒。
        with patch('apps.assistant_api.management.commands.process_factory_inspections.time.sleep',
                   side_effect=[None, KeyboardInterrupt]) as sleep:
            call_command('process_factory_inspections', watch=True, stdout=StringIO())
            self.assertEqual(sleep.call_count, 2)
            sleep.assert_called_with(600)
        self.assertEqual(FactoryIssue.objects.get().version, 1)
        self.assertEqual(NotificationEvent.objects.filter(event_code='FACTORY_INSPECTION').count(), 1)
        self.assertEqual(AuditLog.objects.filter(object_type='FACTORY_ISSUE').count(), 1)
