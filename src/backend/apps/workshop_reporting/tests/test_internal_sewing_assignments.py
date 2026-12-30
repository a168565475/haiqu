from uuid import uuid4

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomLine, BomSection
from apps.outsourcing.models import OutsourcingFactory, TubeOutsourcingLine, TubeOutsourcingOrder
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.reference_data.models import ProductionUnit
from apps.workshop_config.models import Craft, Operation, Workshop
from apps.workshop_config.tests.factories import production_employee
from . import test_workshop_reporting_api as reporting_fixture


class InternalSewingAssignmentTests(APITestCase):
    api = "/api/v1/workshop-reporting/"

    def setUp(self):
        reporting_fixture.WorkshopReportingApiTests.setUp(self)
        self.sewing_shop, _ = Workshop.objects.get_or_create(name="车缝车间")
        self.internal = Craft.objects.create(name="本厂车缝", craft_type="INTERNAL", plan_category="SEWING", workshop=self.sewing_shop)
        self.external = Craft.objects.create(name="委外车缝", craft_type="EXTERNAL", outsourcing_code="SEWING")
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=self.internal,
            craft_type_snapshot="INTERNAL", craft_name_snapshot=self.internal.name, plan_category="SEWING")
        unit, _ = ProductionUnit.objects.get_or_create(unit_name="套", catalog_owner=None, defaults={"unit_code": "WG-SET"})
        self.sew = Operation.objects.create(operation_number="WGA-SEW", product_name="布套", name="缝边",
            craft=self.internal, reporting_unit=unit)
        section = BomSection.objects.create(bom=self.bom, line_number=2, section_type="FABRIC", title="裁剪明细")
        self.parts = [BomLine.objects.create(section=section, line_number=i, part_name=name,
            component_kind="SEWN_PART", parts_per_product=1, unit="套") for i, name in enumerate(("坐垫", "靠背"), start=1)]

    def add_external_craft(self):
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=self.external,
            craft_type_snapshot="EXTERNAL", craft_name_snapshot=self.external.name)

    def outsource(self, *parts):
        order = TubeOutsourcingOrder.objects.create(order_number="WGA-OUT", schedule_product=self.schedule_product,
            product_line=self.product_line, bom=self.bom, craft=self.external, source_kind="CUTTING", is_plan=True,
            planned_dispatch_date=timezone.localdate(), expected_return_date=timezone.localdate(),
            client_request_id=uuid4(), created_by_employee=self.employee, updated_by_employee=self.employee,
            source_snapshot={"part_flow": True, "sewing_inputs": True,
                "sewing_part_assignments": {"internal": [], "has_external": True}})
        factory = OutsourcingFactory.objects.create(factory_number="WGA-OUT", name="外面的车缝厂", processing_type="车缝",
            created_by_employee=self.employee, updated_by_employee=self.employee)
        for part in parts:
            TubeOutsourcingLine.objects.create(order=order, bom_line=part, component_identity=part.component_identity,
                factory=factory, quantity=100, unit_price=1)
        return order

    def scheme_payload(self):
        return {"product_line_id": str(self.product_line.pk), "schedule_product_id": str(self.schedule_product.pk),
            "workshop_id": str(self.sewing_shop.pk), "craft_ids": [str(self.internal.pk)], "operation_product_name": "布套",
            "lines": [{"craft_id": str(self.internal.pk), "operation_id": str(self.sew.pk),
                "bom_line_id": str(part.pk), "display_name": part.part_name, "counting_mode": "SET",
                "declared_price": "2", "status": "ACTIVE"} for part in self.parts]}

    def test_sewing_can_price_before_any_outsourcing_order(self):
        self.add_external_craft()
        context = self.client.get(self.api + "context/", {"schedule_product_id": self.schedule_product.pk})
        self.assertIn(str(self.internal.pk), {row["id"] for row in context.data["data"]["crafts"]})
        plans = self.client.get(reverse("production-schedule-item-list"),
                                {"category": "SEWING", "schedule_product_id": self.schedule_product.pk})
        self.assertEqual(len(plans.data["data"]), 1)
        response = self.client.post(self.api + "wage-schemes/", self.scheme_payload(), format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_outsourced_part_leaves_the_sewing_choices(self):
        self.add_external_craft()
        self.outsource(self.parts[1])
        context = self.client.get(self.api + "context/", {"schedule_product_id": self.schedule_product.pk})
        names = [row["name"] for row in context.data["data"]["bom_items"] if row["component_kind"] == "SEWN_PART"]
        self.assertEqual(names, ["坐垫"])
        payload = self.scheme_payload()
        response = self.client.post(self.api + "wage-schemes/", payload, format="json")
        self.assertEqual(response.status_code, 409, response.data)
        self.assertIn("“靠背”已经开了外发单", str(response.data))
        payload["lines"] = payload["lines"][:1]
        self.assertEqual(self.client.post(self.api + "wage-schemes/", payload, format="json").status_code, 201)

    def test_voided_part_does_not_block_the_draft_after_it_is_outsourced(self):
        self.add_external_craft()
        payload = self.scheme_payload()
        payload["lines"][1]["status"] = "VOID"
        created = self.client.post(self.api + "wage-schemes/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.outsource(self.parts[1])
        scheme = created.data["data"]
        submitted = self.client.post(f"{self.api}wage-schemes/{scheme['id']}/submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)

    def test_cutting_is_priced_by_part_even_when_the_sewing_is_outsourced(self):
        from apps.outsourcing.sewing_assignments import taken_sewing_parts
        cutting = Craft.objects.create(name="裁剪", craft_type="INTERNAL", plan_category="CUTTING", workshop=self.sewing_shop)
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=cutting,
            craft_type_snapshot="INTERNAL", craft_name_snapshot=cutting.name, plan_category="CUTTING")
        whole = Operation.objects.create(operation_number="WGA-CUT", product_name="布套", name="整套",
            craft=cutting, reporting_unit=self.sew.reporting_unit)
        self.parts[0].parts_per_product = 2
        self.parts[0].save(update_fields=["parts_per_product"])
        self.add_external_craft()
        self.outsource(self.parts[1])
        for scope in ({}, {"task_scope": "1"}):
            context = self.client.get(self.api + "context/", {
                "schedule_product_id": self.schedule_product.pk, "craft_id": cutting.pk, **scope}).data["data"]
            self.assertEqual({row["name"] for row in context["bom_items"] if row["component_kind"] == "SEWN_PART"}, {"坐垫", "靠背"})
        payload = {**self.scheme_payload(), "craft_ids": [str(cutting.pk)], "task_scope": True,
                   "task_member_ids": [str(self.schedule_product.pk)]}
        for line in payload["lines"]:
            line.update(craft_id=str(cutting.pk), operation_id=str(whole.pk))
        created = self.client.post(self.api + "wage-schemes/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        lines = created.data["data"]["lines"]
        self.assertEqual([(line["display_name"], line["counting_mode"], float(line["required_quantity"])) for line in lines],
                         [("坐垫", "SET", 200.0), ("靠背", "SET", 100.0)])
        sent = self.client.post(f"{self.api}wage-schemes/{created.data['data']['id']}/submit/", {}, format="json",
                                HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(sent.status_code, 200, sent.data)
        # 裁布不算车缝动手，坐垫照样可以外发
        self.assertNotIn(str(self.parts[0].component_identity), taken_sewing_parts([self.product_line.pk])[self.product_line.pk])

    def test_external_only_hides_sewing_and_rejects_new_wages(self):
        self.add_external_craft()
        self.outsource(*self.parts)
        context = self.client.get(self.api + "context/", {"schedule_product_id": self.schedule_product.pk})
        self.assertEqual(context.status_code, 200, context.data)
        crafts = {row["id"] for row in context.data["data"]["crafts"]}
        self.assertNotIn(str(self.internal.pk), crafts)
        self.assertIn(str(self.craft.pk), crafts)
        plans = self.client.get(reverse("production-schedule-item-list"),
                                {"category": "SEWING", "schedule_product_id": self.schedule_product.pk})
        self.assertEqual(plans.status_code, 200, plans.data)
        self.assertEqual(plans.data["data"], [])
        mobile = self.client.get(reverse("workshop-mobile-plan", args=[self.schedule_product.pk]),
                                 {"workshop_id": self.sewing_shop.pk, "plan_category": "SEWING"})
        self.assertEqual(mobile.status_code, 404, mobile.data)
        form = self.client.get(self.api + "wage-schemes/mobile-form/",
                               {"schedule_product_id": self.schedule_product.pk, "craft_id": self.internal.pk})
        self.assertEqual(form.status_code, 404, form.data)
        response = self.client.post(self.api + "wage-schemes/", self.scheme_payload(), format="json")
        self.assertEqual(response.status_code, 400, response.data)

    def test_same_sewn_part_name_with_different_pieces_has_separate_wage_basis(self):
        from apps.workshop_reporting.services import bom_options_for_product_line
        from apps.workshop_reporting.task_wages import _work_signature

        self.parts[1].part_name = self.parts[0].part_name
        self.parts[1].save(update_fields=["part_name"])
        for index, part in enumerate(self.parts, start=3):
            piece = BomLine.objects.create(section=part.section, line_number=index, component_kind="CUT_PIECE",
                parent_part=part, part_name="面片", unit="片", specification="50×40", pieces_per_part=1)

        def sewing_jobs():
            return {_work_signature(row) for row in bom_options_for_product_line(self.product_line.pk)
                    if row["component_kind"] == "SEWN_PART"}

        self.assertEqual(len(sewing_jobs()), 1)
        piece.pieces_per_part = 2
        piece.save(update_fields=["pieces_per_part"])
        self.assertEqual(len(sewing_jobs()), 2)

    def test_mixed_assignment_filters_previously_approved_scheme_and_preserves_wage(self):
        scheme = reporting_fixture.WorkshopReportingApiTests.create_approved_scheme(self).data["data"]
        self.add_external_craft()
        self.outsource(self.parts[1])
        query = {"product_line_id": self.product_line.pk, "schedule_product_id": self.schedule_product.pk,
                 "workshop_id": self.sewing_shop.pk, "craft_id": self.internal.pk, "production_date": timezone.localdate()}
        context = self.client.get(self.api + "work-reports/price-context/", query)
        self.assertEqual(context.status_code, 200, context.data)
        self.assertEqual([line["bom_component_identity"] for line in context.data["data"]["lines"]],
                         [str(self.parts[0].component_identity)])
        worker = production_employee(workshop=self.sewing_shop, position="车缝", name="车缝员工")
        ids = {line["bom_component_identity"]: line["id"] for line in scheme["lines"]}
        for part, expected in [(self.parts[1], 400), (self.parts[0], 201)]:
            body = {"schedule_product_id": str(self.schedule_product.pk), "production_date": str(timezone.localdate()),
                    "client_request_id": str(uuid4()), "scheme_id": scheme["id"], "scheme_revision": scheme["revision"],
                    "lines": [{"scheme_line_id": ids[str(part.component_identity)], "workshop_employee_id": str(worker.pk), "quantity": "3"}]}
            report = self.client.post(self.api + "work-reports/", body, format="json")
            self.assertEqual(report.status_code, expected, report.data)
        self.assertEqual(report.data["data"]["total_amount"], "6.00")
