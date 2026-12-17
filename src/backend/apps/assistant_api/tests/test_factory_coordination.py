"""真实 MCP 和员工登录态串联，写入仅限本次临时库。"""
from datetime import timedelta
from uuid import uuid4

from django.core.cache import caches
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.wecom.models import NotificationEvent
from apps.workflow.factory_access import manager_context
from apps.workflow.models import FactoryCoordination, FactoryIssue, FactoryWork
from ..factory_access import invite
from ..inspection import scope_key
from ..models import ActionReceipt, AssistantToken
from . import test_factory_analysis as analysis, test_factory_work as work
from .mcp_client import FactoryMcpClient
from .test_factory_connection import exchange

PLAN, LIST, DETAIL, START, UPDATE, CLOSE = (
    'factory_coordination_' + op for op in ('plan', 'list', 'detail', 'start', 'update', 'close'))
ASK = 'factory_work_ask'
READS, WRITES = {PLAN, LIST, DETAIL}, {START, UPDATE, CLOSE, ASK}
CONFIG = {**analysis.CONFIG, 'FACTORY_COORDINATION_ENABLED': True,
          'CACHES': {k: {**v, 'LOCATION': 'factory-coordination-' + k} for k, v in work.CACHES.items()}}


def start_args(task):
    return {'task_number': task.task_number, 'goal': '盯到全部成品入库',
            'review_at': (timezone.now() + timedelta(hours=2)).isoformat()}


class CoordinationHelpers:
    preview = work.FactoryWorkMcpTests.preview
    read = analysis.check_read

    def commit(self, name, params, **kw):
        body = self.preview(name, params, **kw)
        self.assertEqual(self.muse.tool(name, **{**body, 'confirmed': False})['status'], 400)
        first = self.muse.tool(name, **body)
        self.assertEqual(first['status'], 200, first)
        receipt = first['data']
        self.assertFalse(receipt['replayed'])
        self.assertTrue(receipt['applied'])
        self.assertEqual(self.muse.tool(name, **body)['data'], {**receipt, 'replayed': True})
        self.assertEqual(ActionReceipt.objects.filter(actor=self.employee, key=body['idempotency_key']).count(), 1)
        audit = AuditLog.objects.get(pk=receipt['audit_id'], object_id=receipt['target_id'],
                                     object_type='FACTORY_COORDINATION', actor_employee=self.employee)
        self.assertEqual(audit.after_data['source'], 'factory_mcp')
        self.assertEqual(audit.after_data['version'], receipt['result']['version'])
        return receipt['result']

    def reject(self, name, params, status, **kw):
        result = self.muse.tool(name, phase='preview', parameters=params, idempotency_key=str(uuid4()), **kw)
        self.assertEqual(result['status'], status, result)


