from decimal import Decimal

from rest_framework import serializers
from django.utils import timezone
from apps.boms.api.serializers import BomCatalogSelectionSerializer
from ..bom_inventory_sections import RAW_SECTIONS, SEMI_SECTIONS, SECTIONS_BY_STOCK_KIND
from ..pipe_receipt_basis import is_root_receipt
from ..purchase_receiving_sections import RECEIVING_SELECTIONS


from ..models import (
    FinishedGoodsOutbound,
    FinishedGoodsOutboundLine,
    FinishedGoodsReceipt,
    MaterialInbound,
    MaterialInboundLine,
    MaterialInboundStatus,
    PURCHASE_INBOUND_SECTION_NAMES,
    PURCHASE_RECEIVING_SECTION_NAMES,
    RecordStatus,
    Warehouse,
    WarehouseLocation,
    WarehouseType,
    WarehouseZone,
)


class MaterialInventorySectionQuerySerializer(serializers.Serializer):
    stock_kind = serializers.ChoiceField(
        choices=["RAW", "SEMI"], default="RAW", error_messages={"invalid_choice": "请选择原材料或半成品。"},
    )
    bom_section = serializers.ChoiceField(choices=list(dict.fromkeys([*RAW_SECTIONS, *SEMI_SECTIONS])), required=False)

    def validate(self, attrs):
        section = attrs.get("bom_section")
        if section and section not in SECTIONS_BY_STOCK_KIND[attrs["stock_kind"]]:
            raise serializers.ValidationError({"bom_section": "请选择当前库存性质下的 BOM 分区。"})
        return attrs


