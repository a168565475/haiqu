"""通用委外退役后只保留基础数据夹具（生产任务、排产、BOM、外协工厂、材料库存），不含测试用例。"""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.boms.models import Bom, BomCreationMethod, BomLine, BomSection, BomSectionType, BomStatus
from apps.customers.models import CustomerAccount
from apps.inventory.models import (
    MaterialInbound, MaterialInboundLine, MaterialInboundStatus, MaterialStockBalance, MaterialStockQuality,
    Warehouse, WarehouseType, WarehouseZone,
)
from apps.inventory.stock_services import credit_confirmed_inbound_line
from apps.organizations.models import Employee, EmployeeOrganizationAssignment, OrganizationUnit
from apps.products.models import ProductInformation, RawMaterialInformation
from apps.production_scheduling.models import (
    ProductionSchedule,
    ProductionScheduleProduct,
    ProductionScheduleProductCraft,
)
from apps.production_tasks.models import (
    DeliveryMethod,
    OrderSource,
    ProductionTask,
    ProductionTaskProduct,
    ProductionTaskStatus,
)
from apps.reference_data.models import (
    Currency,
    FabricMaterial,
    ProductCategory,
    ProductColor,
    ProductItem,
    ProductionUnit,
)
from apps.workshop_config.models import Craft, CraftType, OutsourcingCode, RecordStatus

from ..models import OutsourcingFactory, OutsourcingFactoryCraft


class OutsourcingSourceBomApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="outsourcing-bom-user", is_staff=True, is_superuser=True,
        )
        self.employee = Employee.objects.create(
            user=self.user,
            employee_code="OUTSOURCING-BOM-USER",
            display_name="委外 BOM 测试员",
        )
        warehouse_department, _ = OrganizationUnit.objects.get_or_create(
            unit_code="DEPT_WAREHOUSE", defaults={"unit_name": "仓库部"},
        )
        EmployeeOrganizationAssignment.objects.create(
            employee=self.employee, organization_unit=warehouse_department,
            effective_from=timezone.now() - timedelta(days=1),
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

        currency, _ = Currency.objects.get_or_create(
            code="CNY",
            defaults={"numeric_code": "156", "chinese_name": "人民币"},
        )
        category = ProductCategory.objects.create(category_name="委外 BOM 测试成品", item_type="FINISHED")
        unit = ProductionUnit.objects.create(unit_code="OBM-SET", unit_name="委外测试套")
        self.processing_unit = ProductionUnit.objects.create(unit_code="OBM-PC", unit_name="委外测试片")
        item = ProductItem.objects.create(item_number="OBM-ITEM", category=category)
        product = ProductInformation.objects.create(
            product_number="OBM-PRODUCT-001",
            product_code="OBM-CODE-001",
            category=category,
            product_name="委外测试椅",
            specification="600×500",
            unit=unit,
            product_item=item,
            scale="REGULAR",
        )
        color = ProductColor.objects.create(
            color_card="OBM", color_code="001", color_name="卡其色",
        )
        customer = CustomerAccount.objects.create(
            account_code="OBM-CUSTOMER", account_name="委外 BOM 测试客户", primary_country_code="CN",
        )
        today = timezone.localdate()
        task = ProductionTask.objects.create(
            task_number="HT-OBM-001",
            contract_number="OBM-CONTRACT-001",
            order_source=OrderSource.NEW,
            order_number="OBM-ORDER-001",
            customer_account=customer,
            order_date=today,
            delivery_date=today + timedelta(days=30),
            salesperson=self.employee,
            currency=currency,
            includes_tax=True,
            order_tolerance_percent=Decimal("0"),
            is_repeat_order=False,
            preproduction_sample_required=False,
            delivery_method=DeliveryMethod.SINGLE,
            status=ProductionTaskStatus.READY,
            planned_start_date=today + timedelta(days=3),
            planned_end_date=today + timedelta(days=20),
            created_by_employee=self.employee,
        )
        self.product_line = ProductionTaskProduct.objects.create(
            production_task=task,
            line_number=1,
            product=product,
            product_number_snapshot=product.product_number,
            product_code_snapshot=product.product_code,
            item_number_snapshot=item.item_number,
            product_name_snapshot=product.product_name,
            specification_snapshot=product.specification,
            product_color=color,
            color_card_snapshot=color.color_card,
            color_name_snapshot=color.color_name,
            color_code_snapshot=color.color_code,
            quantity=100,
            unit=unit,
            currency=currency,
            unit_price=Decimal("10"),
            total_amount=Decimal("1000"),
            exchange_rate=Decimal("1"),
        )
        schedule = ProductionSchedule.objects.create(
            schedule_number="PC-OBM-001",
            production_task=task,
            source_snapshot={},
            source_revision_hash="a" * 64,
            client_request_id=uuid.uuid4(),
            request_payload_hash="b" * 64,
            created_by_employee=self.employee,
            updated_by_employee=self.employee,
        )
        self.schedule_product = ProductionScheduleProduct.objects.create(
            schedule=schedule,
            product_line=self.product_line,
            line_number=1,
            planned_quantity=80,
            source_quantity_snapshot=100,
            unit=unit,
            unit_name_snapshot=unit.unit_name,
            material_inbound_date=today + timedelta(days=1),
            metal_return_date=today + timedelta(days=5),
            sewing_return_date=today + timedelta(days=8),
            finished_inbound_date=today + timedelta(days=12),
            product_snapshot={
                "product_number": product.product_number,
                "item_number": item.item_number,
                "product_name": product.product_name,
                "specification": product.specification,
                "color_name": color.color_name,
            },
            source_revision_hash="c" * 64,
        )
        self.sewing = self.create_craft("委外测试车缝", OutsourcingCode.SEWING)
        self.screen_printing = self.create_craft("委外测试丝印", OutsourcingCode.SCREEN_PRINTING)
        self.spray = self.create_craft("委外测试喷塑", OutsourcingCode.POWDER_COATING)
        for craft in (self.sewing, self.screen_printing, self.spray):
            ProductionScheduleProductCraft.objects.create(
                schedule_product=self.schedule_product,
                craft=craft,
                craft_type_snapshot=CraftType.EXTERNAL,
                craft_name_snapshot=craft.name,
            )
        self.bom = Bom.objects.create(
            bom_number="BOM-OBM-002",
            production_task=task,
            product_line=self.product_line,
            version_number=2,
            creation_method=BomCreationMethod.BLANK,
            product_number_snapshot=product.product_number,
            product_code_snapshot=product.product_code,
            product_name_snapshot=product.product_name,
            specification_snapshot=product.specification,
            order_quantity=100,
            source_quantity=100,
            created_by_employee=self.employee,
            updated_by_employee=self.employee,
        )
        self.cutting = self.create_line(
            "裁剪明细", BomSectionType.FABRIC, "椅面裁片", "600×500",
            self.processing_unit.unit_name, "2", "200",
        )
        self.fabric = self.create_line("面料类", BomSectionType.FABRIC, "牛津布", "600D", "米", "1.5", "150")
        self.auxiliary = self.create_line("辅料类", BomSectionType.FABRIC, "包边带", "25mm", "米", "2", "200")
        self.profile = self.create_line("管材类", BomSectionType.PROFILE, "前脚管", "φ25×1.2", "支", "4", "400")
        self.profile.material = "铁"
        self.profile.branch_count = "25"
        self.profile.save(update_fields=["material", "branch_count"])
        self.hardware = self.create_line("五金件", BomSectionType.ACCESSORY, "铆钉", "M6", "个", "8", "800")
        self.hardware.total_consumption = ""
        self.hardware.save(update_fields=["total_consumption"])

    def create_craft(self, name, outsourcing_code):
        return Craft.objects.create(
            craft_type=CraftType.EXTERNAL,
            name=name,
            outsourcing_code=outsourcing_code,
            status=RecordStatus.ACTIVE,
            created_by_employee=self.employee,
            updated_by_employee=self.employee,
        )

    def create_line(self, title, section_type, name, specification, unit, unit_consumption, total):
        section = BomSection.objects.create(
            bom=self.bom,
            line_number=BomSection.objects.filter(bom=self.bom).count() + 1,
            section_type=section_type,
            title=title,
        )
        return BomLine.objects.create(
            section=section,
            line_number=1,
            part_name=name,
            specification=specification,
            unit=unit,
            unit_consumption=unit_consumption,
            total_consumption=total,
            raw_values={
                "cutting_category": "委外布面" if title == "裁剪明细" else "",
                "cutting_color": "卡其色" if title == "裁剪明细" else "",
                "tube_coating_color": "哑黑" if title == "管材类" else "",
                "hardware_material_number": "HW-001" if title == "五金件" else "",
            },
        )


class OutsourcingOrderWriteApiTests(OutsourcingSourceBomApiTests):
    def setUp(self):
        super().setUp()
        self.factory = OutsourcingFactory.objects.create(
            factory_number="JG-ORDER-TEST",
            name="委外测试加工厂",
            processing_type="车缝加工",
            contact_name="测试联系人",
            contact_phone="13800000000",
            address="测试地址",
            created_by_employee=self.employee,
            updated_by_employee=self.employee,
        )
        OutsourcingFactoryCraft.objects.create(
            factory=self.factory,
            craft=self.sewing,
            craft_name_snapshot=self.sewing.name,
        )
        OutsourcingFactoryCraft.objects.create(
            factory=self.factory,
            craft=self.screen_printing,
            craft_name_snapshot=self.screen_printing.name,
        )
        OutsourcingFactoryCraft.objects.create(
            factory=self.factory,
            craft=self.spray,
            craft_name_snapshot=self.spray.name,
        )
        ProductionUnit.objects.get_or_create(
            unit_name="支",
            defaults={"unit_code": "OBM-TUBE"},
        )


class OutsourcingWarehouseFlowApiTests(OutsourcingOrderWriteApiTests):
    def setUp(self):
        super().setUp()
        material_category, _ = ProductCategory.objects.get_or_create(
            category_name="面料",
            defaults={"item_type": "MATERIAL"},
        )
        self.material_unit, _ = ProductionUnit.objects.get_or_create(
            unit_name="米",
            defaults={"unit_code": "OUT-M"},
        )
        self.raw_material = RawMaterialInformation.objects.create(
            item_type="MATERIAL",
            category=material_category,
            material_name="委外测试面料",
            specification="600D",
            unit=self.material_unit,
            material="牛津布",
            warehouse_number="OUT-MAT-WH",
            warehouse_name="委外材料仓",
        )
        self.fabric_material = FabricMaterial.objects.create(
            material_name="委外测试映射面料",
            inventory_raw_material=self.raw_material,
        )
        self.fabric.raw_values = {"source_fabric_material_id": str(self.fabric_material.pk)}
        self.fabric.save(update_fields=["raw_values", "updated_at"])
        self.bom.status = BomStatus.VERIFIED
        self.bom.save(update_fields=["status", "updated_at"])
        material_warehouse = Warehouse.objects.create(
            warehouse_number="OUTMAT",
            warehouse_name="委外材料仓",
            warehouse_type=WarehouseType.MATERIAL,
            status=RecordStatus.ACTIVE,
        )
        material_zone = WarehouseZone.objects.create(
            warehouse=material_warehouse,
            zone_name="材料一区",
            status=RecordStatus.ACTIVE,
        )
        self.material_balance = MaterialStockBalance.objects.create(
            raw_material=self.raw_material,
            zone=material_zone,
            unit=self.material_unit,
            quality=MaterialStockQuality.AVAILABLE,
            quantity=Decimal("0"),
        )
        self.material_inbound = MaterialInbound.objects.create(
            inbound_number="RK-OUT-001",
            status=MaterialInboundStatus.CONFIRMED,
            received_by_employee=self.employee,
            quality_confirmed_by_employee=self.employee,
            quality_confirmed_at=timezone.now(),
        )
        self.material_inbound_line = MaterialInboundLine.objects.create(
            inbound=self.material_inbound,
            raw_material_information=self.raw_material,
            zone=material_zone,
            received_quantity=Decimal("200"),
            return_quantity=Decimal("0"),
            accepted_quantity=Decimal("200"),
            purchase_order_number_snapshot="MANUAL-OUT-001",
            production_task_number_snapshot=self.product_line.production_task.task_number,
            sales_order_number_snapshot="",
            supplier_number_snapshot="",
            supplier_name_snapshot="",
            bom_number_snapshot=self.bom.bom_number,
            product_name_snapshot=self.product_line.product_name_snapshot,
            section_type_snapshot="FABRIC",
            section_title_snapshot="面料类",
            category_snapshot="面料",
            material_snapshot="牛津布",
            part_name_snapshot="委外测试面料",
            specification_snapshot="600D",
            raw_material_snapshot="牛津布",
            source_unit_text_snapshot=self.material_unit.unit_name,
            purchased_quantity_snapshot=Decimal("200"),
        )
        self.material_balance = credit_confirmed_inbound_line(
            line=self.material_inbound_line,
            actor_employee=self.employee,
        ).balance
        semi_warehouse = Warehouse.objects.create(
            warehouse_number="OUTSEMI",
            warehouse_name="委外半成品仓",
            warehouse_type=WarehouseType.SEMI_FINISHED,
            status=RecordStatus.ACTIVE,
        )
        self.semi_zone = WarehouseZone.objects.create(
            warehouse=semi_warehouse,
            zone_name="回厂一区",
            status=RecordStatus.ACTIVE,
        )
        defective_warehouse = Warehouse.objects.create(
            warehouse_number="OUTDEF",
            warehouse_name="委外不良品仓",
            warehouse_type=WarehouseType.DEFECTIVE,
            status=RecordStatus.ACTIVE,
        )
        self.defective_zone = WarehouseZone.objects.create(
            warehouse=defective_warehouse,
            zone_name="不良一区",
            status=RecordStatus.ACTIVE,
        )
