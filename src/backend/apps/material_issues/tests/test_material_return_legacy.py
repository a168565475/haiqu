import uuid
from decimal import Decimal

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.inventory.models import MaterialStockBalance, MaterialStockMovement, SemiFinishedStockBalance, SemiFinishedStockMovement, Warehouse, WarehouseZone
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft, Workshop
from apps.workshop_config.tests.factories import production_employee

from ..models import MaterialIssue
from ..return_services import confirm_material_return, return_candidates, return_candidates_etag
from .test_stock_limited_issue import OrdinaryStockFixture


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=False, PUBLIC_STOCK_ISSUES_ENABLED=False,
                   ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class LegacyMaterialReturnTests(ScopedActorMixin, OrdinaryStockFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.scoped_actor()
        self.grant("material_issues.view_materialissue", "MODULE")
        self.grant("material_issues.review_materialissue", "MODULE")
        self.warehouse_employee = self.scope_employee
        self.client.force_authenticate(self.user)

    def issue_with_warehouse_review(self, quantity, **kwargs):
        issue = self.create_api(quantity, **kwargs)
        self.action_api(issue, "submit")
        self.client.force_authenticate(self.warehouse_employee.user)
        self.action_api(issue, "confirm-issue", {"request_id": str(uuid.uuid4())})
        self.client.force_authenticate(self.user)
        return issue

    def test_same_item_from_two_zones_returns_only_to_selected_zone(self):
        first = self.ordinary_balance()
        zone = WarehouseZone.objects.create(warehouse=self.warehouse, zone_name="二楼")
        second = MaterialStockBalance.objects.create(raw_material=self.raw_material, unit=self.raw_material.unit,
            zone=zone, quality="AVAILABLE", quantity=10)
        issue = self.issue_with_warehouse_review(610)
        issues = MaterialIssue.objects.filter(pk=issue.pk)
        rows = return_candidates(issues=issues, task_id=self.task.pk)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["issue_line_id"] for r in rows}, {str(issue.lines.get().pk)})
        source = next(r for r in rows if r["zone_name"] == "二楼")
        document = confirm_material_return(issues=issues, task_id=self.task.pk, actor_employee=self.warehouse_employee,
            request_id=uuid.uuid4(), etag=return_candidates_etag(self.task.pk, rows),
            lines=[{"source_id": source["source_id"], "quantity": Decimal(7)}])
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.quantity, second.quantity), (0, 7))
        self.assertEqual(MaterialStockMovement.objects.get(source_id=document.pk).balance_id, second.pk)

    def test_mixed_return_restores_original_raw_weight_and_semi_balance(self):
        raw = self.ordinary_balance()
        raw.weight_quantity = Decimal("17.5000")
        raw.save(update_fields=["weight_quantity"])
        first = self.issue_with_warehouse_review(600)
        craft = Craft.objects.create(craft_type="EXTERNAL", name="退料测试喷塑", outsourcing_code="POWDER_COATING",
            created_by_employee=self.employee, updated_by_employee=self.employee)
        warehouse = Warehouse.objects.create(warehouse_number="TL-SEMI", warehouse_name="退料测试半成品仓",
                                             warehouse_type="SEMI_FINISHED")
        zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name="喷塑区")
        semi = SemiFinishedStockBalance.objects.create(production_task=self.task, product_line=self.product_line,
            bom_line=self.bom_line, completed_craft=craft, color_snapshot="哑黑", unit=self.product_line.unit,
            zone=zone, quality="AVAILABLE", quantity=8)
        self.assembly = Workshop.objects.get(name="装配车间")
        self.assembly_recipient = production_employee(workshop=self.assembly, position="领料员", name="退料测试装配领料员")
        assembly_craft, _ = Craft.objects.get_or_create(plan_category="ASSEMBLY", defaults={
            "name": "退料测试装配", "craft_type": "INTERNAL", "workshop": self.assembly})
        ProductionScheduleProductCraft.objects.get_or_create(schedule_product=self.schedule_product, craft=assembly_craft,
            defaults={"craft_type_snapshot": "INTERNAL", "craft_name_snapshot": assembly_craft.name, "plan_category": "ASSEMBLY"})
        second = self.issue_with_warehouse_review(8, semi=True, row={"requirement_id": str(semi.pk)})
        issues = MaterialIssue.objects.filter(pk__in=[first.pk, second.pk])
        rows = return_candidates(issues=issues, task_id=self.task.pk)
        selected = {r["source_kind"]: r for r in rows}
        self.assertEqual(set(selected), {"MATERIAL", "SEMI"})
        self.assertEqual(selected["SEMI"]["zone_name"], zone.zone_name)
        self.assertEqual(selected["SEMI"]["processing_status"], craft.name)
        document = confirm_material_return(issues=issues, task_id=self.task.pk, actor_employee=self.warehouse_employee,
            request_id=uuid.uuid4(), etag=return_candidates_etag(self.task.pk, rows), lines=[
                {"source_id": selected["MATERIAL"]["source_id"], "quantity": Decimal(200)},
                {"source_id": selected["SEMI"]["source_id"], "quantity": Decimal(3)},
            ])
        raw.refresh_from_db()
        semi.refresh_from_db()
        self.assertEqual((raw.quantity, raw.weight_quantity, semi.quantity), (200, Decimal("5.8333"), 3))
        self.assertEqual(MaterialStockMovement.objects.get(source_id=document.pk).balance_id, raw.pk)
        self.assertEqual(SemiFinishedStockMovement.objects.get(source_id=document.pk).balance_id, semi.pk)
        self.assertEqual(document.lines.count(), 2)

        rows = return_candidates(issues=issues, task_id=self.task.pk)
        candidate = next(r for r in rows if r["source_kind"] == "MATERIAL")
        confirm_material_return(issues=issues, task_id=self.task.pk, actor_employee=self.warehouse_employee,
            request_id=uuid.uuid4(), etag=return_candidates_etag(self.task.pk, rows),
            lines=[{"source_id": candidate["source_id"], "quantity": Decimal(candidate["available_quantity"])}])
        raw.refresh_from_db()
        self.assertEqual((raw.quantity, raw.weight_quantity), (600, Decimal("17.5000")))
        self.assertEqual(first.lines.get().requirement.internal_issued_quantity, 0)