class WarehouseSerializer(serializers.ModelSerializer):
    warehouse_type_display = serializers.CharField(source="get_warehouse_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    zone_count = serializers.IntegerField(read_only=True, default=0)
    location_count = serializers.IntegerField(read_only=True, default=0)
    capacity_box_slots_total = serializers.IntegerField(read_only=True, allow_null=True)
    occupied_box_slots = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Warehouse
        fields = [
            "id", "warehouse_number", "warehouse_name", "warehouse_type", "warehouse_type_display",
            "address", "status", "status_display", "responsible_person_name", "contact_phone",
            "zone_count", "location_count", "capacity_box_slots_total", "occupied_box_slots",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"warehouse_number": {"required": False}}

    def validate_warehouse_number(self, value):
        return value.strip().upper()

    def validate_warehouse_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("请输入仓库名称。")
        return value


class WarehouseZoneSerializer(serializers.ModelSerializer):
    warehouse_number = serializers.CharField(source="warehouse.warehouse_number", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.warehouse_name", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    location_count = serializers.IntegerField(read_only=True, default=0)
    capacity_box_slots_total = serializers.IntegerField(read_only=True, allow_null=True)
    occupied_box_slots = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = WarehouseZone
        fields = [
            "id", "warehouse", "warehouse_number", "warehouse_name", "zone_name", "status", "status_display",
            "location_count", "capacity_box_slots_total", "occupied_box_slots", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_zone_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("请输入库区名称。")
        return value


class WarehouseLocationSerializer(serializers.ModelSerializer):
    warehouse_id = serializers.UUIDField(source="zone.warehouse_id", read_only=True)
    warehouse_number = serializers.CharField(source="zone.warehouse.warehouse_number", read_only=True)
    warehouse_name = serializers.CharField(source="zone.warehouse.warehouse_name", read_only=True)
    zone_name = serializers.CharField(source="zone.zone_name", read_only=True)
    warehouse_type = serializers.CharField(source="zone.warehouse.warehouse_type", read_only=True)
    warehouse_type_display = serializers.CharField(source="zone.warehouse.get_warehouse_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    unique_key = serializers.CharField(read_only=True)
    occupied_box_slots = serializers.IntegerField(read_only=True, default=0)
    remaining_box_slots = serializers.SerializerMethodField()

    class Meta:
        model = WarehouseLocation
        fields = [
            "id", "zone", "warehouse_id", "warehouse_number", "warehouse_name", "zone_name", "location_number",
            "capacity_box_slots", "unique_key", "warehouse_type", "warehouse_type_display", "status", "status_display",
            "occupied_box_slots", "remaining_box_slots", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_location_number(self, value):
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("请输入库位号。")
        if value == "-":
            raise serializers.ValidationError("“-”只代表库区记录，不能作为实际库位号。")
        return value

    def get_remaining_box_slots(self, instance) -> int | None:
        if instance.capacity_box_slots is None:
            return None
        return max(instance.capacity_box_slots - int(instance.occupied_box_slots or 0), 0)


class FinishedGoodsInventoryScopeSerializer(serializers.Serializer):
    exclude_sample = serializers.BooleanField(default=False)
    production_task_id = serializers.UUIDField(required=False, allow_null=True)


class FinishedGoodsInventoryQuery(FinishedGoodsInventoryScopeSerializer):
    page_by = serializers.ChoiceField(choices=['product', 'task'], default='product',
                                      help_text='task 按任务分页，命中任一款返回当前仓、库区内的可见库存。')
    warehouse_id = serializers.UUIDField(required=False)
    zone_id = serializers.UUIDField(required=False)
    q = serializers.CharField(required=False, allow_blank=True)
    category = serializers.CharField(required=False, allow_blank=True)
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, default=20)


class FinishedStockBatchQuery(serializers.Serializer):
    receipt_ids = serializers.CharField(required=False, allow_blank=True, help_text='原库存链接，多个入库单 ID 用逗号分隔。')
    production_task_id = serializers.UUIDField(required=False, help_text='按任务读取已确认且仍有库存的非样品批次。')
    warehouse_id = serializers.UUIDField(required=False)
    zone_id = serializers.UUIDField(required=False)

    def validate(self, data):
        if data.get('receipt_ids') and data.get('production_task_id'):
            raise serializers.ValidationError('请按任务或按原入库批次查询。')
        if not data.get('production_task_id') and ('warehouse_id' in data or 'zone_id' in data):
            raise serializers.ValidationError('按库区查看任务库存时须指定生产任务单。')
        return data


class FinishedGoodsReceiptSerializer(serializers.ModelSerializer):
    material_snapshot = serializers.SerializerMethodField()

    def get_material_snapshot(self, instance) -> str:
        return instance.material_snapshot or (instance.production_task_product.material_snapshot if instance.production_task_product_id else "")

    source_type_display = serializers.CharField(source="get_source_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    supplier_name = serializers.CharField(source="supplier.supplier_name", allow_null=True, read_only=True)
    unit_code = serializers.CharField(source="unit.unit_code", read_only=True)
    unit_name = serializers.CharField(source="unit.unit_name", read_only=True)
    warehouse_id = serializers.UUIDField(source="location.zone.warehouse_id", allow_null=True, read_only=True)
    warehouse_number = serializers.CharField(source="location.zone.warehouse.warehouse_number", allow_null=True, read_only=True)
    warehouse_name = serializers.CharField(source="location.zone.warehouse.warehouse_name", allow_null=True, read_only=True)
    zone_id = serializers.UUIDField(source="location.zone_id", allow_null=True, read_only=True)
    zone_name = serializers.CharField(source="location.zone.zone_name", allow_null=True, read_only=True)
    location_number = serializers.CharField(source="location.location_number", allow_null=True, read_only=True)
    received_by_name = serializers.CharField(source="received_by_employee.display_name", read_only=True)
    submitted_by_name = serializers.CharField(source="submitted_by_employee.display_name", allow_null=True, read_only=True)
    confirmed_by_name = serializers.CharField(source="confirmed_by_employee.display_name", allow_null=True, read_only=True)

    class Meta:
        model = FinishedGoodsReceipt
        fields = [
            "id", "receipt_number", "production_task_product_id", "source_type", "source_type_display", "status", "status_display",
            "source_document_number", "task_number_snapshot", "order_number_snapshot",
            "category_snapshot", "product_number_snapshot", "product_code_snapshot", "product_name_snapshot",
            "item_number_snapshot", "specification_snapshot", "material_snapshot", "actual_color", "supplier_id", "supplier_name",
            "unit_id", "unit_code", "unit_name", "warehouse_id", "warehouse_number", "warehouse_name", "zone_id",
            "zone_name", "location_id", "location_number", "received_quantity", "remaining_quantity",
            "quantity_per_box", "box_count", "tail_quantity", "occupied_box_slots", "remaining_box_slots", "remark",
            "received_by_name", "received_at", "submitted_by_name", "submitted_at", "confirmed_by_name", "confirmed_at", "created_at", "updated_at",
        ]
        read_only_fields = fields


class FinishedGoodsOutboundLineInputSerializer(serializers.Serializer):
    receipt_id = serializers.UUIDField()
    expected_remaining_quantity = serializers.IntegerField(min_value=1)
    outbound_quantity = serializers.IntegerField(min_value=1)
    quantity_per_box = serializers.IntegerField(min_value=1)


class FinishedGoodsOutboundInputSerializer(serializers.Serializer):
    client_request_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    receiver_name = serializers.CharField(max_length=150, required=False, allow_blank=True, trim_whitespace=True, default="")
    used_for_order_number = serializers.CharField(max_length=100, required=False, allow_blank=True, trim_whitespace=True, default="")
    remark = serializers.CharField(max_length=3000, required=False, allow_blank=True, trim_whitespace=True, default="")
    responsible_employee_id = serializers.UUIDField()
    shipment_date = serializers.DateField()
    loading_fee = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, default=0)
    other_fee = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, default=0)
    loading_images = serializers.ListField(child=serializers.FileField(), required=False, max_length=20, write_only=True)
    items = FinishedGoodsOutboundLineInputSerializer(many=True, allow_empty=False, max_length=100)

    def validate_items(self, items):
        ids = [item["receipt_id"] for item in items]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("同一入库批次不能重复出库。")
        return items

    def validate(self, data):
        if "attachment_ids" in self.initial_data:
            raise serializers.ValidationError({"loading_images": "请直接上传本次出库的装卸图片。"})
        return data


class FinishedGoodsOutboundLineSerializer(serializers.ModelSerializer):
    production_task_product_id = serializers.UUIDField(source="receipt.production_task_product_id", allow_null=True, read_only=True)
    zone_name = serializers.CharField(source="receipt.location.zone.zone_name", read_only=True)
    receipt_number = serializers.CharField(source="receipt.receipt_number", read_only=True)
    task_number_snapshot = serializers.CharField(source="receipt.task_number_snapshot", read_only=True)
    product_code_snapshot = serializers.CharField(source="receipt.product_code_snapshot", read_only=True)
    product_number_snapshot = serializers.CharField(source="receipt.product_number_snapshot", read_only=True)
    product_name_snapshot = serializers.CharField(source="receipt.product_name_snapshot", read_only=True)
    item_number_snapshot = serializers.CharField(source="receipt.item_number_snapshot", read_only=True)
    specification_snapshot = serializers.CharField(source="receipt.specification_snapshot", read_only=True)
    actual_color = serializers.CharField(source="receipt.actual_color", read_only=True)
    material_snapshot = serializers.CharField(source="receipt.material_snapshot", read_only=True)
    unit_code = serializers.CharField(source="receipt.unit.unit_code", read_only=True)
    unit_name = serializers.CharField(source="receipt.unit.unit_name", read_only=True)
    order_quantity = serializers.IntegerField(source="receipt.production_task_product.quantity", read_only=True, allow_null=True)
    received_quantity = serializers.IntegerField(source="receipt.received_quantity", read_only=True)
    warehouse_id = serializers.UUIDField(source="receipt.location.zone.warehouse_id", read_only=True)
    warehouse_name = serializers.CharField(source="receipt.location.zone.warehouse.warehouse_name", read_only=True)
    location_number = serializers.CharField(source="receipt.location.location_number", read_only=True)

    class Meta:
        model = FinishedGoodsOutboundLine
        fields = [
            "id", "receipt_id", "receipt_number", "task_number_snapshot", "product_code_snapshot", "product_number_snapshot", "product_name_snapshot",
            "item_number_snapshot", "specification_snapshot", "actual_color", "material_snapshot", "unit_code", "unit_name", "warehouse_name", "location_number",
            "production_task_product_id", "zone_name", "order_quantity", "received_quantity", "warehouse_id",
            "outbound_quantity", "quantity_per_box", "box_count",
            "tail_quantity", "before_quantity", "after_quantity",
        ]
        read_only_fields = fields


class FinishedGoodsOutboundSerializer(serializers.ModelSerializer):
    outbound_by_name = serializers.CharField(source="outbound_by_employee.display_name", read_only=True)
    responsible_employee_name = serializers.CharField(source="responsible_employee.display_name", read_only=True, allow_null=True)
    lines = FinishedGoodsOutboundLineSerializer(many=True, read_only=True)
    attachments = serializers.SerializerMethodField()
    loading_images = serializers.SerializerMethodField()

    def get_attachments(self, instance) -> list[dict]:
        return [{"id": str(item.business_file_id), "name": item.business_file.original_name,
                 "url": f"/api/v1/finished-goods-inventory/outbounds/{instance.pk}/attachments/{item.business_file_id}/",
                 "content_type": item.business_file.content_type, "size_bytes": item.business_file.size_bytes,
                 "scan_status": item.business_file.scan_status} for item in instance.attachments.all()]

    def get_loading_images(self, instance) -> list[dict]:
        return self.get_attachments(instance)

    class Meta:
        model = FinishedGoodsOutbound
        fields = [
            "id", "outbound_number", "receiver_name", "used_for_order_number", "remark", "responsible_employee_id",
            "responsible_name_snapshot", "responsible_employee_name", "shipment_date", "loading_fee", "other_fee",
            "outbound_by_name", "outbound_at", "lines", "attachments", "loading_images",
        ]
        read_only_fields = fields


class FinishedGoodsOutboundResponseSerializer(serializers.Serializer):
    data = FinishedGoodsOutboundSerializer()


class FinishedGoodsOutboundListDataSerializer(serializers.Serializer):
    items = FinishedGoodsOutboundSerializer(many=True)
    total = serializers.IntegerField()


class FinishedGoodsOutboundListResponseSerializer(serializers.Serializer):
    data = FinishedGoodsOutboundListDataSerializer()


class MaterialInboundLineInputSerializer(serializers.Serializer):
    purchase_order_line_id = serializers.UUIDField()
    received_piece_count = serializers.IntegerField(min_value=1, max_value=99999999999999, required=False)
    received_bar_count = serializers.IntegerField(min_value=1, max_value=99999999999999, required=False)
    raw_bar_length_m = serializers.DecimalField(max_digits=19, decimal_places=3, min_value=Decimal('0.01'), required=False)
    received_weight_kg = serializers.DecimalField(max_digits=22, decimal_places=4, min_value=Decimal('0.0001'), required=False)
    zone_id = serializers.UUIDField()
    location_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    expected_remaining_quantity = serializers.DecimalField(
        max_digits=18,
        decimal_places=4,
        min_value=Decimal("0"),
    )
    received_quantity = serializers.DecimalField(
        required=False,
        max_digits=18,
        decimal_places=4,
        min_value=Decimal("0.0001"),
    )
    remark = serializers.CharField(
        max_length=3000,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        default="",
    )


class MaterialInboundInputSerializer(serializers.Serializer):
    client_request_id = serializers.UUIDField(required=False)
    material_section = serializers.ChoiceField(choices=RECEIVING_SELECTIONS, required=False)
    inbound_date = serializers.DateField(default=timezone.localdate)
    remark = serializers.CharField(
        max_length=3000,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        default="",
    )
    items = MaterialInboundLineInputSerializer(many=True, allow_empty=False, max_length=100)


class DirectTaskSearchSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")


class DirectReceivingQuerySerializer(serializers.Serializer):
    production_task_id = serializers.UUIDField()
    material_section = serializers.ChoiceField(choices=PURCHASE_RECEIVING_SECTION_NAMES)


class DirectReceivingItemSerializer(MaterialInboundLineInputSerializer):
    purchase_order_line_id = None
    expected_remaining_quantity = None
    received_piece_count = None
    line_key = serializers.RegexField(r"^[0-9a-f]{64}$")
    supplier_id = serializers.UUIDField()

    def validate(self, attrs):
        if sum(field in attrs for field in ("received_quantity", "received_bar_count", "received_weight_kg")) != 1:
            raise serializers.ValidationError("请按材料单位填写一项实际到货数量。")
        return attrs


class DirectReceivingInputSerializer(MaterialInboundInputSerializer, DirectReceivingQuerySerializer):
    client_request_id = serializers.UUIDField()
    material_section = serializers.ChoiceField(choices=PURCHASE_RECEIVING_SECTION_NAMES)
    items = DirectReceivingItemSerializer(many=True, allow_empty=False, max_length=100)

    def validate_items(self, items):
        if len({row["line_key"] for row in items}) != len(items):
            raise serializers.ValidationError("同一合并材料只能提交一次。")
        return items


class DeliveryQuerySerializer(serializers.Serializer):
    production_task_id = serializers.UUIDField()


class DeliveryPlaceSerializer(DeliveryQuerySerializer):
    line_keys = serializers.ListField(child=serializers.RegexField(r"^[0-9a-f]{64}$"), allow_empty=False, max_length=100)
    zone_id = serializers.UUIDField()


class DeliveryReceivingInputSerializer(DeliveryQuerySerializer):
    """一车货一张表：不分类别提交，后端按材料各自归到所属类别。"""
    client_request_id = serializers.UUIDField()
    inbound_date = serializers.DateField(default=timezone.localdate)
    remark = serializers.CharField(max_length=3000, required=False, allow_blank=True, trim_whitespace=True, default="")
    items = DirectReceivingItemSerializer(many=True, allow_empty=False, max_length=100)

    def validate_items(self, items):
        if len({row["line_key"] for row in items}) != len(items):
            raise serializers.ValidationError("同一合并材料只能提交一次。")
        return items


class DeliveryReceivingResponseSerializer(serializers.Serializer):
    data = serializers.DictField(help_text="各类别收了几行、生成了哪几张入库单。")


class DirectReceivingTasksResponseSerializer(serializers.Serializer):
    data = serializers.ListField(child=serializers.DictField())


class DirectReceivingDetailsResponseSerializer(serializers.Serializer):
    data = serializers.DictField(help_text="生产任务单、合并材料、分供应商收货量、可选供应商与分批收货记录。")


class ReceivingSectionQuerySerializer(serializers.Serializer):
    material_section = serializers.ChoiceField(choices=RECEIVING_SELECTIONS, required=False)


class SampleMaterialInboundLineInputSerializer(serializers.Serializer):
    purchase_order_line_id = serializers.UUIDField()
    received_weight_kg = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal('0.0001'), required=False)
    received_bar_count = serializers.IntegerField(min_value=1, max_value=99999999999999, required=False)
    zone_id = serializers.UUIDField()
    location_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    remark = serializers.CharField(max_length=3000, required=False, allow_blank=True, default='')

    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data) - set(self.fields):
            raise serializers.ValidationError({'non_field_errors': ['样品全部入库仅支持采购明细、库区及KG管材实收重量和核实根数，不填写米数或长度。']})
        return super().to_internal_value(data)


class SampleMaterialInboundInputSerializer(serializers.Serializer):
    purchase_order_id = serializers.UUIDField()
    client_request_id = serializers.UUIDField()
    inbound_date = serializers.DateField(default=timezone.localdate)
    remark = serializers.CharField(max_length=3000, required=False, allow_blank=True, default='')
    items = SampleMaterialInboundLineInputSerializer(many=True, allow_empty=False, max_length=100)

    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data) - set(self.fields):
            raise serializers.ValidationError({'non_field_errors': ['样品全部入库不接受额外的数量或品质参数。']})
        return super().to_internal_value(data)


