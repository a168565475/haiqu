from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.db import connection
from django.http import Http404, HttpRequest
from django.test import TestCase, override_settings

from apps.access_control.tests.test_resource_scopes import grant_workshop_role
from apps.inventory.assembly_reporting_limits import assembly_reporting_limit
from apps.inventory.models import FinishedGoodsReceipt, InternalSemiFinishedReceipt
from apps.inventory.tests.test_assembly_receipts import AssemblyFixture
from apps.inventory.tests.test_tube_processing_services import TubeProcessingFixture
from apps.inventory.tube_processing_services import metal_component_limits
from ..models import WorkReport, WorkReportLine
from ..training_receipt_readiness import ensure_receipt_ready


def practice(case, workshop, worker):
    request = HttpRequest()
    request.method, request.path = 'POST', '/__training__/prepare/'
    request.user, request.employee = case.user, case.employee
    seat = {'database': connection.settings_dict['NAME'], 'role': 'director', 'device': 'desktop',
            'taskNumber': case.task.task_number, 'workshop': workshop}
    # 普通 Django 测试库没有训练库归属标记，仅替换训练席位解析。
    actors = {'director': {'userId': case.user.pk}, 'reporter-d': {'employeeId': str(worker.pk)}}
    case.enterContext(patch('apps.workshop_reporting.training_receipt_readiness.resolve_training_actors',
                            return_value=actors))
    return request, seat


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True, TUBE_OUTSOURCING_ENABLED=True)
class MetalReadinessTests(TubeProcessingFixture, TestCase):
    def test_missing_operation_is_filled_once_without_touching_original_report_or_receipt(self):
        self.report((7,), lines=self.lines[:1])
        request, seat = practice(self, 'METAL', self.worker)
        original = WorkReportLine.objects.get()
        self.assertTrue(ensure_receipt_ready(request, seat, 'semi'))
        self.assertFalse(ensure_receipt_ready(request, seat, 'semi'))
        value = metal_component_limits(self.product_line)['components'][self.component]
        self.assertEqual(value['allowance']['remaining'], 1)
        original.refresh_from_db()
        self.assertEqual(original.quantity, 7)
        self.assertEqual(WorkReportLine.objects.count(), 2)
        self.assertFalse(InternalSemiFinishedReceipt.objects.exists())
        with self.assertRaises(Http404):
            ensure_receipt_ready(request, {**seat, 'database': 'different'}, 'semi')


class AssemblyReadinessTests(AssemblyFixture, TestCase):
    @override_settings(ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_desktop_prepares_two_only_for_unreported_operation(self):
        self.prepare(quantity=100, report_operations=2)
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='workshop_reporting', codename='add_workreport'))
        grant_workshop_role(self.employee, ['workshop_reporting.add_workreport'], [self.assembly_scheme.workshop])
        self.user = type(self.user).objects.get(pk=self.user.pk)
        original, to_prepare = WorkReportLine.objects.order_by('line_number')
        worker = to_prepare.workshop_employee
        to_prepare.delete()
        request, seat = practice(self, 'ASSEMBLY', worker)
        self.assertTrue(ensure_receipt_ready(request, seat, 'finished'))
        self.assertFalse(ensure_receipt_ready(request, seat, 'finished'))
        self.assertEqual(assembly_reporting_limit(self.line)['reported_minimum'], 2)
        original.refresh_from_db()
        self.assertGreater(original.quantity, 2)
        self.assertEqual(WorkReport.objects.count(), 2)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())
