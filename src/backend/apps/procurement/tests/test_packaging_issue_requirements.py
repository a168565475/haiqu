from decimal import Decimal

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.boms.models import BomSectionType

from ..external_supply import sync_external_supply
from ..models import PurchaseGroup, PurchaseGroupBomSource, PurchaseGroupLine
from ..packaging_issue_requirements import task_packaging_requirements
from . import test_packaging_requirements as fixtures


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class TaskPackagingDemandTests(APITestCase):
    setUp = fixtures.ActualPackagingTests.setUp
    make_task = fixtures.ActualPackagingTests.make_task
    make_product_line = fixtures.ActualPackagingTests.make_product_line
    make_bom = fixtures.ActualPackagingTests.make_bom
    grant_packaging = fixtures.ActualPackagingTests.grant_packaging
    prepare_group = fixtures.ActualPackagingTests.prepare_group
    change = fixtures.ActualPackagingTests.change
    confirm = fixtures.ActualPackagingTests.confirm

    def demand(self):
        specs, blockers = task_packaging_requirements(self.task.pk)
        self.assertEqual(blockers, [])
        return specs

    def add_bom_box(self, bom, per_box, *, external=False):
        section, _ = bom.sections.get_or_create(line_number=2, defaults={"section_type": BomSectionType.ACCESSORY, "title": "包材类"})
        return section.lines.create(line_number=section.lines.count() + 1, part_name="纸箱", category="包材",
            unit=self.unit.unit_name, raw_values={"units_per_box": str(per_box),
            "source_inventory_material_id": str(self.inventory_material.pk), "purchase_required": not external})

    def test_frozen_purchase_plus_uncovered_product_bom_no_double_count(self):
        old_line = self.add_bom_box(self.bom, 600)
        self.add_bom_box(self.bom, 99, external=True)
        self.prepare_group()
        old_line.raw_values = {**old_line.raw_values, "units_per_box": "1"}
        old_line.save()
        second = self.make_product_line(self.task, line_number=2, quantity=4)
        second_bom, _ = self.make_bom(second, empty=True)
        other_line = self.add_bom_box(second_bom, 10)
        self.add_bom_box(second_bom, 1, external=True)
        spec, = self.demand()
        self.assertEqual(spec["raw_material"], self.inventory_material)
        self.assertEqual(spec["quantity"], Decimal(3))
        self.assertEqual(set(spec["snapshot"]["bom_line_ids"]), {str(old_line.pk), str(other_line.pk)})
        self.assertEqual(set(spec["snapshot"]["product_line_ids"]), {str(self.product_line.pk), str(second.pk)})
        self.assertEqual(len(spec["snapshot"]["purchase_group_line_ids"]), 1)

    def test_empty_bom_manual_purchase_and_changed_spec_keep_only_retained_old_demand(self):
        self.prepare_group()
        original, = self.change("add", size="40×30×20", required_quantity=100)
        spec, = self.demand()
        self.assertEqual(spec["quantity"], 100)
        self.assertEqual(spec["snapshot"]["bom_line_ids"], [])
        self.confirm((original, 80))
        self.assertEqual(self.demand()[0]["quantity"], 100)
        self.change("adjust", size="45×30×20", line_id=original["id"], keep_quantity=3, required_quantity=12)
        requirements = {r["selected"]["attributes"]["size"]: r for r in self.demand()}
        self.assertEqual(requirements["40×30×20"]["id"], spec["id"])
        self.assertEqual(requirements["40×30×20"]["quantity"], 83)
        self.assertEqual(requirements["45×30×20"]["quantity"], 12)
        self.assertNotEqual(requirements["45×30×20"]["id"], spec["id"])

    def test_skip_preserves_issue_need_from_saved_field_or_exact_legacy_audit(self):
        self.prepare_group()
        row, = self.change("add", size="40×30×20", required_quantity=14)
        self.change("skip", line_id=row["id"])
        self.assertEqual(self.demand()[0]["quantity"], 14)
        line = PurchaseGroupLine.objects.get(pk=row["id"])
        self.assertEqual(Decimal(line.source_snapshot["packaging_required_quantity"]), 0)
        line.source_snapshot.pop("packaging_issue_required_quantity", None)
        line.save(update_fields=["source_snapshot"])
        self.assertEqual(self.demand()[0]["quantity"], 14)
        legacy = PurchaseGroupLine.objects.create(purchase_group=line.purchase_group, line_number=line.line_number + 1,
            required_quantity=25, source_unit_text=line.source_unit_text,
            source_snapshot={**line.source_snapshot, "required_quantity": "25", "packaging_required_quantity": "3"})
        AuditLog.objects.create(object_type="PURCHASE_GROUP", object_id=self.group_id, context_type="PRODUCTION_TASK",
            context_id=self.task.pk, occurred_at=timezone.now(), action="PACKAGING_REQUIREMENT_CHANGED",
            after_data={"operation": "skip", "line_id": str(legacy.pk), "previous_quantity": "25", "retained_quantity": "3"})
        spec, = self.demand()
        self.assertEqual(spec["quantity"], 39)
        recovered = {r["purchase_group_line_id"]: Decimal(r["quantity"]) for r in spec["snapshot"]["packaging_sources"]}
        self.assertEqual(recovered[str(legacy.pk)], 25)

    def test_skipped_combined_boxes_follow_partial_external_supply_and_restore(self):
        self.add_bom_box(self.bom, 100)
        second = self.make_product_line(self.task, line_number=2, quantity=1000)
        bom, _ = self.make_bom(second, empty=True)
        box = self.add_bom_box(bom, 100)
        original, = self.prepare_group()
        self.change("skip", line_id=original["id"], product_line_id=None)
        self.change("add", size="45×30×20", required_quantity=7)
        frozen = PurchaseGroupLine.objects.get(pk=original["id"])

        def assert_quantities(expected):
            frozen.refresh_from_db()
            self.assertEqual(Decimal(frozen.source_snapshot["packaging_required_quantity"]), 0)
            self.assertEqual({bool(spec["raw_material"]): spec["quantity"] for spec in self.demand()},
                             {True: expected, False: 7})
            self.assertEqual(frozen.purchase_group.lines.count(), 2)

        assert_quantities(20)
        for purchased_here, expected in ((False, 10), (True, 20)):
            box.raw_values = {**box.raw_values, "purchase_required": purchased_here}
            box.save(update_fields=["raw_values"])
            sync_external_supply(bom, [box], actor_employee=self.employee, request=None)
            assert_quantities(expected)

    def test_archived_and_superseded_groups_do_not_add_demand(self):
        self.add_bom_box(self.bom, 600)
        self.prepare_group()
        current = PurchaseGroup.objects.get(pk=self.group_id)
        frozen, = current.lines.all()
        previous = PurchaseGroup.objects.create(group_number="OLD-PACK", purchase_scope="PACKAGING",
            production_task=self.task, product_line_id_snapshot=self.product_line.pk, source_bom_id_snapshot=self.bom.pk)
        PurchaseGroupLine.objects.create(purchase_group=previous, line_number=1, source_snapshot=frozen.source_snapshot,
            required_quantity=99, source_unit_text=self.unit.unit_name)
        PurchaseGroupBomSource.objects.update_or_create(purchase_group=current, product_line_id_snapshot=self.product_line.pk,
            defaults={"previous_group": previous, "bom_id_snapshot": self.bom.pk})
        spec, = self.demand()
        self.assertEqual(spec["quantity"], 2)
        self.assertEqual(spec["snapshot"]["purchase_group_line_ids"], [str(frozen.pk)])
