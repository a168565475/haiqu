"""从管材总单 API 建立巡检凭证，不依赖统一列表在不同版本的独立原单测试。"""
from copy import copy
import uuid

from django.utils import timezone

from apps.audit.models import AuditLog
from apps.inventory.models import PublicStockBalance, PublicStockMovement
from apps.material_issues.models import OrderMaterialRequirement
from apps.outsourcing.models import TubePlanReceipt, TubePlanReceiptLine
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture


class FactoryPlanFixture(PlanApiFixture):
    def setUp(self):
        super().setUp()
        self.schedule_product.product_snapshot = {
            'product_name': '冻结管材椅', 'product_number': 'TUBE-LIST-PRODUCT',
            'item_number': 'TUBE-LIST-ITEM', 'color_name': '订单深蓝色',
        }
        self.schedule_product.save(update_fields=['product_snapshot'])

    def plan_order_payload(self, source='METAL', quantity='20'):
        context = self.plan_context(source)
        return {'is_plan': True, 'client_request_id': str(uuid.uuid4()),
            'source_revision': context['source_revision'], 'schedule_product_id': str(self.schedule_product.pk),
            'source_kind': source, 'zone_id': context['zone_id'],
            'planned_dispatch_date': str(timezone.localdate()), 'expected_return_date': str(timezone.localdate()),
            'lines': [{'component_identity': self.component, 'quantity': quantity,
                'factory_id': str(self.factory.pk), 'unit_price': '1.25'}]}

    def extra_product(self, number):
        # 每个产品只能有一份有效喷塑计划，列表多单用同任务的其他产品。
        def duplicate(original, **changes):
            row = copy(original)
            row.pk = uuid.uuid4()
            for field, value in changes.items():
                setattr(row, field, value)
            row.save(force_insert=True)
            return row

        other = copy(self)
        other.client = self.client
        other.product_line = duplicate(self.product_line, line_number=number)
        other.schedule_product = duplicate(self.schedule_product, product_line=other.product_line, line_number=number)
        for craft in self.schedule_product.crafts.all():
            duplicate(craft, schedule_product=other.schedule_product)
        other.bom = duplicate(self.bom, product_line=other.product_line, bom_number=f"TUBE-LIST-{number}")
        section = duplicate(self.metal_bom_line.section, bom=other.bom)
        other.metal_bom_line = duplicate(self.metal_bom_line, section=section, component_identity=uuid.uuid4())
        other.component = str(other.metal_bom_line.component_identity)
        return other

    def dispatched(self, source="METAL", quantity="20"):
        return self.write_plan(self.plan(source), "dispatch", self.dispatch_payload(source, quantity))

    def receipt_snapshot(self):
        return (list(PublicStockBalance.objects.order_by("pk").values("pk", "quantity", "meter_quantity")),
            list(OrderMaterialRequirement.objects.order_by("pk").values("pk", "outsourcing_issued_quantity")),
            PublicStockMovement.objects.count(), TubePlanReceipt.objects.count(),
            TubePlanReceiptLine.objects.count(), AuditLog.objects.count())