class ManualMaterialInboundLineInputSerializer(serializers.Serializer):
    raw_material_id = serializers.UUIDField(required=False)
    material_catalog_id = serializers.UUIDField(required=False)
    material_selection = BomCatalogSelectionSerializer(required=False)
    received_bar_count = serializers.IntegerField(min_value=1, max_value=99999999999999, required=False)
    raw_bar_length_m = serializers.DecimalField(max_digits=19, decimal_places=3, min_value=Decimal('0.01'), required=False)
    received_weight_kg = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal('0.0001'), required=False)
    zone_id = serializers.UUIDField()
    location_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    received_quantity = serializers.DecimalField(
        required=False,
        max_digits=18,
        decimal_places=4,
        min_value=Decimal("0.0001"),
    )
    remark = serializers.CharField(
        max_length=3000,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        default="",
    )

    def validate(self, attrs):
        if bool(attrs.get("raw_material_id")) == bool(attrs.get("material_catalog_id")):
            raise serializers.ValidationError("旧原料与新目录选料必须二选一。")
        if bool(attrs.get("material_catalog_id")) != bool(attrs.get("material_selection")):
            raise serializers.ValidationError("新原料品名与具体选料必须同时提交。")
        return attrs


class ManualMaterialInboundInputSerializer(serializers.Serializer):
    client_request_id = serializers.UUIDField()
    inbound_date = serializers.DateField()
    remark = serializers.CharField(
        max_length=3000,
        allow_blank=False,
        trim_whitespace=True,
    )
    items = ManualMaterialInboundLineInputSerializer(many=True, allow_empty=False, max_length=100)


