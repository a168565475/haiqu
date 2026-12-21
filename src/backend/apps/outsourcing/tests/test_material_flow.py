"""通用委外退役后只保留管材原料批次夹具，供金工、管材外发等测试复用。"""
from decimal import Decimal

from apps.boms.material_flow_calculations import pipe_plan
from apps.inventory.models import MaterialInboundLine
from apps.inventory.stock_services import credit_confirmed_inbound_line
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import ProductCategory, ProductionUnit
from . import test_outsourcing_source_bom_api as fixtures


class MaterialFlowFixture:
    def setUp(self):
        self.f = fixtures.OutsourcingWarehouseFlowApiTests()
        self.f.setUp()
        self.client = self.f.client
        f = self.f
        ProductionUnit.objects.get_or_create(unit_name="套", defaults={"unit_code": "S6-SET"})
        root_unit, _ = ProductionUnit.objects.get_or_create(unit_name="根", defaults={"unit_code": "S6-BAR"})
        category, _ = ProductCategory.objects.get_or_create(category_name="管材", defaults={"item_type": "MATERIAL"})
        self.raw_pipe = RawMaterialInformation.objects.create(item_type="MATERIAL", category=category,
            material_name="S6 前脚管原料", specification="25", material="铁", unit=root_unit)
        f.cutting.fabric_source_line = f.fabric
        f.cutting.fabric_meters_per_set = Decimal("1.5")
        f.cutting.cutting_pieces_per_set = 2
        f.cutting.cutting_sets_per_product = 1
        f.cutting.save()
        plan = pipe_plan(cutting_length_mm=500, pieces_per_product=4, pieces_per_bar=6, order_quantity=100,
                         calculation_version=2)
        f.profile.cutting_length_mm = 500
        f.profile.pieces_per_product = 4
        f.profile.pieces_per_bar = 6
        f.profile.raw_bar_length_m = plan["raw_bar_length_m"]
        f.profile.suggested_bar_count = plan["suggested_bar_count"]
        f.profile.suggested_purchase_meters = plan["suggested_purchase_meters"]
        f.profile.raw_values = {"source_inventory_material_id": str(self.raw_pipe.pk)}
        f.profile.save()
        self.pipe_batch = MaterialInboundLine.objects.create(inbound=f.material_inbound, raw_material_information=self.raw_pipe,
            zone=f.material_balance.zone, measurement_kind="PIPE", raw_bar_length_m="3.05", received_bar_count=100,
            accepted_bar_count=100, return_bar_count=0, received_quantity=305, accepted_quantity=305, return_quantity=0,
            source_unit_text_snapshot="米", purchased_quantity_snapshot=305)
        self.pipe_balance = credit_confirmed_inbound_line(line=self.pipe_batch, actor_employee=f.employee).balance


