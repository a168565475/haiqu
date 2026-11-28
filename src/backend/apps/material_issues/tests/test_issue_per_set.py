from decimal import Decimal
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomLine, BomSection
from apps.inventory.public_stock_identity import build_semi_finished_identity
from apps.inventory.public_stock_services import credit_public_stock
from apps.inventory.stock_services import credit_material_stock
from apps.outsourcing.tests.test_part_flow_plan_api import PartFlowPlanFixture
from apps.products.models import RawMaterialInformation
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.reference_data.models import ProductCategory, ProductionUnit
from apps.workshop_config.models import Craft, Workshop
from apps.workshop_config.tests.factories import production_employee
from ..requirements import issue_set_usage
from .test_stock_limited_issue import PublicStockFixture


class IssueSetUsageTests(SimpleTestCase):
    def test_sum_net_consumption_and_leave_missing_usage_for_manual_entry(self):
        unit = ProductionUnit(unit_name="米", unit_code="M")
        section = BomSection(section_type="FABRIC", title="辅料类")
        first = BomLine(section=section, unit="米", unit_consumption="0.25", total_consumption="999")
        second = BomLine(section=section, unit="M", purchase_consumption="0.125")
        self.assertEqual(issue_set_usage([first, second], unit), {"quantity_per_set": "0.375"})
        first.unit_consumption = "0.123456"
        self.assertEqual(issue_set_usage([first], unit), {"quantity_per_set": "0.123456"})
        second.purchase_consumption = ""
        self.assertEqual(issue_set_usage([first, second], unit), {"quantity_per_set": None})
        first.unit = "个"
        self.assertEqual(issue_set_usage([first], unit), {"quantity_per_set": None})

    def test_packaging_keeps_each_box_capacity_for_whole_box_rounding(self):
        unit = ProductionUnit(unit_name="个", unit_code="PCS")
        section = BomSection(section_type="ACCESSORY", title="包材类")
        lines = [BomLine(section=section, unit="个", raw_values={"units_per_box": size},
                         unit_consumption="999") for size in ("3", "1.2")]
        self.assertEqual(issue_set_usage(lines, unit), {
            "quantity_per_set": "0", "packaging_sets_per_unit": ["3", "1.2"],
        })

    def test_cut_piece_rate_includes_both_parts_per_product_and_pieces_per_part(self):
        section = BomSection(section_type="FABRIC", title="裁剪明细")
        part = BomLine(section=section, component_kind="SEWN_PART", parts_per_product=2, unit="个")
        piece = BomLine(section=section, component_kind="CUT_PIECE", parent_part=part, pieces_per_part=3, unit="片")
        unit = ProductionUnit(unit_name="片", unit_code="PIECE")
        self.assertEqual(issue_set_usage([piece], unit, semi=True), {"quantity_per_set": "6"})
        part.parts_per_product = None
        self.assertEqual(issue_set_usage([piece], unit, semi=True), {"quantity_per_set": None})


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True)
class IssueSetCandidateApiTests(PublicStockFixture, APITestCase):
    def test_assembly_raw_and_semi_use_net_pieces_per_product(self):
        response = self.client.get("/api/v1/material-issues/requirements/", {
            "production_task_id": self.task.pk, "product_line_id": self.product_line.pk,
            "workshop_id": self.assembly.pk, "plan_category": "ASSEMBLY",
        })
        self.assertEqual(response.status_code, 200, response.data)
        rows = [row for row in response.data["data"]["items"] if row["unit"] == "支"]
        self.assertEqual({row["line_type"] for row in rows}, {"RAW", "SEMI"})
        for row in rows:
            self.assertEqual(Decimal(row["quantity_per_set"]), self.bom_line.pieces_per_product)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
                   PUBLIC_STOCK_ISSUES_ENABLED=True, MODULE_ACCESS_ENABLED=False,
                   SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class SewingSetCandidateApiTests(PartFlowPlanFixture, APITestCase):
    def test_assigned_cut_piece_supports_stock_and_direct_issue_with_accessory(self):
        workshop = Workshop.objects.get(name="车缝车间")
        craft, _ = Craft.objects.get_or_create(plan_category="SEWING", defaults={
            "name": "本厂车缝", "workshop": workshop, "craft_type": "INTERNAL"})
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=craft,
            craft_type_snapshot="INTERNAL", craft_name_snapshot=craft.name, plan_category="SEWING")
        recipient = production_employee(workshop=workshop, position="领料员", name="车缝领料人")
        self.part.parts_per_product = 2
        self.part.save(update_fields=["parts_per_product"])
        piece = self.parts[0]
        piece.pieces_per_part = 3
        piece.save(update_fields=["pieces_per_part"])
        self.factory.name = "本厂"
        self.factory.save(update_fields=["name"])
        today = str(timezone.localdate())
        plan = {"schedule_product_id": str(self.schedule_product.pk), "craft_id": str(self.external_sewing.pk),
                "source_kind": "CUTTING", "is_plan": True}
        plan_url = "/api/v1/tube-outsourcing-orders/"
        context = self.client.get(plan_url + "source-context/", {**plan, "is_plan": "true"})
        self.assertEqual(context.status_code, 200, context.data)
        assigned = self.client.post(plan_url, {**plan, "source_revision": context.data["data"]["source_revision"],
            "client_request_id": str(uuid4()), "planned_dispatch_date": today, "expected_return_date": today,
            "lines": [{"component_identity": str(self.part.component_identity), "factory_id": str(self.factory.pk),
                       "quantity": str(self.product_line.quantity * 2), "unit_price": "2"}]}, format="json")
        self.assertEqual(assigned.status_code, 201, assigned.data)
        self.assertEqual(assigned.data["data"]["internal_sewing_parts"][0]["component_identity"], str(self.part.component_identity))

        identity = build_semi_finished_identity(bom_line=piece, completed_craft=self.cut_craft, unit=self.piece_unit)
        credit_public_stock(identity=identity, zone=self.semi_zone, quantity=30, source_type="TEST_SET_PIECES",
                            source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.employee)
        category, _ = ProductCategory.objects.get_or_create(category_name="辅料", item_type="MATERIAL")
        cotton = self.cotton.fabric_source_line
        padding = RawMaterialInformation.objects.create(material_number="SET-PADDING", material_name=cotton.part_name,
            item_type="MATERIAL", unit=self.meter, category=category)
        cotton.raw_values = {**cotton.raw_values, "source_inventory_material_id": str(padding.pk)}
        cotton.unit_consumption = "0.25"
        cotton.save(update_fields=["raw_values", "unit_consumption"])
        zipper = RawMaterialInformation.objects.create(material_number="SET-ZIP", material_name="车缝拉链",
            item_type="MATERIAL", unit=self.part_unit, category=category)
        BomLine.objects.create(section=cotton.section, line_number=2, part_name=zipper.material_name,
            unit="个", unit_consumption="2", raw_values={"source_inventory_material_id": str(zipper.pk)})
        credit_material_stock(raw_material=zipper, unit=self.part_unit, zone=self.raw_zone, quantity=12,
                              source_type="TEST_SET_ZIPPER", source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.employee)

        url = "/api/v1/material-issues/"
        scope = {"plan_category": "SEWING", "production_task_id": str(self.task.pk),
                 "product_line_id": str(self.product_line.pk), "workshop_id": str(workshop.pk)}
        response = self.client.get(url + "requirements/", scope)
        self.assertEqual(response.status_code, 200, response.data)
        rows = response.data["data"]["items"]
        cut = next(row for row in rows if row.get("conversion_snapshot", {}).get("component_identity") == str(piece.component_identity))
        auxiliary = next(row for row in rows if row["stock_item_id"] == str(zipper.pk))
        self.assertEqual(Decimal(cut["quantity_per_set"]), 6)
        self.assertEqual(Decimal(cut["max_issue_quantity"]), 30)
        self.assertGreaterEqual(Decimal(cut["direct_available_quantity"]), 18)
        self.assertEqual(Decimal(auxiliary["quantity_per_set"]), 2)
        for source, requested in (("CUTTING_DIRECT", 18), ("STOCK", 17)):
            with self.subTest(source=source):
                created = self.client.post(url, {**scope, "client_request_id": str(uuid4()),
                    "schedule_product_id": str(self.schedule_product.pk), "issue_at": timezone.now().isoformat(),
                    "recipient_workshop_employee_id": str(recipient.pk), "reference_set_count": 3,
                    "lines": [{"requirement_id": cut["requirement_id"], "source_kind": source, "requested_quantity": str(requested)},
                              {"requirement_id": auxiliary["requirement_id"], "requested_quantity": "6"}]}, format="json")
                self.assertEqual(created.status_code, 201, created.data)
                self.assertEqual(created.data["data"]["reference_set_count"], 3)
                lines = created.data["data"]["lines"]
                self.assertEqual([(row["line_type"], Decimal(row["requested_quantity"])) for row in lines],
                                 [("SEMI", requested), ("RAW", 6)])
                self.assertEqual(lines[0]["source_kind"], source)
                submitted = self.client.post(f'{url}{created.data["data"]["id"]}/submit/', {}, format="json",
                                             HTTP_IF_MATCH=created["ETag"])
                self.assertEqual(submitted.status_code, 200, submitted.data)
                self.assertEqual(submitted.data["data"]["status"], "PENDING_REVIEW")