@override_settings(**CONFIG, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class CoordinationTests(CoordinationHelpers, APITestCase):
    setUp = work.FactoryWorkMcpTests.setUp
    feedback = work.FactoryWorkMcpTests.feedback
    apply = work.FactoryWorkMcpTests.apply

    def test_plan_follow_up_reply_stale_confirmation_and_review(self):
        args = start_args(self.task)
        plan = self.read(PLAN, task_number=self.task.task_number.lower())['data']
        self.assertIsNone(plan['coordination'])
        self.assertNotIn(self.customer.account_name, str(plan))
        self.assertTrue(plan['suggestions'])
        self.assertEqual(plan['delivery']['state'], 'UNKNOWN')
        case = self.commit(START, args)
        pk = case['id']
        self.reject(START, args, 409)
        self.assertFalse(NotificationEvent.objects.filter(event_code='FACTORY_WORK').exists())
        self.assertEqual(self.read(LIST, attention_only=True)['data']['items'], [])
        work_id = self.apply('factory_work_create', self.params)['id']
        self.apply(ASK, {'note': '物料差几支，预计何时到？'}, id=work_id)
        self.feedback(work_id, 'accept')
        pending = self.read(DETAIL, id=pk)['data']['works'][0]
        self.assertIsNone(pending['question']['answered_at'])
        note = {'note': '已跟进，待到货', 'review_at': args['review_at']}
        old = self.preview(UPDATE, note, id=pk)
        self.feedback(work_id, 'blocked', '还差20支，预计三点到')
        self.assertEqual(self.muse.tool(UPDATE, **old)['status'], 409)
        self.assertEqual(FactoryCoordination.objects.get().version, 1)
        item = self.read(LIST, attention_only=True)['data']['items'][0]
        self.assertIn('执行受阻', item['decisions'])
        self.assertIn('工作进展有变化', item['changes'])
        brief = self.muse.tool('factory_daily_brief')['data']['coordination']
        self.assertEqual(item['attention_key'], brief['items'][0]['attention_key'])
        self.assertNotIn('还差20支', str(brief))
        detail = self.read(DETAIL, id=pk)['data']
        row = detail['works'][0]
        self.assertEqual(row['question']['reply'], '还差20支，预计三点到')
        self.assertEqual(row['latest_feedback']['action'], 'blocked')
        self.assertEqual(self.commit(UPDATE, note, id=pk)['version'], 2)
        self.assertEqual(self.read(LIST)['data']['attention'], 0)
        self.feedback(work_id, 'submit', '全部到齐')
        self.assertIn('有结果待验收', self.read(LIST)['data']['items'][0]['decisions'])
        self.reject(CLOSE, {'decision': 'complete', 'note': '员工回复已完成'}, 409, id=pk)
        self.apply('factory_work_verify', {'decision': 'approve', 'note': '核对来料'}, id=work_id)
        self.reject(CLOSE, {'decision': 'complete', 'note': '工作已验收'}, 409, id=pk)
        self.assertEqual(self.commit(CLOSE, {'decision': 'stop', 'note': '交给计划员继续跟'}, id=pk)['status'], 'STOPPED')
        self.assertEqual(self.read(LIST)['data']['total'], 0)
        self.assertEqual(self.read(LIST, status='STOPPED')['data']['total'], 1)
        detail = self.read(DETAIL, id=pk)['data']
        self.assertEqual([r['note'] for r in detail['history']], ['交给计划员继续跟', note['note'], ''])
        self.assertEqual(FactoryWork.objects.count(), 1)
        self.assertEqual(FactoryCoordination.objects.count(), 1)
        self.reject(UPDATE, note, 409, id=pk)
        self.assertNotEqual(self.commit(START, args)['id'], pk)

    def test_due_date_validation_repeated_reads_and_scope(self):
        args = start_args(self.task)
        for value in ('2025-01-01T10:00:00', (timezone.now() - timedelta(hours=1)).isoformat()):
            self.reject(START, {**args, 'review_at': value}, 400)
        self.reject(START, {**args, 'task_number': 'MISSING'}, 404)
        body = self.preview(START, args)
        self.assertEqual(self.muse.tool(START, **{**body, 'parameters': {**args, 'goal': '换目标'}})['status'], 409)
        self.assertFalse(FactoryCoordination.objects.exists())
        case = self.commit(START, args)
        FactoryCoordination.objects.update(review_at=timezone.now() - timedelta(minutes=1))
        first = self.read(LIST, attention_only=True)['data']['items'][0]
        self.assertEqual(first['changes'], ['已到复查时间'])
        self.assertEqual(first['attention_key'], self.read(LIST)['data']['items'][0]['attention_key'])
        self.assertEqual(self.read(LIST, page=2)['data']['items'], [])
        self.assertEqual(self.muse.tool(DETAIL, id=str(uuid4()))['status'], 404)
        FactoryCoordination.objects.update(manager=self.worker)
        self.assertEqual(self.muse.tool(DETAIL, id=case['id'])['status'], 404)
        self.assertEqual(self.read(LIST)['data']['total'], 0)
        self.assertIsNone(self.read(PLAN, task_number=self.task.task_number)['data']['coordination'])

    def test_gate_reader_and_primary_permissions(self):
        def tools(client):
            return {t['name']: t['annotations']['readOnlyHint'] for t in client.rpc('tools/list').json()['result']['tools']
                    if t['name'].startswith('factory_coordination_') or t['name'] == ASK}
        self.assertEqual(tools(self.muse), {name: name in READS for name in READS | WRITES})
        for flag in ('FACTORY_COORDINATION_ENABLED', 'FACTORY_INSPECTION_ENABLED', 'FACTORY_WORK_ENABLED'):
            with override_settings(**{flag: False}, ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'}):
                self.assertFalse(tools(self.muse))
                for name in READS | WRITES:
                    self.assertEqual(self.muse.tool(name)['status'], 403)
                self.assertNotIn('coordination', self.muse.tool('factory_daily_brief')['data'])
        reader = FactoryMcpClient()
        reader.credentials(HTTP_AUTHORIZATION='Bearer ' + exchange(reader))
        self.assertEqual(reader.tool('factory_connect', code=invite(self.employee, self.role, can_act=False,
                                                                     reader=True))['status'], 200)
        with override_settings(FACTORY_WORK_READER_ENABLED=True):
            self.assertFalse(tools(reader))
            for name in READS | WRITES:
                self.assertEqual(reader.tool(name)['status'], 403)
            self.assertNotIn('coordination', reader.tool('factory_daily_brief')['data'])
        AssistantToken.objects.filter(employee=self.employee).update(can_act=False)
        self.assertEqual(tools(self.muse), dict.fromkeys(READS, True))
        for name in WRITES:
            self.assertEqual(self.muse.tool(name)['status'], 403)
        data = self.read(PLAN, task_number=self.task.task_number)['data']
        self.assertFalse(any(r['candidates'] for r in data['suggestions']))

    def test_one_work_blocker_and_its_inspection_record_are_not_two_problems(self):
        case = self.commit(START, start_args(self.task))
        pk = self.apply('factory_work_create', self.params)['id']
        self.feedback(pk, 'accept')
        self.feedback(pk, 'blocked', '在等物料')
        now = timezone.now()
        issue = FactoryIssue.objects.create(manager=self.employee, scope=scope_key(manager_context(self.employee)),
                                            domain='work', rule='WORK_PROGRESS', key=pk, title='工作受阻待协调',
                                            task_number=self.task.task_number, severity='IMPORTANT',
                                            first_seen_at=now, checked_at=now)
        detail = self.read(DETAIL, id=case['id'])['data']
        self.assertEqual(detail['risk_counts']['WORK_PROGRESS'], 1)
        self.assertEqual(detail['works'][0]['open_issue_ids'], [str(issue.pk)])


@override_settings(**CONFIG, SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class VerifiedCoordinationTests(CoordinationHelpers, analysis.dashboard.DashboardFixture, APITestCase):
    receipt = analysis.dashboard.ProductionDashboardApiTests.receipt

    def setUp(self):
        analysis.dashboard.DashboardFixture.setUp(self)
        caches['configuration'].delete('assistant:ip:127.0.0.1')
        self.grant('workshop_reporting.view_workreport', 'workshop_reporting.view_all_workreport',
                   'production_tasks.change_productiontask', 'inventory.view_finishedgoodsreceipt')
        role, _ = analysis.RoleProfile.objects.get_or_create(role_code='FACTORY_MANAGER', defaults={
            'display_name': '厂长', 'auth_group': analysis.Group.objects.create(name='coordination-manager')})
        analysis.EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=role,
                                                      effective_from=timezone.now() - timedelta(days=1))
        self.muse = FactoryMcpClient.for_employee(self.employee, role)

    def test_require_goods_receipt_and_resolved_issues_never_change_production_status(self):
        task = self.task('COORD', -1)
        pk = self.commit(START, start_args(task))['id']
        complete = {'decision': 'complete', 'note': '凭证核对完毕'}
        self.reject(CLOSE, complete, 409, id=pk)
        self.assertEqual(self.read(DETAIL, id=pk)['data']['delivery']['state'], 'GAP')
        update = self.preview(UPDATE, {'note': '等待入库', 'review_at': start_args(task)['review_at']}, id=pk)
        self.receipt(task.products.get(), 'MATCHED', 100)
        changed, = self.read(LIST, attention_only=True)['data']['items']
        self.assertIn('交期或入库凭证有变化', changed['changes'])
        self.assertEqual(changed['delivery_state'], 'VERIFIED')
        self.assertEqual(self.muse.tool(UPDATE, **update)['status'], 409)
        body = self.preview(CLOSE, complete, id=pk)
        now = timezone.now()
        issue = FactoryIssue.objects.create(manager=self.employee, scope=scope_key(manager_context(self.employee)),
                                            domain='production', rule='DELIVERY_GAP', key=str(task.pk),
                                            title='入库待复核', task_number=task.task_number, severity='URGENT',
                                            first_seen_at=now, checked_at=now)
        self.assertEqual(self.muse.tool(CLOSE, **body)['status'], 409)
        self.reject(CLOSE, complete, 409, id=pk)
        self.assertIn('有紧急异常', self.read(LIST)['data']['items'][0]['decisions'])
        issue.scope = 'old-scope'
        issue.save()
        self.assertEqual(self.read(DETAIL, id=pk)['data']['issues'], [])
        self.reject(CLOSE, complete, 409, id=pk)
        issue.status, issue.resolved_at = 'RESOLVED', now
        issue.save()
        done = self.commit(CLOSE, complete, id=pk)
        self.assertEqual((done['status'], done['review_at']), ('COMPLETED', None))
        task.refresh_from_db()
        self.assertEqual(task.status, 'IN_PRODUCTION')
        self.assertEqual(self.read(DETAIL, id=pk)['data']['suggestions'], [])
        self.assertFalse(NotificationEvent.objects.filter(event_code='FACTORY_WORK').exists())
