from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.boms.models import BomLine
from apps.inventory.models import InternalSemiFinishedReceipt
from apps.inventory.tests.test_internal_receipt_sewing import SewingFixture
from apps.inventory.tests.test_tube_d1_receipts import D1Fixture
from apps.material_issues.public_semi_requirements import public_semi_requirement_rows
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.reference_data.models import ProductCategory, ProductionUnit
from apps.workshop_config.models import Craft, Workshop
from ..training_input_readiness import INPUT_STOCK_REMARK, prepare_training_issue_materials


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True)
class TrainingInputReadinessTests(D1Fixture, APITestCase):
    def setUp(self):
        super().setUp()
        ProductCategory.objects.get_or_create(category_name="面料", item_type="MATERIAL")
        SewingFixture.prepare_sewing(self)
        ProductionUnit.objects.get_or_create(unit_name="片", defaults={"unit_code": "TRAINING_PIECE"})
        part = BomLine.objects.create(section=self.parts[0].section, line_number=3, component_kind="SEWN_PART",
                                      part_name="椅面", unit="片", parts_per_product=1)
        for line in self.parts:
            line.component_kind, line.parent_part, line.unit, line.pieces_per_part = "CUT_PIECE", part, "片", 2
            line.cutting_pieces_per_set = line.cutting_sets_per_product = None
            line.fabric_meters_per_piece = line.fabric_meters_per_set = None
            line.save()
        zone = self.make_zone("TRAINING-CUT", "SEMI_FINISHED")
        zone.warehouse.warehouse_name = "裁剪布面仓"
        zone.warehouse.save(update_fields=["warehouse_name"])
        workshop, _ = Workshop.objects.get_or_create(name="车缝车间")
        for category in ("CUTTING", "SEWING", "ASSEMBLY"):
            craft = Craft.objects.create(name="练习" + category, craft_type="INTERNAL",
                                         plan_category=category, workshop=workshop)
            ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product,
                craft=craft, craft_type_snapshot="INTERNAL", craft_name_snapshot=craft.name, plan_category=category)
        # 只替代 Django 测试库所没有的训练库标记与座席名单，库存仍从原单真实提交、确认。
        self.enterContext(patch("apps.workshop_reporting.training_input_readiness.resolve_training_actors",
            return_value={key: {"employeeId": self.employee.pk} for key in ("director", "warehouse")}))

    def check_upstream_stock(self, category, kind, upstream, amount):
        seat = {"workshop": category, "taskNumber": self.task.task_number, "database": connection.settings_dict["NAME"]}
        self.assertTrue(prepare_training_issue_materials(seat))
        self.assertFalse(prepare_training_issue_materials(seat))
        receipt = InternalSemiFinishedReceipt.objects.get(remark=INPUT_STOCK_REMARK)
        self.assertEqual((receipt.status, receipt.plan_category), ("CONFIRMED", upstream))
        self.assertFalse(receipt.lines.filter(stock_movement__isnull=True).exists())
        rows, _ = public_semi_requirement_rows(self.task.pk, self.product_line.pk, plan_category=category)
        matching = [row for row in rows if row["component_kind"] == kind]
        self.assertEqual(len(matching), 2 if category == "SEWING" else 1)
        self.assertTrue(all(Decimal(row["max_issue_quantity"]) == amount for row in matching))

    def test_sewing_has_cut_pieces_from_cutting(self):
        self.check_upstream_stock("SEWING", "CUT_PIECE", "CUTTING", 2)

    def test_assembly_has_sewn_parts_from_sewing(self):
        self.check_upstream_stock("ASSEMBLY", "SEWN_PART", "SEWING", 1)
