"""厂长从 Muse 追问，负责人在原 ERP 工作详情反馈。"""
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.wecom.models import NotificationEvent
from apps.workflow.factory_notifications import work_recipient_accessible
from apps.workflow.factory_selectors import question_state
from apps.workflow.models import FactoryWork
from apps.workflow.tests import test_factory_work as employee_work
from apps.workflow.tests.test_factory_notifications import WorkNotificationFixture
from ..models import AssistantToken
from . import test_factory_work as manager_work
from .mcp_client import FactoryMcpClient
from .test_factory import CACHES

ASK = 'factory_work_ask'
QUESTION = {'note': '预计几点送到？'}


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False, FACTORY_COORDINATION_ENABLED=True,
                   FACTORY_INSPECTION_ENABLED=True,
                   CACHES={name: {**cfg, 'LOCATION': 'coordination-ask-' + name} for name, cfg in CACHES.items()},
                   FACTORY_MCP_ORIGIN='http://127.0.0.1:8080')
class CoordinationQuestionTests(WorkNotificationFixture, APITestCase):
    report = employee_work.FactoryEmployeeTests.report
    manage = employee_work.FactoryEmployeeTests.manage
    preview = manager_work.FactoryWorkMcpTests.preview
    apply = manager_work.FactoryWorkMcpTests.apply

    def setUp(self):
        super().setUp()
        self.employee = self.manager
        self.pk = str(self.task.pk)
        self.url = f'/api/v1/factory-work/{self.pk}/'
        self.erp = APIClient()
        self.erp.force_login(self.worker.user)
        self.muse = FactoryMcpClient.for_employee(self.manager, self.assignment.role_profile)

    def state(self):
        return question_state(FactoryWork.objects.select_related('task').get(pk=self.pk))

    @override_settings(FACTORY_WORK_WECOM_ENABLED=True)
    def test_confirmed_once_only_in_app_no_change_to_schedule(self):
        old = self.erp.get(self.url)['ETag']
        preview = self.muse.tool(ASK, id=self.pk, phase='preview', parameters=QUESTION, idempotency_key='ask-1')
        self.assertEqual(preview['status'], 200, preview)
        self.assertEqual(preview['data']['channels'], ['站内消息'])
        self.assertEqual(preview['data']['note'], QUESTION['note'])
        self.assertEqual(preview['data']['after']['assignee_id'], str(self.worker.pk))
        self.assertFalse(NotificationEvent.objects.filter(event_code='FACTORY_WORK').exists())
        result = self.apply(ASK, QUESTION, id=self.pk)
        self.assertEqual(result['delivery']['action'], 'ask')
        self.task.refresh_from_db()
        self.assertEqual((self.task.status, self.task.due_at, self.task.business_version), ('PENDING', self.now, 2))
        reminder = self.task.reminders.get()
        self.assertEqual((reminder.pk, reminder.status, reminder.remind_at), (self.reminder.pk, 'SCHEDULED', self.now))
        event = NotificationEvent.objects.get(event_code='FACTORY_WORK')
        self.assertEqual(event.context['action'], 'ask')
        self.assertNotIn(QUESTION['note'], event.rendered_body)
        row = event.recipients.get()
        self.assertEqual(row.employee_id, self.worker.pk)
        self.assertEqual(row.deliveries.get(channel='IN_APP').status, 'ACCEPTED')
        external = row.deliveries.get(channel='WECOM')
        self.assertEqual((external.status, external.error_code), ('SKIPPED', 'FACTORY_WORK_IN_APP_ONLY'))
        self.assertFalse(work_recipient_accessible(row, self.worker.user, for_delivery=True))
        self.report('accept', etag=old, status=412)
        question, = self.erp.get(self.url).data['events']
        self.assertEqual((question['label'], question['note']), ('厂长追问', QUESTION['note']))
        self.erp.force_login(self.other.user)
        self.assertEqual(self.erp.get(self.url).status_code, 404)

    def test_only_feedback_after_question_counts_and_pending_duplicates_are_rejected(self):
        sent = self.manage('ask', QUESTION)['events'][-1]
        self.report('accept')
        self.assertEqual(self.state(), {'question': QUESTION['note'], 'asked_at': sent['at'], 'answered_at': None,
                                        'reply': '', 'reply_action': ''})
        self.manage('ask', {'note': '是否有缺件？'})
        self.manage('ask', QUESTION, status=409)
        self.report('progress', '数量已核对，齐全')
        state = self.state()
        self.assertEqual((state['question'], state['reply_action'], state['reply']),
                         ('是否有缺件？', 'progress', '数量已核对，齐全'))
        self.assertIsNotNone(state['answered_at'])
        self.manage('ask', QUESTION)
        self.assertIsNone(self.state()['answered_at'])
        self.report('blocked', '堵车，预计四点')
        self.assertEqual(self.state()['reply_action'], 'blocked')
        self.manage('ask', {'note': '到货了吗？'})
        self.report('submit', '四点全部到齐')
        self.assertEqual(self.state()['reply_action'], 'submit')
        self.manage('ask', QUESTION, status=409)
        self.manage('verify', {'decision': 'approve', 'note': '已核对'})
        self.manage('ask', QUESTION, status=409)

    def test_reassignment_even_back_to_previous_worker_resets_question_and_reply(self):
        self.report('accept')
        self.manage('ask', QUESTION)
        self.report('progress', '上午十点')
        self.manage('update', {'priority': 'HIGH', 'reason': '加急'})
        self.assertEqual(self.state()['reply'], '上午十点')
        self.manage('update', {'assignee_id': str(self.other.pk), 'reason': '交班'})
        self.assertIsNone(self.state())
        self.assertEqual(self.erp.get(self.url).status_code, 404)
        self.erp.force_login(self.other.user)
        self.assertFalse(any(e['label'] == '厂长追问' for e in self.erp.get(self.url).data['events']))
        self.report('accept')
        self.report('progress', '我正在核实')
        self.assertIsNone(self.state())
        self.manage('ask', QUESTION)
        self.manage('update', {'assignee_id': str(self.worker.pk), 'reason': '交还原负责人'})
        self.assertIsNone(self.state())
        self.manage('ask', QUESTION)
        self.assertIsNone(self.state()['answered_at'])

    def test_switch_permissions_and_version_rechecked_before_send(self):
        self.manage('ask', {'note': '   '}, status=400)
        body = self.preview(ASK, QUESTION, id=self.pk)
        self.report('accept')
        self.assertEqual(self.muse.tool(ASK, **body)['status'], 409)
        with override_settings(FACTORY_COORDINATION_ENABLED=False):
            self.assertEqual(self.muse.tool(ASK, **body)['status'], 403)
        AssistantToken.objects.filter(employee=self.manager).update(can_act=False)
        self.assertEqual(self.muse.tool(ASK, **body)['status'], 403)
        self.assertFalse(self.task.events.filter(event_type='ask').exists())
        self.assertFalse(NotificationEvent.objects.filter(context__action='ask').exists())

    def test_disabled_assignee_after_preview_cannot_receive_question(self):
        body = self.preview(ASK, QUESTION, id=self.pk)
        self.worker.user.is_active = False
        self.worker.user.save(update_fields=['is_active'])
        self.assertEqual(self.muse.tool(ASK, **body)['status'], 403)
        self.manage('ask', QUESTION, status=403)
        self.assertFalse(self.task.events.exists())
        self.assertFalse(NotificationEvent.objects.filter(event_code='FACTORY_WORK').exists())
