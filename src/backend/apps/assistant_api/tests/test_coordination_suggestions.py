"""单任务分工草案只读，候选人受实际角色、任职和厂长车间范围限制。"""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleActionGrant
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.workflow.factory_access import manager_context, manager_work
from apps.workflow.models import FactoryWork
from ..coordination_suggestions import suggest_actions
from ..models import AssistantToken
from . import test_factory_work as work


def risk(rule, stage='', severity='IMPORTANT'):
    return {'rule': rule, 'title': 'SECRET 不应转述的原文', 'stage': stage, 'severity': severity}


@override_settings(FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False,
                   CACHES={name: {**cfg, 'LOCATION': 'coord-suggestions-' + name} for name, cfg in work.CACHES.items()},
                   FACTORY_MCP_ORIGIN='http://127.0.0.1:8080', MODULE_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True)
class SuggestionTests(APITestCase):
    setUp = work.FactoryWorkMcpTests.setUp
    preview = work.FactoryWorkMcpTests.preview
    apply = work.FactoryWorkMcpTests.apply
    feedback = work.FactoryWorkMcpTests.feedback

    def assign(self, employee, code, *, expired=False):
        role, _ = RoleProfile.objects.get_or_create(role_code=code, defaults={
            'display_name': code, 'auth_group': Group.objects.get_or_create(name='coord-' + code)[0]})
        now = timezone.now()
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role,
                                              effective_from=now - timedelta(days=2),
                                              effective_to=now - timedelta(days=1) if expired else None)

    def drafts(self, *risks, reader=False):
        request = manager_context(self.employee)
        request.auth = AssistantToken.objects.get(employee=self.employee, purpose=AssistantToken.FACTORY)
        request.factory_connection = 'reader' if reader else 'primary'
        self.warnings = []
        with CaptureQueriesContext(connection) as sql:
            works = manager_work(request).select_related('task__assignee_employee')
            rows = suggest_actions(request, self.task, risks, works, self.warnings)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) or
                             'nextval(' in q['sql'].lower() for q in sql))
        self.assertNotIn('SECRET', json.dumps(rows, ensure_ascii=False))
        for order, row in enumerate(rows, 1):
            self.assertEqual((row['order'], row['task_number']), (order, self.task.task_number))
            self.assertIn(self.task.task_number, row['title'])
            self.assertTrue(row['criteria'] and row['question'] and row['next_step'])
            self.assertNotIn('assignee_id', row)
        return rows

    def test_active_role_only_distinct_people_same_name_and_lost_workshop_scope(self):
        same_name = Employee.objects.create(employee_code='COORD-OTHER', display_name=self.worker.display_name,
                                            user=get_user_model().objects.create_user('coord-other'))
        self.assign(self.worker, 'PURCHASING')
        self.assign(same_name, 'PURCHASING')
        self.assign(same_name, 'OUTSOURCING', expired=True)
        self.assign(self.employee, 'PURCHASING')
        findings = (risk('PURCHASE_OVERDUE'), risk('OUTSIDE_RETURN'))
        purchase, outside = self.drafts(*findings)
        self.assertEqual(purchase['candidate_count'], 2)
        self.assertCountEqual([p['id'] for p in purchase['candidates']], [str(self.worker.pk), str(same_name.pk)])
        self.assertEqual(set(purchase['candidates'][0]), {'id', 'name', 'department'})
        self.assertEqual(outside['candidate_count'], 0)
        self.assertTrue(outside['needs_confirmation'])
        RoleActionGrant.objects.filter(role=self.role, permission__codename='view_workreport').update(scope='WORKSHOP')
        self.assertEqual(self.drafts(*findings)[0]['candidates'], [])

    @override_settings(FACTORY_WORK_READER_ENABLED=True)
    def test_independent_reader_and_read_only_primary_never_return_candidates(self):
        self.assign(self.worker, 'PMC')
        self.assertEqual(self.drafts()[0]['candidate_count'], 1)
        for reader in (True, False):
            if not reader:
                AssistantToken.objects.filter(employee=self.employee).update(can_act=False)
            row, = self.drafts(risk('UNSCHEDULED'), reader=reader)
            self.assertEqual(row['candidates'], [])
            self.assertIsNone(row['candidate_count'])
            self.assertIn('不展示候选人', ''.join(self.warnings))

    def test_merge_by_step_and_workshop_and_review_delivery_last(self):
        self.assign(self.worker, 'METAL_DIRECTOR')
        rows = self.drafts(risk('DELIVERY_GAP'), risk('UNSCHEDULED'), risk('INBOUND_PENDING'),
                           risk('MATERIAL_UNISSUED'), risk('MATERIAL_UNISSUED', severity='URGENT'),
                           risk('STAGE_DELAY', '裁剪'), risk('STAGE_DELAY', '车缝'), risk('STAGE_DELAY', '金工'),
                           risk('MATERIAL_QUALITY_RETURN'), risk('PURCHASE_OVERDUE'), risk('OUTSIDE_RETURN'))
        self.assertEqual([row['role_code'] for row in rows], [
            'WAREHOUSE_KEEPER', 'QUALITY', 'PURCHASING', 'OUTSOURCING', 'METAL_DIRECTOR', 'SEWING_DIRECTOR',
            'WAREHOUSE_KEEPER', 'PMC'])
        self.assertEqual(rows[0]['severity'], 'URGENT')
        self.assertEqual(rows[0]['rules'], ['MATERIAL_UNISSUED'])
        self.assertEqual(rows[4]['candidates'][0]['id'], str(self.worker.pk))
        self.assertEqual(rows[5]['candidates'], [])
        self.assertIn('裁剪、车缝', rows[5]['question'])
        self.assertEqual(rows[-1]['rules'], ['DELIVERY_GAP', 'UNSCHEDULED'])
        self.assertFalse(FactoryWork.objects.exists())

    def test_historical_alert_requires_rechecking_before_new_assignment(self):
        inbound, plan = self.drafts({**risk('DELIVERY_GAP'), 'current': False})
        self.assertEqual((inbound['role'], plan['role_code']), ('成品仓管', 'PMC'))
        for row in (inbound, plan):
            self.assertIn('先复核原始凭证', row['next_step'])

    def test_follow_existing_work_and_review_employee_submission_without_leaking_text(self):
        self.assign(self.worker, 'WAREHOUSE_KEEPER')
        created = self.apply('factory_work_create', self.params)
        pk = created['id']
        pending, = self.drafts(risk('MATERIAL_UNISSUED'))
        self.assertEqual(pending['existing_work'], [{'id': pk, 'number': created['number'], 'status': 'PENDING'}])
        self.assertIn('避免重复', pending['next_step'])
        self.feedback(pk, 'accept')
        self.feedback(pk, 'submit', 'SECRET 员工反馈')
        review, = self.drafts(risk('WORK_PROGRESS'))
        self.assertEqual(review['existing_work'][0]['status'], 'SUBMITTED')
        self.assertIn('复核', review['next_step'])
        self.apply('factory_work_verify', {'decision': 'approve', 'note': '仓库已复核'}, id=pk)
        self.assertEqual(self.drafts(risk('MATERIAL_UNISSUED'))[0]['existing_work'], [])
        self.assertEqual(FactoryWork.objects.count(), 1)

    def test_no_invented_alerts_or_workshop_and_no_new_work_on_cancelled_task(self):
        self.assign(self.worker, 'METAL_DIRECTOR')
        plan, = self.drafts()
        self.assertEqual(plan['rules'], [])
        self.assertIsNone(plan['severity'])
        self.assertIn('开工', plan['question'])
        unknown, = self.drafts(risk('STAGE_DELAY'))
        self.assertEqual(unknown['candidates'], [])
        self.assertIn('确认负责车间', unknown['needs_confirmation'])
        self.task.status = 'CANCELLED'
        self.assertEqual(self.drafts(risk('DELIVERY_GAP')), [])
        self.assertIn('已取消', ''.join(self.warnings))
