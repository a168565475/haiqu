from decimal import Decimal

from rest_framework import serializers

from apps.material_catalog.api.serializers import StrictSerializer

from .group_serializers import PurchaseBatchCreateSerializer, PurchaseGroupBomInputSerializer


class PackagingMaterialOptionSerializer(StrictSerializer):
    field_key = serializers.CharField(max_length=40)
    value = serializers.CharField(max_length=300)

    def validate(self, attrs):
        if attrs["field_key"] == "unit" and len(attrs["value"]) > 50:
            raise serializers.ValidationError({"value": "采购单位最多允许 50 字。"})
        if attrs["field_key"] == "material" and len(attrs["value"]) > 200:
            raise serializers.ValidationError({"value": "材质最多允许 200 字。"})
        return attrs


class PackagingKindSerializer(StrictSerializer):
    name = serializers.CharField(max_length=50)
    keywords = serializers.ListField(child=serializers.CharField(max_length=50), allow_empty=False, max_length=20)
    excluded = serializers.ListField(child=serializers.CharField(max_length=50), required=False, default=list, max_length=20)


class PackagingKindsSerializer(StrictSerializer):
    kinds = PackagingKindSerializer(many=True, allow_empty=False, max_length=50)

    def validate_kinds(self, kinds):
        if len({kind["name"] for kind in kinds}) != len(kinds):
            raise serializers.ValidationError("名称不能重复。")
        return kinds


class PackagingKindSkipSerializer(StrictSerializer):
    production_task_id = serializers.UUIDField()
    name = serializers.CharField(max_length=50)
    skipped = serializers.BooleanField()


class PackagingKindQuerySerializer(serializers.Serializer):
    production_task_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=100)


class PackagingSourceSerializer(PurchaseGroupBomInputSerializer):
    production_task_id = serializers.UUIDField()
    task_number = serializers.CharField(read_only=True)
    existing_purchase_group_id = serializers.UUIDField(read_only=True, allow_null=True)
    bom_number = serializers.CharField(read_only=True)
    product_name = serializers.CharField(read_only=True)


class UnavailablePackagingProductSerializer(serializers.Serializer):
    production_task_id = serializers.UUIDField()
    product_name = serializers.CharField()
    product_line_number = serializers.IntegerField()
    reason = serializers.CharField()


class PackagingBatchSerializer(PurchaseBatchCreateSerializer):
    def validate_lines(self, lines):
        priced = []
        errors = {}
        for index, line in enumerate(lines, 1):
            if not line.get("set_pricing") and not (line["actual_purchase_quantity"] and line["unit_price"]):
                continue
            priced.append(line)
            if not line["supplier_id"] or not line["delivery_date"]:
                errors[str(index)] = f"第 {index} 行请选择供应商并填写采购交期。"
        if errors:
            raise serializers.ValidationError(errors)
        if not priced:
            raise serializers.ValidationError("请至少填写一行采购数量和单价均大于 0 的包材。")
        return super().validate_lines(priced)


class PackagingPageQuerySerializer(serializers.Serializer):
    group_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=100)
    batch_session_id = serializers.UUIDField()

    def validate_group_ids(self, ids):
        if ids is not None and len(set(ids)) != len(ids):
            raise serializers.ValidationError("采购单不能重复。")
        return ids


class PackagingPageSaveSerializer(PackagingPageQuerySerializer):
    batch = PackagingBatchSerializer()

    def validate_batch(self, batch):
        if len({line["supplier_id"] for line in batch["lines"]}) != 1:
            raise serializers.ValidationError("每次只保存一家供应商的采购明细。")
        return batch


class PackagingRequirementSerializer(PackagingPageQuerySerializer):
    operation = serializers.ChoiceField(choices=("add", "adjust", "skip", "separate"))
    group_id = serializers.UUIDField()
    product_line_id = serializers.UUIDField(required=False)
    line_ids = serializers.ListField(child=serializers.UUIDField(), required=False, allow_empty=False, max_length=500)
    line_id = serializers.UUIDField(required=False)
    material_catalog_id = serializers.UUIDField(required=False)
    catalog_version = serializers.DateTimeField(required=False)
    unit_id = serializers.UUIDField(required=False)
    attributes = serializers.DictField(child=serializers.CharField(max_length=300), required=False, allow_empty=False)
    required_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0001"), required=False)
    units_per_box = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0001"), required=False)
    keep_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0, required=False)

    def validate(self, attrs):
        operation = attrs["operation"]
        if attrs["group_id"] not in attrs["group_ids"]:
            raise serializers.ValidationError({"group_id": "请选择本页中的采购单。"})
        if "line_ids" in attrs:
            ids = attrs["line_ids"]
            if "line_id" in attrs or len(ids) != len(set(ids)) or operation == "separate":
                raise serializers.ValidationError({"line_ids": "请选择不重复的原需求行，展开来源时只传单行。"})
        if (operation == "add") == bool(attrs.keys() & {"line_id", "line_ids"}):
            raise serializers.ValidationError({"line_id": "调整或跳过须选择原包材行，新增请直接选择任务。"})
        selection_fields = {"material_catalog_id", "attributes", "unit_id", "catalog_version"}
        if operation in {"skip", "separate"}:
            if attrs.keys() & (selection_fields | {"required_quantity", "units_per_box", "keep_quantity"}):
                raise serializers.ValidationError("此操作只需选择原包材行。")
        elif not selection_fields.issubset(attrs):
            raise serializers.ValidationError("请选择包材品名、实际规格和单位。")
        elif "required_quantity" not in attrs and "units_per_box" not in attrs:
            raise serializers.ValidationError({"required_quantity": "请填写实际需求数量，或按装箱数计算。"})
        if "keep_quantity" in attrs and operation != "adjust":
            raise serializers.ValidationError({"keep_quantity": "只有调整包材时可以保留原规格的待采购量。"})
        return attrs


class PackagingPageConfirmSerializer(PackagingPageQuerySerializer):
    batch = PackagingBatchSerializer(required=False)
    publish_sheets = serializers.BooleanField(default=True)


class PackagingPageReadSerializer(PackagingPageQuerySerializer):
    group_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=100, required=False, default=None)


class PackagingPrepareSerializer(PackagingPageQuerySerializer):
    sources = PackagingSourceSerializer(many=True, allow_empty=False, max_length=100)
    group_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=100)
    batch_session_id = serializers.UUIDField(required=False)

    def validate_sources(self, sources):
        if len({row["bom_id"] for row in sources}) != len(sources):
            raise serializers.ValidationError("同一份 BOM 不能重复选择。")
        return sources

    def validate(self, attrs):
        if attrs["group_ids"] and "batch_session_id" not in attrs:
            raise serializers.ValidationError({"batch_session_id": "保留已有采购单时，请提供本次填写批次。"})
        return attrs
