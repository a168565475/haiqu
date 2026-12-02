from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.http import Http404
from rest_framework.test import APITestCase

from apps.core.api.exceptions import Conflict
from apps.organizations.models import Employee
from ..models import WageScheme
from ..training_auto_approvals import complete_approval
from . import test_workshop_reporting_api as fixtures


class TrainingApprovalTests(APITestCase):
    scheme_payload = fixtures.WorkshopReportingApiTests.scheme_payload

    def setUp(self):
        fixtures.WorkshopReportingApiTests.setUp(self)
        self.employee.workshop = self.workshop
        self.employee.save(update_fields=["workshop"])
        user = get_user_model().objects.create_superuser(username="practice-approver", password="test")
        self.approver = Employee.objects.create(user=user, employee_code="PRACTICE-APPROVER", display_name="练习厂长")
        self.seat = {"database": connection.settings_dict["NAME"], "taskNumber": self.task.task_number, "workshop": "METAL"}
        # Django 的测试库没有练习库归属标记，业务单据、审批与审计仍使用真实实现。
        self.enterContext(patch("apps.workshop_reporting.training_auto_approvals.resolve_training_actors", return_value={
            "director": {"employeeId": self.employee.pk}, "approver": {"employeeId": self.approver.pk},
        }))
        self.created = self.client.post("/api/v1/workshop-reporting/wage-schemes/", self.scheme_payload(), format="json")
        self.assertEqual(self.created.status_code, 201, self.created.data)
        self.scheme = WageScheme.objects.get(pk=self.created.data["data"]["id"])

    def test_submitted_scheme_approved_once_and_only_for_its_own_seat(self):
        with self.assertRaises(Conflict):
            complete_approval(self.seat, "wage", self.scheme.pk)
        submitted = self.client.post(f"/api/v1/workshop-reporting/wage-schemes/{self.scheme.pk}/submit/",
            {}, format="json", HTTP_IF_MATCH=self.created["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        for invalid in ({"taskNumber": "OTHER"}, {"database": "OTHER"}, {"workshop": "ASSEMBLY"}):
            with self.subTest(invalid=invalid), self.assertRaises(Http404):
                complete_approval({**self.seat, **invalid}, "wage", self.scheme.pk)
        complete_approval(self.seat, "wage")
        complete_approval(self.seat, "wage", self.scheme.pk)
        self.scheme.refresh_from_db()
        self.assertEqual(self.scheme.status, "APPROVED")
        self.assertEqual(self.scheme.approved_by_employee_id, self.approver.pk)
        self.assertEqual(self.scheme.events.filter(action="APPROVED").count(), 1)
