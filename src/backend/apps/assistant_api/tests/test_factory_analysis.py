"""生产分析走真实 MCP 入口，测试只在 Django 隔离库创建生产、工作和巡检记录。"""
from datetime import date, timedelta
import json
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.db import DatabaseError, connection
from django.test import SimpleTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.production_tasks.models import ProductionDeliveryBatch
from apps.production_tasks.tests import test_dashboard_api as dashboard
from apps.reference_data.models import ProductionUnit
from apps.workflow.factory_access import manager_context
from apps.workflow.models import FactoryInspection, FactoryIssue
from ..analysis_history import issue_review
from ..analysis_review import review
from ..factory_access import invite
from ..factory_analysis import period
from ..inspection import inspect_manager
from ..models import AssistantToken
from . import test_factory_work as work
from .mcp_client import FactoryMcpClient
from .test_factory_connection import exchange

TOOLS = {'factory_tomorrow_readiness', 'factory_bottlenecks', 'factory_workshop_load', 'factory_delay_analysis',
         'factory_weekly_review', 'factory_monthly_review', 'factory_outsourcing_performance'}
CONFIG = dict(FACTORY_INSPECTION_ENABLED=True, FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False,
              FACTORY_ANALYSIS_ENABLED=True, FACTORY_MCP_ORIGIN='http://127.0.0.1:8080',
              CACHES={name: {**cfg, 'LOCATION': 'factory-analysis-' + name} for name, cfg in work.CACHES.items()})


class ReviewPeriodTests(SimpleTestCase):
    def test_complete_calendar_periods_and_partial_period(self):
        self.assertEqual(period('weekly-review', date(2027, 1, 4), None),
                         (date(2026, 12, 28), date(2027, 1, 3), False))
        self.assertEqual(period('monthly-review', date(2024, 3, 15), None),
                         (date(2024, 2, 1), date(2024, 2, 29), False))
        self.assertEqual(period('monthly-review', date(2027, 1, 1), None),
                         (date(2026, 12, 1), date(2026, 12, 31), False))
        self.assertEqual(period('weekly-review', date(2027, 1, 6), date(2027, 1, 4)),
                         (date(2027, 1, 4), date(2027, 1, 6), True))


def check_read(test, name, **args):
    with CaptureQueriesContext(connection) as sql:
        result = test.muse.tool(name, **args)
    test.assertEqual(result['status'], 200, result)
    test.assertTrue(result['generated_at'])
    test.assertEqual(result['timezone'], 'Asia/Shanghai')
    test.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                         or 'nextval(' in q['sql'].lower() for q in sql))
    payload = json.dumps(result, ensure_ascii=False).lower()
    test.assertNotRegex(payload, r'customer|currency|amount|price|salary|quotation|合同金额|报价|客户名称|发票')
    return result


