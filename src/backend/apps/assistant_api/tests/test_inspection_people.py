"""巡检核对真实派工、打卡报工、考勤快照与待审状态。"""
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleGrantResource
from apps.access_control.tests.test_resource_scopes import grant_workshop_role
from apps.attendance.models import AttendanceMonth, AttendancePerson, AttendanceSyncRun
from apps.organizations.models import Employee
from apps.samples.models import SampleRequest
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from apps.workflow.factory_access import manager_context
from apps.workshop_config.models import Workshop
from apps.workshop_config.tests.factories import production_employee
from apps.workshop_reporting.models import EmployeeWorkAssignment, WageScheme, WageSchemeEvent
from apps.workshop_reporting.tests import test_punch_reports as fixture
from ..inspection_people import inspect


@override_settings(ASSISTANT_BRIEF_TIMES={'unreported_after': '18:00'}, FACTORY_INSPECTION_STALE_DAYS=2)
class InspectionPeopleTests(APITestCase):
    scheme_payload = fixture.PunchWorkReportTests.scheme_payload
    create_approved_scheme = fixture.PunchWorkReportTests.create_approved_scheme
    capture = fixture.PunchWorkReportTests.capture
    prepare = fixture.PunchWorkReportTests.prepare
    assign_role = fixture.PunchWorkReportTests.assign_role

    def setUp(self):
        fixture.PunchWorkReportTests.setUp(self)
        self.now = timezone.localtime().replace(hour=18, minute=0, second=0, microsecond=0)
        self.context = manager_context(self.employee)
        self.corp = get_config().corp_id
        self.month = AttendanceMonth.objects.create(corp_id=self.corp, month=self.today.strftime('%Y-%m'))
        self.run = AttendanceSyncRun.objects.create(period=self.month, status='SUCCESS', idempotency_key=uuid4())
        self.month.active_run = self.run
        self.month.save(update_fields=['active_run'])

    def attendance(self, employee, punches=2):
        user = str(employee.pk)
        WeComBinding.objects.create(corp_id=self.corp, user_id=user.upper(), employee=employee, source='MANUAL')
        person = AttendancePerson.objects.create(corp_id=self.corp, user_id=user)
        self.run.members.create(person=person, user_id=user, name=employee.display_name)
        return self.run.records.create(kind='daily', step_index=0, row_index=self.run.records.count(),
            user_id=user, date=self.today, payload={'checkin_count': punches})

    def scan(self, previous=(), now=None):
        with CaptureQueriesContext(connection) as queries:
            results, self.notes = inspect(self.context, now or self.now, list(previous))
        self.assertFalse(any(row['sql'].lstrip().upper().startswith(('INSERT ', 'DELETE ', 'UPDATE '))
                             for row in queries))
        return {row.rule: row for row in results}

    def test_missing_excludes_exempt_and_unassigned_pending_is_already_submitted(self):
        self.attendance(self.worker)
        for code in ('FACTORY_MANAGER', 'METAL_DIRECTOR', 'SEWING_DIRECTOR', 'ASSEMBLY_DIRECTOR', None):
            employee = production_employee(workshop=self.workshop, position='操作工', name=code or '无派工')
            self.attendance(employee)
            if code:
                self.assign_role(employee, code)
                EmployeeWorkAssignment.objects.create(employee=employee, schedule_product=self.schedule_product,
                                                       work_item=self.line.work_item)
        self.assertFalse(self.scan(now=self.now - timedelta(seconds=1)))
        with override_settings(ASSISTANT_BRIEF_TIMES={'unreported_after': None}):
            self.assertFalse(self.scan())
        with override_settings(ASSISTANT_BRIEF_TIMES={'unreported_after': '25:76'}):
            self.assertFalse(self.scan())
            self.assertTrue(any('无效' in note for note in self.notes))
        items, _ = inspect(self.context, self.now, [])
        self.assertEqual([(item.rule, item.evidence['employee']) for item in items],
                         [('report_missing', self.worker.display_name)])
        self.capture(0)
        self.assertFalse(self.scan(items)['report_missing'].active)

    def test_previous_day_still_unreported_requires_same_visible_assignment(self):
        record = self.attendance(self.worker)
        initial = self.scan()
        tomorrow = self.now + timedelta(days=1)
        self.assertTrue(self.scan(initial.values(), tomorrow.replace(hour=8))['report_missing'].active)
        run = self.run
        if tomorrow.month != self.now.month:
            month = AttendanceMonth.objects.create(corp_id=self.corp, month=tomorrow.strftime('%Y-%m'))
            run = AttendanceSyncRun.objects.create(period=month, status='SUCCESS', idempotency_key=uuid4())
            month.active_run = run
            month.save(update_fields=['active_run'])
        run.records.create(kind='daily', step_index=1, row_index=0, user_id=record.user_id,
                           date=tomorrow.date(), payload={'checkin_count': 1})
        result, _ = inspect(self.context, tomorrow, list(initial.values()))
        self.assertEqual([row.severity for row in result], ['IMPORTANT', 'URGENT'])
        self.assignment.delete()
        EmployeeWorkAssignment.objects.create(employee=self.worker, schedule_product=self.schedule_product,
                                               work_item=self.line.work_item)
        self.assertFalse(self.scan(initial.values(), tomorrow.replace(hour=8)))

    def test_visible_snapshot_required_and_scoped(self):
        self.attendance(self.worker)
        initial = self.scan()
        self.assertTrue(initial['report_missing'].active)
        self.run.status = 'FAILED'
        self.run.save(update_fields=['status'])
        self.assertFalse(self.scan(initial.values()))
        self.assertTrue(any('考勤快照' in note for note in self.notes))
        self.run.status = 'SUCCESS'
        self.run.save(update_fields=['status'])
        user = get_user_model().objects.create_user('inspect-limited')
        emp = Employee.objects.create(user=user, display_name='其他车间', employee_code='INSPECT-OTHER')
        for app, code in [('attendance', 'view_attendance'), ('workshop_reporting', 'view_workreport'),
                          ('production_scheduling', 'view_all_productionschedule')]:
            user.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=code))
        other, _ = Workshop.objects.get_or_create(name='装配车间')
        grants = grant_workshop_role(emp, ['workshop_reporting.view_workreport'], [other])
        with override_settings(MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=True):
            self.context = manager_context(emp)
            self.assertFalse(self.scan(initial.values()))
            RoleGrantResource.objects.filter(grant__in=grants).update(workshop=self.workshop)
            self.context = manager_context(emp)
            self.assertTrue(self.scan(initial.values())['report_missing'].active)

    def test_zero_punch_requires_fresh_snapshot_and_verified_punch_closes(self):
        record = self.attendance(self.worker, 0)
        waiting = self.capture(1)
        route = fixture.PunchWorkReportTests.route + str(waiting.pk) + '/confirm/'
        from apps.core.api.concurrency import etag_for_instance
        response = self.client.post(route, {}, format='json', HTTP_IF_MATCH=etag_for_instance(waiting))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn('report_no_punch', self.scan())
        self.assertTrue(any('早于报工' in note for note in self.notes))
        AttendanceSyncRun.objects.filter(pk=self.run.pk).update(created_at=timezone.now())
        initial = self.scan()
        self.assertTrue(initial['report_no_punch'].active)
        record.payload['checkin_count'] = 1
        record.save(update_fields=['payload'])
        self.assertFalse(self.scan(initial.values())['report_no_punch'].active)

    def test_backlog_requires_original_rows_and_detects_combined_over_limit(self):
        count = int(self.line.required_quantity_snapshot)
        first = self.capture(count)
        second = self.capture(1)
        initial = self.scan()
        self.assertEqual(set(initial), {'report_over_limit'})
        self.assertEqual(initial['report_over_limit'].task_number, self.task.task_number)
        later = self.now + timedelta(days=3)
        delayed = self.scan(now=later)
        self.assertEqual(delayed['report_backlog'].evidence['pending_count'], 2)
        for row in (first, second):
            row.confirmed_at = later
            row.confirmed_by = self.employee
            row.save(update_fields=['confirmed_at', 'confirmed_by'])
        resolved = self.scan(delayed.values(), later)
        self.assertEqual(set(resolved), set(delayed))
        self.assertTrue(all(not row.active for row in resolved.values()))

    def test_review_waits_skip_self_and_verify_real_status(self):
        sample = SampleRequest.objects.create(owner_employee=self.employee, request_number='INSPECT-01',
            status='DIRECTOR_REVIEW', requested_at=timezone.now())
        scheme = self.line.scheme
        WageScheme.objects.filter(pk=scheme.pk).update(status='PENDING_APPROVAL')
        later = self.now + timedelta(days=3)
        self.assertEqual(set(self.scan(now=later)), {'sample_waiting'})
        WageSchemeEvent.objects.filter(scheme=scheme, action='SUBMITTED').update(actor_employee=self.worker)
        waiting = self.scan(now=later)
        self.assertEqual(set(waiting), {'sample_waiting', 'wage_waiting'})
        self.assertFalse(any('price' in str(item.evidence) or 'amount' in str(item.evidence) for item in waiting.values()))
        SampleRequest.objects.filter(pk=sample.pk).update(status='MATERIALS_PENDING')
        WageScheme.objects.filter(pk=scheme.pk).update(status='RETURNED')
        resolved = self.scan(waiting.values(), later)
        self.assertEqual(set(resolved), set(waiting))
        self.assertTrue(all(not item.active for item in resolved.values()))
