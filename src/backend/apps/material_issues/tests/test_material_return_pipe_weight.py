import uuid
from decimal import Decimal

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.inventory.public_stock_services import credit_public_stock, debit_public_stock

from ..models import MaterialIssue
from ..return_services import confirm_material_return, return_candidates, return_candidates_etag
from .test_public_issue_services import PublicIssueFixture


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True)
class MaterialReturnPipeWeightTests(PublicIssueFixture, APITestCase):
    def weighted_credit(self, standard, actual):
        return credit_public_stock(identity=self.pipe_identity, zone=self.zone, quantity=2,
            source_type="TEST_RECEIPT", source_id=uuid.uuid4(), source_line_id=uuid.uuid4(),
            actor_employee=self.employee, bar_weight_kg=Decimal(standard), weight_quantity=Decimal(actual))

    def weighted_issue(self):
        debit_public_stock(balance_id=self.public_pipe.pk, quantity=10, source_type="TEST_ISSUE",
            source_id=uuid.uuid4(), source_line_id=uuid.uuid4(), actor_employee=self.employee)
        self.weighted_credit("2", "4.2")
        issue = self.confirm(self.submit(self.create("12")))
        return issue, issue.lines.get().public_stock_allocations.get().movement

    def return_one(self, issue, original):
        issues = MaterialIssue.objects.filter(pk=issue.pk)
        rows = return_candidates(issues=issues, task_id=self.task.pk)
        confirm_material_return(issues=issues, task_id=self.task.pk, actor_employee=self.reviewer,
            request_id=uuid.uuid4(), etag=return_candidates_etag(self.task.pk, rows),
            lines=[{"source_id": str(original.pk), "quantity": Decimal(1)}])
        self.public_pipe.refresh_from_db()

    def test_return_to_restocked_pool_uses_issued_standard_weight_and_original_actual_weight(self):
        issue, original = self.weighted_issue()
        self.assertEqual(Decimal(original.snapshot["bar_weight_kg"]), 2)
        self.weighted_credit("3", "6.4")
        self.return_one(issue, original)
        self.assertEqual((self.public_pipe.quantity, self.public_pipe.weight_quantity), (3, Decimal("8.5")))
        self.assertIsNone(self.public_pipe.bar_weight_kg)

    def test_historical_issue_without_standard_weight_keeps_it_unknown(self):
        issue, original = self.weighted_issue()
        del original.snapshot["bar_weight_kg"]
        original.save(update_fields=["snapshot"])
        self.weighted_credit("2", "4.2")
        self.return_one(issue, original)
        self.assertEqual((self.public_pipe.quantity, self.public_pipe.weight_quantity), (3, Decimal("6.3")))
        self.assertIsNone(self.public_pipe.bar_weight_kg)