@override_settings(**CONFIG, SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class AnalysisTests(dashboard.DashboardFixture, APITestCase):
    receipt = dashboard.ProductionDashboardApiTests.receipt
    reporting_data = dashboard.ProductionDashboardApiTests.reporting_data
    read = check_read

    def setUp(self):
        super().setUp()
        self.grant('workshop_reporting.view_workreport', 'workshop_reporting.view_all_workreport',
                   'production_scheduling.view_productionschedule', 'inventory.view_finishedgoodsreceipt',
                   'outsourcing.view_outsourcingorder')
        self.role, _ = RoleProfile.objects.get_or_create(role_code='FACTORY_MANAGER', defaults={
            'display_name': '厂长', 'auth_group': Group.objects.create(name='analysis-manager')})
        EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=self.role,
                                               effective_from=timezone.now() - timedelta(days=1))
        self.muse = FactoryMcpClient.for_employee(self.employee, self.role, can_act=False)

    def review(self, start, end):
        self.warnings = []
        return review(manager_context(self.employee), self.today + timedelta(days=start), self.today + timedelta(days=end),
                      timezone.localtime(), self.warnings)

    def test_primary_readonly_discovers_all_and_queries_never_scan_or_write(self):
        self.reporting_data()
        tomorrow = self.task('TOMORROW', 3)
        tomorrow.planned_start_date = self.today + timedelta(days=1)
        tomorrow.save(update_fields=['planned_start_date'])
        specs = self.muse.rpc('tools/list').json()['result']['tools']
        self.assertEqual({s['name'] for s in specs if s['name'] in TOOLS and s['annotations']['readOnlyHint']}, TOOLS)
        for name in sorted(TOOLS):
            with self.subTest(name=name):
                result = self.read(name)
                self.assertIsNotNone(result['data'], result)
        self.assertFalse(FactoryInspection.objects.exists())
        self.assertFalse(FactoryIssue.objects.exists())

    def test_reader_disabled_and_revoked_denied_even_when_calling_directly(self):
        with override_settings(FACTORY_ANALYSIS_ENABLED=False):
            for name in TOOLS:
                self.assertEqual(self.muse.tool(name)['status'], 403)
            self.assertEqual(self.muse.tool('factory_me')['status'], 200)
        reader = FactoryMcpClient()
        reader.credentials(HTTP_AUTHORIZATION='Bearer ' + exchange(reader))
        reader.tool('factory_connect', code=invite(self.employee, self.role, can_act=False, reader=True))
        with override_settings(FACTORY_WORK_READER_ENABLED=True):
            self.assertFalse({s['name'] for s in reader.rpc('tools/list').json()['result']['tools']} & TOOLS)
            for name in TOOLS:
                self.assertEqual(reader.tool(name)['status'], 403)
        AssistantToken.objects.filter(employee=self.employee).update(revoked_at=timezone.now())
        self.assertEqual(self.muse.rpc('tools/list').status_code, 401)

    def test_invalid_dates_arguments_and_write_attempts_rejected(self):
        for tool, params in [('factory_weekly_review', {'date': '2026-02-30'}),
                             ('factory_monthly_review', {'date': str(self.today + timedelta(days=1))}),
                             ('factory_delay_analysis', {'page': 0}), ('factory_bottlenecks', {'phase': 'execute'}),
                             ('factory_outsourcing_performance', {'start_date': str(self.today)}),
                             ('factory_outsourcing_performance', {'start_date': '2025-01-02', 'end_date': '2025-01-01'}),
                             ('factory_outsourcing_performance', {'start_date': '2020-01-01', 'end_date': '2021-12-01'})]:
            self.assertEqual(self.muse.tool(tool, **params)['status'], 400, (tool, params))

    def test_live_risks_only_visible_tasks_and_no_false_cause(self):
        task = self.task('LATE', -3)
        self.receipt(task.products.get(), 'PART', 20)
        self.task('OTHER', -8, employee=Employee.objects.create(employee_code='A-OTHER', display_name='其他员工'))
        result = self.read('factory_delay_analysis')['data']
        self.assertEqual((result['tasks'], result['overdue_tasks']), (1, 1))
        row, = result['items']
        self.assertEqual((row['task_number'], row['overdue_days'], row['delivery_gaps'][0]['missing']),
                         (task.task_number, 3, '80'))
        self.assertEqual(row['signals'][0]['rule'], 'UNSCHEDULED')
        self.assertIn('核实', row['conclusion'])
        self.assertTrue(row['recommendations'])
        self.assertEqual(self.read('factory_delay_analysis', task_number='DASH-OTHER')['data']['items'], [])
        self.assertNotIn('DASH-OTHER', str(self.review(-10, 0)))

    def test_last_day_cutoff_and_later_receipts_never_rewrite_period(self):
        task = self.task('CUT', -2)
        self.receipt(task.products.get(), 'ARRIVED-LATER', 100)
        old = self.review(-7, -2)['production']['delivery']
        self.assertEqual((old['delayed'], old['pending_due_today'], old['on_time_rate']), (1, 0, 0))
        self.assertEqual(old['longest_delays'][0]['missing_at_end'], '100')
        current = self.review(-7, 0)['production']['delivery']
        item, = current['longest_delays']
        self.assertEqual((item['days_late'], item['covered_on'], item['missing_at_end']), (2, str(self.today), '0'))
        self.assertEqual(self.read('factory_delay_analysis', task_number=task.task_number)['data']['overdue_tasks'], 0)

    def test_split_uses_batch_dates_and_prior_receipts_without_double_credit(self):
        task = self.task('SPLIT', 30)
        task.delivery_method = 'SPLIT'
        task.save(update_fields=['delivery_method'])
        for index, quantity in ((1, 30), (2, 70)):
            ProductionDeliveryBatch.objects.create(production_task=task, line_number=index, quantity=quantity,
                                                   delivery_date=self.today - timedelta(days=3-index))
        early = self.receipt(task.products.get(), 'EARLY', 30)
        early.received_at = timezone.now() - timedelta(days=3)
        early.save(update_fields=['received_at'])
        self.receipt(task.products.get(), 'LATE', 40)
        data = self.review(-2, 0)['production']
        self.assertEqual(data['confirmed_in_period_by_unit'], {self.unit.unit_name: '40'})
        delivery = data['delivery']
        self.assertEqual((delivery['on_time'], delivery['delayed'], delivery['on_time_rate']), (1, 1, 50))
        delayed, = delivery['longest_delays']
        self.assertEqual((delayed['batch'], delayed['required_to_date'], delayed['missing_at_end']), (2, '100', '30'))

    def test_workshop_operations_plans_and_confirmed_stock_separate_by_unit_and_product(self):
        self.reporting_data()
        first = self.task('A')
        self.schedule(first)
        self.receipt(first.products.get(), 'EXTRA', 150)
        second = self.task('B')
        unit = ProductionUnit.objects.create(unit_code='SET-REVIEW', unit_name='复盘套')
        second.products.update(unit=unit)
        self.schedule(second)
        self.receipt(second.products.get(), 'SECOND', 50)
        result = self.review(-1, 0)
        operation, = result['workshop_reports'][0]['operations']
        self.assertEqual(operation['quantity'], '25')
        data = result['production']
        self.assertEqual(data['confirmed_in_period_by_unit'], {self.unit.unit_name: '150', unit.unit_name: '50'})
        plans = {row['unit']: row for row in data['current_schedule_by_unit']}
        self.assertEqual(plans[self.unit.unit_name]['planned'], '200')
        self.assertEqual(plans[self.unit.unit_name]['on_time'], '100')
        self.assertEqual(plans[unit.unit_name]['on_time_rate'], 50)
        self.assertEqual(data['delivery']['pending_due_today'], 2)
        self.assertIsNone(result['issues'])
        self.assertTrue(any('巡检事件' in warning for warning in self.warnings))

    def test_absent_rights_and_failed_source_return_unknown_while_other_blocks_survive(self):
        self.task('DUE', -1)
        with patch('apps.assistant_api.analysis_review.record_queryset', side_effect=DatabaseError):
            report = self.read('factory_weekly_review', date=str(self.today))
        self.assertIsNone(report['data']['production']['delivery'])
        self.assertIsNotNone(report['data']['work'])
        self.assertTrue(any('来源暂不可用' in warning for warning in report['warnings']))
        self.user.user_permissions.clear()
        self.grant('production_tasks.view_productiontask', 'workshop_reporting.view_workreport')
        for name in ('factory_bottlenecks', 'factory_workshop_load', 'factory_outsourcing_performance'):
            self.assertEqual(self.muse.tool(name)['status'], 403)
        data = self.read('factory_monthly_review', date=str(self.today))['data']
        self.assertIsNone(data['outsourcing'])
        self.assertIsNone(data['production']['delivery'])
        self.assertIsNone(data['production']['current_schedule_by_unit'])
        result = self.read('factory_delay_analysis')
        self.assertIsNone(result['data']['overdue_tasks'])
        self.assertTrue(any('入库读取范围不完整' in note for note in result['warnings']))

    def test_lost_manager_report_permission_blocks_all_analysis_even_with_schedule_permission(self):
        self.user.user_permissions.clear()
        self.grant('production_tasks.view_productiontask', 'production_scheduling.view_productionschedule')
        visible = {s['name'] for s in self.muse.rpc('tools/list').json()['result']['tools']}
        self.assertIn('factory_overview', visible)
        self.assertFalse(visible & TOOLS)
        for name in TOOLS:
            self.assertEqual(self.muse.tool(name)['status'], 403)