class MaterialInboundLineSerializer(serializers.ModelSerializer):
    measurement_kind = serializers.SerializerMethodField()
    piece_unit = serializers.SerializerMethodField()
    quantity_unit = serializers.SerializerMethodField()
    received_piece_count = serializers.SerializerMethodField()
    accepted_piece_count = serializers.SerializerMethodField()
    return_piece_count = serializers.SerializerMethodField()
    warehouse_id = serializers.UUIDField(source="zone.warehouse_id", read_only=True)
    warehouse_number = serializers.CharField(source="zone.warehouse.warehouse_number", read_only=True)
    warehouse_name = serializers.CharField(source="zone.warehouse.warehouse_name", read_only=True)
    zone_name = serializers.CharField(source="zone.zone_name", read_only=True)
    location_number = serializers.CharField(source="location.location_number", read_only=True, allow_null=True)

    def get_measurement_kind(self, instance) -> str:
        from apps.inventory.hardware_receipts import is_hardware_weight
        return "HARDWARE_WEIGHT" if is_hardware_weight(instance) else instance.measurement_kind

    def get_piece_unit(self, instance) -> str:
        return (instance.calculation_snapshot or {}).get("piece_unit", "")

    def get_quantity_unit(self, instance) -> str:
        return self.get_piece_unit(instance) or instance.source_unit_text_snapshot

    def _has_piece_quantity(self, instance):
        from apps.inventory.hardware_receipts import KG_UNITS
        return self.get_measurement_kind(instance) == "HARDWARE_WEIGHT" and self.get_piece_unit(instance).upper() not in KG_UNITS

    def get_received_piece_count(self, instance) -> str | None:
        return str(instance.received_quantity) if self._has_piece_quantity(instance) else None

    def get_accepted_piece_count(self, instance) -> str | None:
        return str(instance.accepted_quantity) if self._has_piece_quantity(instance) else None

    def get_return_piece_count(self, instance) -> str | None:
        return str(instance.return_quantity) if self._has_piece_quantity(instance) else None

    class Meta:
        model = MaterialInboundLine
        fields = [
            "piece_unit", "quantity_unit", "received_piece_count", "accepted_piece_count", "return_piece_count",
            "measurement_kind", "raw_bar_length_m", "bar_weight_kg", "received_bar_count", "accepted_bar_count", "return_bar_count",
            "received_weight_kg", "accepted_weight_kg", "return_weight_kg", "calculation_snapshot",
            "id", "purchase_order_line_id", "raw_material_information_id", "material_catalog_id", "material_selection_snapshot", "zone_id", "location_id", "received_quantity",
            "return_quantity", "accepted_quantity", "remark", "quality_remark",
            "purchase_order_number_snapshot", "production_task_number_snapshot", "sales_order_number_snapshot",
            "supplier_number_snapshot", "supplier_name_snapshot", "bom_number_snapshot", "product_name_snapshot",
            "section_type_snapshot", "section_title_snapshot", "category_snapshot", "material_snapshot",
            "part_name_snapshot", "specification_snapshot", "raw_material_snapshot", "source_unit_text_snapshot",
            "material_attributes_snapshot",
            "purchased_quantity_snapshot", "warehouse_id", "warehouse_number", "warehouse_name", "zone_id",
            "zone_name", "location_number", "created_at", "updated_at",
        ]
        read_only_fields = fields


