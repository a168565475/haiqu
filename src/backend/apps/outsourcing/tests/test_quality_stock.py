from types import SimpleNamespace
from uuid import uuid4

from django.test import TestCase

from apps.core.api.exceptions import Conflict
from apps.inventory.models import PublicStockBalance, PublicStockMovement, Warehouse, WarehouseZone
from apps.inventory.tests.test_public_stock_services import PublicStockFixture


class ExternalInspectionStockTests(PublicStockFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.defective_zone = WarehouseZone.objects.create(
            warehouse=Warehouse.objects.create(warehouse_number="QC-DEF", warehouse_name="品质不良仓", warehouse_type="DEFECTIVE"),
            zone_name="隔离区",
        )
        self.receipt = SimpleNamespace(pk=uuid4(), source_id=uuid4(), source_kind="PLAN", receipt_number="QC-100")
        self.line = SimpleNamespace(pk=uuid4(), source_line_id=uuid4(), initial_defective_quantity=0)
        self.original = self.credit(100, self.semi_identity, self.semi_zone, **self.source(
            source_type="TUBE_OUTSOURCING_RETURN", source_id=self.receipt.source_id, source_line_id=self.line.source_line_id,
            production_task=self.task, product_line=self.product_line, bom_line=self.bom_line,
            snapshot={"public_identity": self.semi_identity},
        ))

    def inspect(self, defective):
        from apps.outsourcing.quality_stock import apply_quality_stock

        apply_quality_stock(receipt=self.receipt, line=self.line, defective_quantity=defective, defect_reason="外观不合格",
                            request=SimpleNamespace(employee=self.employee), target_zone_id=self.defective_zone.pk)

    def test_only_defective_delta_moves_and_accepted_stock_is_not_credited_twice(self):
        self.inspect(4)
        self.assertEqual(PublicStockBalance.objects.get(pk=self.original.balance_id).quantity, 96)
        self.assertEqual(PublicStockBalance.objects.get(zone=self.defective_zone, quality="DEFECTIVE").quantity, 4)
        self.assertEqual(PublicStockMovement.objects.filter(source_id=self.receipt.pk).count(), 2)

    def test_goods_already_issued_cannot_be_moved_to_defective_stock(self):
        self.debit(self.original.balance_id, 98)
        with self.assertRaisesMessage(Conflict, "QC-100"):
            self.inspect(4)
        self.assertEqual(PublicStockBalance.objects.get(pk=self.original.balance_id).quantity, 2)
        self.assertFalse(PublicStockMovement.objects.filter(source_id=self.receipt.pk).exists())
