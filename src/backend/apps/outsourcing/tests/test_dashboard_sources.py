from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory, APITestCase

from apps.boms.models import Bom, BomLine, BomSection
from apps.production_tasks.dashboard import source_context
from apps.production_tasks.tests.test_dashboard_api import DashboardFixture

from ..api.unified_views import UnifiedOutsourcingOrderViewSet
from ..models import OutsourcingFactory, TubeOutsourcingLine, TubeOutsourcingOrder
from ..unified_selectors import unified_order_candidates, unified_order_sources


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False,
                   ACCESS_RESOURCE_SCOPES_ENABLED=False, TUBE_OUTSOURCING_ENABLED=True)
class DashboardUnifiedSourcesTests(DashboardFixture, APITestCase):
    """通用委外与金工旧外发退役后，统一外发来源只剩管材外发单。"""

    def setUp(self):
        super().setUp()
        self.grant("outsourcing.view_outsourcingorder", "material_issues.view_metalprocessingsource")
        task = self.task("SOURCE", offset=1)
        schedule = self.schedule(task)
        plan = schedule.products.get()
        craft = plan.crafts.get().craft
        product = plan.product_line
        factory = OutsourcingFactory.objects.create(
            factory_number="DASH-FACTORY", name="看板测试加工厂", processing_type="喷塑",
            contact_name="测试联系人", contact_phone="test", address="测试地址",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        bom = Bom.objects.create(
            bom_number="DASH-BOM", production_task=task, product_line=product, creation_method="BLANK",
            status="VERIFIED", order_quantity=100, confirmed_at=timezone.now(), confirmed_by_employee=self.employee,
        )
        section = BomSection.objects.create(bom=bom, line_number=1, section_type="PROFILE", title="型材")
        bom_line = BomLine.objects.create(
            section=section, line_number=1, part_name="前脚管", cutting_length_mm=500, pieces_per_product=2,
            pieces_per_bar=10, raw_bar_length_m=6, suggested_bar_count=20, suggested_purchase_meters=120,
        )
        self.tube = TubeOutsourcingOrder.objects.create(
            is_plan=True, order_number="DASH-TUBE", schedule_product=plan, product_line=product, bom=bom, craft=craft,
            source_kind="METAL", planned_dispatch_date=self.today, expected_return_date=self.today,
            client_request_id=uuid4(), request_payload_hash="test", source_revision_hash="test",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        TubeOutsourcingLine.objects.create(
            order=self.tube, bom_line=bom_line, component_identity=bom_line.component_identity,
            factory=factory, quantity=5, snapshot={"factory_name": factory.name, "order_required": "5"},
        )

    def request(self, user=None):
        request = Request(APIRequestFactory().get("/api/v1/unified-outsourcing-orders/"))
        request.user = user or self.user
        request.employee = self.employee
        return request

    def test_extracted_queries_only_return_tube_orders(self):
        request = self.request()
        with source_context(request, UnifiedOutsourcingOrderViewSet):
            tubes = unified_order_sources(request, {})
            self.assertEqual(set(tubes.values_list("pk", flat=True)), {self.tube.pk})
            expected = {(row["id"], row["record_type"]) for row in unified_order_candidates(request, {})}
            self.assertEqual(expected, {(self.tube.pk, "TUBE")})
        self.tube.status = "PROCESSING"
        self.tube.save(update_fields=["status"])
        response = self.client.get("/api/v1/production-dashboard/", {"days": 3})
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data["data"]["sections"]["outsourcing"]["data"]
        self.assertEqual(data["pending_count"], 1)
        self.assertTrue(data["items"][0]["href"].endswith(f"/workshop/outsourcing/tube/{self.tube.pk}"))

    def test_metal_only_reader_no_longer_sees_retired_metal_sources(self):
        self.user.user_permissions.set([Permission.objects.get(
            content_type__app_label="material_issues", codename="view_metalprocessingsource",
        )])
        user = get_user_model().objects.get(pk=self.user.pk)
        request = self.request(user)
        with source_context(request, UnifiedOutsourcingOrderViewSet):
            self.assertFalse(unified_order_sources(request, {}).exists())