class ProcurementInboundProductSerializer(serializers.Serializer):
    product_line_id = serializers.UUIDField()
    product_name = serializers.CharField(allow_blank=True)
    item_number = serializers.CharField(allow_blank=True)
    specification = serializers.CharField(allow_blank=True)
    color_name = serializers.CharField(allow_blank=True)
    material = serializers.CharField(allow_blank=True)


class ProcurementInboundSupplierSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField(allow_null=True)
    supplier_name = serializers.CharField(allow_blank=True)
    total_amount = serializers.CharField(allow_null=True)


class ProcurementReceivingSectionSerializer(serializers.Serializer):
    id = serializers.ChoiceField(choices=PURCHASE_INBOUND_SECTION_NAMES)
    name = serializers.CharField()


class InboundTaskQuerySerializer(serializers.Serializer):
    production_task_id = serializers.UUIDField()


class InboundTaskDetailResponseSerializer(serializers.Serializer):
    data = serializers.DictField(help_text="按生产任务合并的 BOM、累计采购与到货数量、入库记录与退货记录")


class ProcurementInboundOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    order_number = serializers.CharField(allow_blank=True)
    task_receipts = serializers.BooleanField(required=False)
    receipt_batch_count = serializers.IntegerField(required=False)
    batch_number = serializers.IntegerField(allow_null=True, min_value=1)
    source_type = serializers.ChoiceField(choices=["PRODUCTION", "SAMPLE"])
    production_task_number = serializers.CharField(allow_blank=True)
    source_number = serializers.CharField(allow_blank=True)
    sales_order_number = serializers.CharField(allow_blank=True)
    product_summary = ProcurementInboundProductSerializer(many=True)
    supplier_summary = ProcurementInboundSupplierSerializer(many=True)
    currency_code = serializers.CharField(allow_blank=True)
    supplier_names = serializers.ListField(child=serializers.CharField())
    pending_suppliers = serializers.ListField(child=serializers.CharField(), required=False,
                                              help_text="按任务收货的行才有：还有货没到齐的供应商。")
    line_count = serializers.IntegerField()
    remaining_line_count = serializers.IntegerField()
    receiving_sections = ProcurementReceivingSectionSerializer(many=True)
    pending_quality_count = serializers.IntegerField()
    confirmed_batch_count = serializers.IntegerField()
    received_quantity = serializers.CharField(allow_null=True)
    return_quantity = serializers.CharField(allow_null=True)
    received_weight_quantity = serializers.CharField(allow_null=True)
    return_weight_quantity = serializers.CharField(allow_null=True)
    weight_unit = serializers.BooleanField()
    quantity_unit = serializers.CharField(allow_blank=True)
    receipt_progress_percent = serializers.CharField(allow_null=True)
    receiving_status = serializers.ChoiceField(choices=["PENDING_RECEIPT", "PARTIAL_RECEIVED", "RECEIPT_COMPLETE", "COMPLETED"])
    return_status = serializers.CharField()
    workflow_status = serializers.CharField()
    workflow_status_display = serializers.CharField()
    updated_at = serializers.DateTimeField()