@override_settings(**CONFIG, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class ManagementReviewTests(APITestCase):
    setUp = work.FactoryWorkMcpTests.setUp
    preview = work.FactoryWorkMcpTests.preview
    apply = work.FactoryWorkMcpTests.apply
    feedback = work.FactoryWorkMcpTests.feedback
    read = check_read

    def test_period_uses_real_work_events_extensions_and_acceptance_not_employee_submission(self):
        work_id = self.apply('factory_work_create', self.params)['id']
        for hour in (3, 4):
            self.apply('factory_work_update', {'reason': '核对业务原件',
                       'due_at': (timezone.now() + timedelta(hours=hour)).isoformat()}, id=work_id)
        self.feedback(work_id, 'accept')
        self.feedback(work_id, 'submit', '员工反馈内容不应出现在周报')
        args = {'date': str(timezone.localdate())}
        report = self.read('factory_weekly_review', **args)['data']
        self.assertEqual(report['work']['repeated_extensions'], 1)
        self.assertEqual(report['work']['completion_rate'], 0)
        self.assertNotIn('员工反馈内容', str(report))
        self.apply('factory_work_verify', {'decision': 'approve', 'note': '已核实'}, id=work_id)
        monthly = self.read('factory_monthly_review', **args)['data']
        self.assertEqual(monthly['work']['completion_rate'], 100)
        self.assertEqual(monthly['work']['all_completed_in_period'], 1)

    def test_observed_resolved_and_reopened_count_same_issue_once(self):
        for status in ('READY', 'IN_PRODUCTION', 'READY'):
            self.task.status = status
            self.task.save(update_fields=['status'])
            inspect_manager(manager_context(self.employee))
        report = self.read('factory_monthly_review', date=str(timezone.localdate()))['data']
        counts = report['issues']
        self.assertEqual((counts['observed'], counts['resolved_during_period'], counts['reopened']), (1, 1, 1))
        self.assertEqual(counts['by_rule'], {'START_DELAY': 1})
        tomorrow = timezone.localtime() + timedelta(days=1)
        carry, _ = issue_review(manager_context(self.employee), tomorrow.date(), tomorrow.date(), tomorrow, [])
        self.assertEqual((carry['observed'], carry['resolved_during_period'], carry['reopened']), (1, 0, 0))
