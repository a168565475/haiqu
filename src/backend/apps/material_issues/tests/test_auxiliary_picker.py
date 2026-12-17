from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from ..selectors import selectable_task_materials


class AuxiliaryPickerTests(SimpleTestCase):
    def setUp(self):
        self.task = Mock()
        self.task.products.exclude.return_value.exists.return_value = False
        self.row = {
            "line_type": "RAW", "section_code": "AUXILIARY", "requirement_id": "tape",
            "conversion_snapshot": {"public_identity": {"identity_key": "black", "unit_id": "m"}},
            "required_quantity": "10", "internal_issued_quantity": "6", "outsourcing_issued_quantity": "1",
            "pending_issue_quantity": "0", "available_stock": "50", "max_issue_quantity": "50",
        }

    def choose(self, *rows, shared="0", original=None):
        with patch("apps.material_issues.selectors._shared_auxiliary_dispatches",
                   return_value={("black", "m"): Decimal(shared)}):
            return selectable_task_materials(self.task, {"product"}, rows, original)

    def test_actual_completion_hides_only_matching_auxiliary(self):
        blue = dict(self.row, conversion_snapshot={"public_identity": {"identity_key": "blue", "unit_id": "m"}},
                    requirement_id="blue")
        screw = dict(self.row, section_code="HARDWARE", requirement_id="screw", internal_issued_quantity="10")
        part = dict(self.row, line_type="SEMI", requirement_id="part")
        self.assertEqual(self.choose(self.row, blue, screw, part, shared="3"), [blue, screw, part])
        self.assertEqual(self.choose(dict(self.row, internal_issued_quantity="10")), [])

    def test_out_of_stock_or_pending_alone_does_not_mean_issued(self):
        row = dict(self.row, pending_issue_quantity="3", available_stock="0", max_issue_quantity="0")
        self.assertEqual(self.choose(row), [row])

    def test_net_dispatch_after_reversal_leaves_outstanding_quantity(self):
        row, = self.choose(self.row, shared="2.75")
        self.assertEqual(row["outsourcing_issued_quantity"], "3.75")
        self.assertEqual(row["product_order_remaining"], "0.25")
        self.assertEqual(row["order_remaining"], "0.25")
        self.assertEqual(row["max_issue_quantity"], "50")

    def test_existing_issue_retains_its_line_when_demand_is_met(self):
        original = SimpleNamespace(assembly_batch={"lines": [{"id": "tape"}]})
        row, = self.choose(self.row, shared="3", original=original)
        self.assertEqual(row["order_remaining"], "0")

    def test_shared_dispatch_cannot_be_assigned_to_one_visible_product(self):
        self.task.products.exclude.return_value.exists.return_value = True
        self.assertEqual(self.choose(self.row, shared="3"), [self.row])