class ProcurementInboundOrderListResponseSerializer(serializers.Serializer):
    data = ProcurementInboundOrderSerializer(many=True)


class MaterialInboundSerializer(serializers.ModelSerializer):
    received_by_name = serializers.CharField(source="received_by_employee.display_name", read_only=True)
    quality_confirmed_by_name = serializers.CharField(
        source="quality_confirmed_by_employee.display_name",
        read_only=True,
        allow_null=True,
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    material_section = serializers.CharField(source="material_section_key", read_only=True)
    material_section_display = serializers.CharField(read_only=True)
    purchase_order_number = serializers.CharField(source="purchase_order.order_number", read_only=True, allow_null=True)
    sample_number = serializers.CharField(source="purchase_order.sample_number_snapshot", read_only=True, default="")
    total_received_quantity = serializers.SerializerMethodField()
    total_return_quantity = serializers.SerializerMethodField()
    total_accepted_quantity = serializers.SerializerMethodField()
    total_received_weight_kg = serializers.SerializerMethodField()
    total_return_weight_kg = serializers.SerializerMethodField()
    total_accepted_weight_kg = serializers.SerializerMethodField()
    source_type = serializers.SerializerMethodField()
    source_type_display = serializers.SerializerMethodField()
    lines = MaterialInboundLineSerializer(many=True, read_only=True)

    class Meta:
        model = MaterialInbound
        fields = [
            "id", "inbound_number", "source_type", "source_type_display", "purchase_order_id", "purchase_order_number", "inbound_date",
            "material_section", "material_section_display", "sample_number",
            "status", "status_display", "remark", "received_by_name", "quality_confirmed_by_name",
            "quality_confirmed_at", "total_received_quantity", "total_return_quantity",
            "total_accepted_quantity", "total_received_weight_kg", "total_return_weight_kg", "total_accepted_weight_kg",
            "created_at", "updated_at", "lines",
        ]
        read_only_fields = fields

    @staticmethod
    def _sum_quantity(instance, kind):
        values = (getattr(line, f"{kind}_bar_count" if is_root_receipt(line) else f"{kind}_quantity")
                  for line in instance.lines.all())
        total = sum(values, Decimal("0"))
        return f"{total:.4f}"

    def get_total_received_quantity(self, instance):
        return self._sum_quantity(instance, "received")

    def get_total_return_quantity(self, instance):
        return self._sum_quantity(instance, "return")

    def get_total_accepted_quantity(self, instance):
        return self._sum_quantity(instance, "accepted")

    @staticmethod
    def _sum_weight(instance, field):
        total = Decimal("0")
        for line in instance.lines.all():
            if is_root_receipt(line):
                return None
            total += getattr(line, field) or 0
        return f"{total:.4f}"

    def get_total_received_weight_kg(self, instance) -> str | None:
        return self._sum_weight(instance, "received_weight_kg")

    def get_total_return_weight_kg(self, instance) -> str | None:
        return self._sum_weight(instance, "return_weight_kg")

    def get_total_accepted_weight_kg(self, instance) -> str | None:
        return self._sum_weight(instance, "accepted_weight_kg")

    @staticmethod
    def get_source_type(instance):
        return "PURCHASE" if instance.purchase_order_id else "MANUAL"

    @staticmethod
    def get_source_type_display(instance):
        if instance.purchase_order_id and instance.purchase_order.status == "RECEIPT_ONLY":
            return "仓库直收"
        return "采购入库" if instance.purchase_order_id else "额外入库"


class SampleMaterialInboundResponseSerializer(serializers.Serializer):
    data = MaterialInboundSerializer()


class MaterialQualityLineInputSerializer(serializers.Serializer):
    line_id = serializers.UUIDField()
    return_piece_count = serializers.IntegerField(min_value=0, max_value=99999999999999, required=False)
    expected_received_quantity = serializers.DecimalField(
        max_digits=18,
        decimal_places=4,
        min_value=Decimal("0.0001"),
    )
    return_bar_count = serializers.IntegerField(min_value=0, max_value=99999999999999, required=False)
    return_weight_kg = serializers.DecimalField(max_digits=22, decimal_places=4, min_value=Decimal("0"), required=False)
    return_quantity = serializers.DecimalField(
        required=False,
        max_digits=18,
        decimal_places=4,
        min_value=Decimal("0"),
    )
    quality_remark = serializers.CharField(
        max_length=3000,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        default="",
    )

    def validate(self, attrs):
        if (not attrs["quality_remark"] and any(attrs.get(field, 0) > 0 for field in (
            "return_quantity", "return_piece_count", "return_bar_count", "return_weight_kg",
        ))):
            raise serializers.ValidationError({"quality_remark": "有退货数量时请填写退货原因。"})
        return attrs


class MaterialQualityConfirmationInputSerializer(serializers.Serializer):
    items = MaterialQualityLineInputSerializer(many=True, allow_empty=False, max_length=100)

    def validate_items(self, items):
        ids = [item["line_id"] for item in items]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("同一待检明细不能重复提交。")
        return items
