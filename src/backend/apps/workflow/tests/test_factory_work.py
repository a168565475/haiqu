"""普通员工与厂长分别使用 Session 和 MCP，只在测试库运行。"""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.assistant_api.tests.mcp_client import FactoryMcpClient
from apps.audit.models import AuditLog
from apps.wecom.models import NotificationEvent, WeComBinding
from ..factory_notifications import process_due_reminders
from ..models import TaskEvent
from .test_factory_notifications import WORK_CACHES, WorkNotificationFixture


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False, CACHES=WORK_CACHES)
class FactoryEmployeeTests(WorkNotificationFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.base = '/api/v1/factory-work/'
        self.url = f'{self.base}{self.task.pk}/'
        self.erp = APIClient()
        self.erp.force_login(self.worker.user)
        self.muse = FactoryMcpClient.for_employee(self.manager, self.assignment.role_profile)

    def report(self, action, note='', *, status=200, key=None, etag=None):
        headers = {'HTTP_IDEMPOTENCY_KEY': key or str(uuid4()), 'HTTP_IF_MATCH': etag or self.erp.get(self.url)['ETag']}
        response = self.erp.post(self.url + 'feedback/', {'action': action, 'note': note}, format='json', **headers)
        self.assertEqual(response.status_code, status, response.data)
        return response

    def manage(self, name, data, *, status=200):
        body = {'id': str(self.task.pk), 'idempotency_key': str(uuid4()), 'parameters': data}
        preview = self.muse.tool('factory_work_' + name, phase='preview', **body)
        self.assertEqual(preview['status'], status, preview)
        if status != 200:
            return
        result = self.muse.tool('factory_work_' + name, phase='execute', confirmed=True,
                                confirmation=preview['data']['confirmation'], **body)
        self.assertEqual(result['status'], 200, result)
        return result['data']['result']

    def test_only_current_worker_may_act_and_no_sales_task_backdoor(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        self.assertEqual(len(self.erp.get(self.base).data['items']), 1)
        self.erp.force_login(self.other.user)
        self.assertEqual(self.erp.get(self.base).data['items'], [])
        self.assertEqual(self.erp.get(self.url).status_code, 404)
        self.report('accept', status=404, etag='"forged"')
        self.erp.force_login(self.manager.user)
        self.assertFalse(self.erp.get(self.url).data['can_feedback'])
        self.report('accept', status=403)
        for suffix in ('', 'complete/'):
            url = f'/api/v1/tasks/{self.task.pk}/{suffix}'
            response = self.erp.post(url, {'note': '跳过验收'}, format='json') if suffix else self.erp.get(url)
            self.assertIn(response.status_code, (403, 404))
        self.assertFalse(TaskEvent.objects.exists())
        with override_settings(FACTORY_WORK_ENABLED=False):
            self.assertEqual(self.erp.get(self.base).status_code, 404)

    def test_retries_etag_and_feedback_validation(self):
        self.report('submit', '未接单直接提交', status=409)
        old = self.erp.get(self.url)['ETag']
        response = self.erp.post(self.url + 'feedback/', {'action': 'accept'}, format='json', HTTP_IF_MATCH=old)
        self.assertEqual(response.status_code, 400)
        response = self.erp.post(self.url + 'feedback/', {'action': 'accept'}, format='json', HTTP_IDEMPOTENCY_KEY='key')
        self.assertEqual(response.status_code, 428)
        first = self.report('accept', key='accept', etag=old)
        same = self.report('accept', key='accept', etag=old)
        self.assertEqual(first['ETag'], same['ETag'])
        self.assertNotEqual(old, first['ETag'])
        self.report('progress', '其他操作', key='accept', status=409)
        self.report('progress', '旧版本', etag=old, status=412)
        self.report('blocked', ' ', status=400)
        self.report('submit', ' ', status=400)
        self.report('verify', '自行验收', status=400)
        self.assertEqual(self.task.events.count(), 1)
        self.assertEqual(NotificationEvent.objects.filter(event_code='FACTORY_WORK').count(), 1)
        self.assertEqual(AuditLog.objects.filter(object_type='FACTORY_WORK', action='ACCEPT').count(), 1)

    def test_block_resume_return_and_verify_only_after_new_result(self):
        self.report('accept')
        self.assertEqual(self.report('blocked', '尚缺一件配件').data['status'], 'BLOCKED')
        self.assertEqual(self.muse.tool('factory_work_list', status='BLOCKED', overdue=True)['data']['count'], 1)
        self.assertEqual(self.report('progress', '配件已齐').data['status'], 'IN_PROGRESS')
        self.report('submit', '已完成，待清点', key='first-submit')
        self.report('progress', '修改已提交结果', status=409)
        self.assertEqual(process_due_reminders(now=self.now + timedelta(days=1)), 0)
        self.manage('remind', {'note': '催办'}, status=409)
        self.manage('verify', {'decision': 'return', 'note': '还要数量'}, status=400)
        later = self.now + timedelta(days=2)
        returned = self.manage('verify', {'decision': 'return', 'note': '补充实际数量', 'due_at': later.isoformat()})
        self.assertEqual((returned['status'], returned['result']), ('IN_PROGRESS', ''))
        self.assertEqual(returned['events'][-1]['changes']['due_at']['after'], returned['due_at'])
        self.report('submit', '已完成，待清点', key='first-submit', status=409)
        self.assertTrue(any(event['note'] == '已完成，待清点' for event in returned['events']))
        self.assertEqual(self.task.reminders.get(status='SCHEDULED').remind_at, later)
        self.manage('verify', {'decision': 'approve', 'note': '通过'}, status=409)
        self.report('submit', '已清点共 20 件')
        result = self.manage('verify', {'decision': 'approve', 'note': '数量已核对'})
        self.assertEqual((result['status'], result['result']), ('COMPLETED', '已清点共 20 件'))
        self.assertTrue(result['completed_at'])
        self.assertEqual(process_due_reminders(now=later), 0)
        self.assertFalse(self.erp.get(self.url).data['can_feedback'])
        self.manage('update', {'priority': 'HIGH', 'reason': '不允许重开'}, status=409)
        self.assertEqual(self.task.events.count(), 7)

    def test_reassign_requires_new_acceptance_and_revokes_original_access(self):
        self.report('accept')
        self.report('blocked', '未联系上加工厂')
        new_due = self.now + timedelta(days=1)
        result = self.manage('update', {'assignee_id': str(self.other.pk), 'reason': '交接', 'due_at': new_due.isoformat()})
        self.assertEqual((result['status'], result['blocker']), ('PENDING', ''))
        changes = result['events'][-1]['changes']
        self.assertEqual(set(changes), {'assignee', 'assignee_id', 'due_at'})
        self.assertEqual(changes['assignee_id'], {'before': str(self.worker.pk), 'after': str(self.other.pk)})
        self.assertEqual(self.erp.get(self.url).status_code, 404)
        self.report('submit', '冒领', status=404, etag='"old"')
        self.assertEqual(process_due_reminders(now=self.now), 0)
        self.assertEqual(self.task.reminders.get(status='SCHEDULED').remind_at, new_due)
        self.erp.force_login(self.other.user)
        self.assertNotIn('changes', self.erp.get(self.url).data['events'][-1])
        self.report('progress', '未接单', status=409)
        self.report('accept')
        self.assertEqual(process_due_reminders(now=new_due), 1)
        self.assertEqual(process_due_reminders(now=new_due), 0)

    def test_disabled_after_submission_allows_replacement_but_not_fake_feedback(self):
        self.report('accept')
        self.report('submit', '已联系')
        change = {'assignee_id': str(self.other.pk), 'reason': '人员变动'}
        self.manage('update', change, status=409)
        self.worker.user.is_active = False
        self.worker.user.save(update_fields=['is_active'])
        summary = self.muse.tool('factory_action_items')['data']['work_summary']
        self.assertEqual((summary['submitted'], summary['reassign_needed'], summary['ready_for_review']), (1, 1, 0))
        self.assertFalse(summary['items'][0]['assignee_available'])
        self.manage('verify', {'decision': 'approve', 'note': '验收原结果'}, status=403)
        result = self.manage('update', change)
        self.assertEqual((result['status'], result['result']), ('PENDING', ''))
        self.assertEqual([event['action'] for event in result['events']], ['accept', 'submit', 'update'])

    def test_unreachable_and_out_of_scope_assignees_cannot_receive(self):
        self.manage('update', {'assignee_id': str(self.manager.pk), 'reason': '自批'}, status=403)
        WeComBinding.objects.create(employee=self.other, corp_id='factory-test', user_id='employee', source='MANUAL')
        self.assertEqual(self.muse.tool('factory_work_assignees', q=self.other.display_name)['data']['items'], [])
        self.manage('update', {'assignee_id': str(self.other.pk), 'reason': '无登录权限'}, status=403)
        self.assertFalse(self.task.events.exists())
