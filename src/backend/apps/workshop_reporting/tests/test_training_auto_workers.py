from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.attendance.models import PersonalPunch
from apps.core.api.exceptions import Conflict
from apps.workshop_config.tests.factories import production_employee
from .. import punch_reports
from ..models import EmployeeWorkAssignment, PendingWorkReport, WageSchemeLine
from ..training_auto_workers import complete_employee_reports
from . import test_workshop_reporting_api as fixtures


class AutoEmployeePracticeTests(APITestCase):
    scheme_payload = fixtures.WorkshopReportingApiTests.scheme_payload
    create_approved_scheme = fixtures.WorkshopReportingApiTests.create_approved_scheme

    def setUp(self):
        fixtures.WorkshopReportingApiTests.setUp(self)
        scheme = self.create_approved_scheme().data["data"]
        self.line = WageSchemeLine.objects.get(pk=scheme["lines"][0]["id"])
        self.peer = production_employee(workshop=self.workshop, position="操作工", name="练习员工乙", is_supervisor=False)
        for employee in (self.worker, self.peer):
            EmployeeWorkAssignment.objects.create(employee=employee, schedule_product=self.schedule_product, work_item=self.line.work_item)
        self.seat = {"database": connection.settings_dict["NAME"], "taskNumber": self.task.task_number, "workshop": "METAL"}
        # 标准测试库没有管理员签发的训练数据库归属标记；员工、工价、派工与报工走真实数据链。
        self.enterContext(patch("apps.workshop_reporting.training_auto_workers.resolve_training_actors", return_value={
            "worker-a": {"employeeId": self.worker.pk}, "worker-b": {"employeeId": self.peer.pk},
        }))

    def test_retries_preserve_existing_employee_quantity_and_capped_group_total(self):
        today = timezone.localdate()
        rows = punch_reports.personal_assignments(self.worker, today)
        quantity = int(Decimal(rows[0]["required_quantity"]))
        prepared = punch_reports.validate_punch_rows(rows, [{"assignment_id": rows[0]["assignment_id"], "quantity": quantity}])
        punch_reports.save_punch_rows(self.worker, today, uuid4(), prepared)
        complete_employee_reports(self.seat)
        complete_employee_reports(self.seat)
        self.assertEqual(dict(PendingWorkReport.objects.values_list("employee_id", "quantity")), {
            self.worker.pk: quantity, self.peer.pk: 0,
        })
        self.assertEqual(PendingWorkReport.objects.count(), 2)
        self.assertFalse(PersonalPunch.objects.exists())
        PendingWorkReport.objects.update(confirmed_at=timezone.now(), confirmed_by=self.employee)
        self.assertIn("已经核实", complete_employee_reports(self.seat))
        self.assertEqual(PendingWorkReport.objects.filter(confirmed_at__isnull=False).count(), 2)

    def test_unrelated_task_cannot_generate_a_pending_report(self):
        with self.assertRaises(Conflict):
            complete_employee_reports({**self.seat, "taskNumber": "OTHER-TASK"})
        self.assertFalse(PendingWorkReport.objects.exists())
