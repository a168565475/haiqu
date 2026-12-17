from decimal import Decimal

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.boms.models import BomSectionType, BomStatus
from apps.procurement.models import PurchaseGroup, PurchaseOrderLine
from apps.procurement.tests import test_catalog_pipe_weight_flow as pipe_fixture
from apps.procurement.tests import test_packaging_requirements as packaging_fixture
from apps.procurement.tests.test_multi_product_purchase import MultiProductPurchaseFixture

from ..direct_receipt_sources import line_key_for_snapshot, task_section_choices, task_sources


class DirectReceiptSourceTests(MultiProductPurchaseFixture, APITestCase):
    def test_same_screws_merge_before_procurement_and_match_the_later_purchase_line(self):
        self.add_fabrics([("红", "R1"), ("红", "R2")])
        rows = task_sources(self.task, None)
        self.assertFalse(PurchaseGroup.objects.filter(production_task=self.task).exists())
        screw, = [row for row in rows if row["receiving_section"] == "HARDWARE"]
        self.assertEqual(Decimal(screw["required_quantity"]), 2000)
        self.assertCountEqual(
            [(part["bom_line_id"], Decimal(part["required_quantity"])) for part in screw["source_contributions"]],
            [(str(self.red_screw.pk), 1600), (str(self.blue_screw.pk), 400)],
        )
        fabrics = [row for row in rows if row["receiving_section"] == "FABRIC"]
        self.assertCountEqual([row["material_selection_snapshot"]["color_code"] for row in fabrics], ["R1", "R2"])
        self.assertEqual(len({row["line_key"] for row in rows}), 3)
        self.create_group()
        batch = self.batch("1500")
        ordered = PurchaseOrderLine.objects.values().get(purchase_order_id=batch["id"])
        self.assertEqual(line_key_for_snapshot(ordered), screw["line_key"])
        self.assertEqual(task_sources(self.task, {"HARDWARE"}), [screw])

    def test_latest_version_only_and_external_supply_is_excluded(self):
        self.make_bom(self.red, version=2, status=BomStatus.PENDING_CONFIRMATION)
        screw, = task_sources(self.task, None)
        self.assertEqual(Decimal(screw["required_quantity"]), 400)
        self.blue_bom.order_quantity += 1
        self.blue_bom.save(update_fields=["order_quantity"])
        self.assertEqual(task_sources(self.task, None), [])
        self.blue_bom.order_quantity = self.blue.quantity
        self.blue_bom.save(update_fields=["order_quantity"])
        self.blue_screw.raw_values["purchase_required"] = False
        self.blue_screw.save(update_fields=["raw_values"])
        self.assertEqual(task_sources(self.task, None), [])
        self.assertEqual(task_section_choices([self.task], None), {})

    def test_scope_and_batch_lookup_include_legacy_titles_but_not_cutting_parts(self):
        for number, title in enumerate(("塑料件类", "辅料类", "包材类", "裁剪明细"), 2):
            section = self.red_bom.sections.create(
                line_number=number, title=title,
                section_type=BomSectionType.FABRIC if title in ("辅料类", "裁剪明细") else BomSectionType.ACCESSORY,
            )
            section.lines.create(
                line_number=1, part_name=title, category="面料" if title == "裁剪明细" else title, unit="PCS",
                total_purchase_quantity="31", budget_quantity="31",
                raw_values={"source_inventory_material_id": str(self.inventory_material.pk), "units_per_box": "4"},
            )
        other = self.make_task("SECOND")
        self.make_bom(self.make_product_line(other), section_type=BomSectionType.ACCESSORY, budget_quantity="8")
        with self.assertNumQueries(1):
            choices = task_section_choices([self.task, other], {"HARDWARE", "PLASTIC", "FABRIC"})
        self.assertEqual(choices, {self.task.pk: {"HARDWARE", "PLASTIC"}, other.pk: {"HARDWARE"}})
        sections = {"HARDWARE", "PLASTIC", "AUXILIARY", "PACKAGING"}
        self.assertEqual(task_section_choices([self.task], None), {self.task.pk: sections})
        self.assertCountEqual([row["receiving_section"] for row in task_sources(self.task, None)], sections)
        self.assertEqual(task_sources(self.task, set()), [])
        self.assertEqual(task_section_choices([self.task], {"TUBE"}), {})


class DirectTubeReceiptSourceTests(APITestCase):
    make_task = pipe_fixture.CatalogPipeWeightFlowTests.make_task
    make_product_line = pipe_fixture.CatalogPipeWeightFlowTests.make_product_line
    make_bom = pipe_fixture.CatalogPipeWeightFlowTests.make_bom
    setUp = pipe_fixture.CatalogPipeWeightFlowTests.setUp

    def test_pipe_measurements_keep_the_same_key_after_decimal_round_trip(self):
        self.assertEqual(task_section_choices([self.task], None), {self.task.pk: {"TUBE"}})
        tube, = task_sources(self.task, {"TUBE"})
        self.assertEqual((tube["suggested_bar_count"], Decimal(tube["required_quantity"])), (4, 10))
        ordered = {**tube, "raw_bar_length_m": Decimal("3.050"), "raw_bar_weight_kg": Decimal("2.5")}
        self.assertEqual(line_key_for_snapshot(ordered), tube["line_key"])


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class DirectPackagingReceiptSourceTests(APITestCase):
    make_task = packaging_fixture.ActualPackagingTests.make_task
    make_product_line = packaging_fixture.ActualPackagingTests.make_product_line
    make_bom = packaging_fixture.ActualPackagingTests.make_bom
    grant_packaging = packaging_fixture.ActualPackagingTests.grant_packaging
    setUp = packaging_fixture.ActualPackagingTests.setUp
    prepare_group = packaging_fixture.ActualPackagingTests.prepare_group
    change = packaging_fixture.ActualPackagingTests.change

    def test_adjusted_and_skipped_packaging_does_not_restore_original_bom_quantity(self):
        section = self.bom.sections.create(line_number=2, title="包材类", section_type=BomSectionType.ACCESSORY)
        section.lines.create(
            line_number=1, part_name="原纸箱", category="包材", unit=self.unit.unit_name,
            raw_values={"source_inventory_material_id": str(self.inventory_material.pk), "units_per_box": "10"},
        )
        original, = self.prepare_group()
        self.change("adjust", size="45×30×20", line_id=original["id"], keep_quantity=20, required_quantity=80)
        rows = task_sources(self.task, {"PACKAGING"})
        self.assertEqual({row["part_name_snapshot"]: Decimal(row["required_quantity"]) for row in rows},
                         {"原纸箱": 20, self.catalog.name: 80})
        added, = [row for row in rows if row.get("packaging_origin") == "MANUAL"]
        self.assertEqual(added["packaging_product_ids"], [str(self.product_line.pk)])
        self.change("skip", line_id=original["id"])
        self.assertEqual(task_sources(self.task, None), [added])
        self.change("skip", line_id=added["purchase_group_line_id"])
        self.assertEqual(task_section_choices([self.task], None), {})
        self.assertEqual(task_sources(self.task, None), [])
