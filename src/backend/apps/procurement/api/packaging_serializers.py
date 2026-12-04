from decimal import Decimal

from rest_framework import serializers

from .group_serializers import PurchaseBatchCreateSerializer, PurchaseGroupBomInputSerializer


class PackagingSourceSerializer(PurchaseGroupBomInputSerializer):
    production_task_id = serializers.UUIDField()
    task_number = serializers.CharField(read_only=True)
    existing_purchase_group_id = serializers.UUIDField(read_only=True, allow_null=True)
    bom_number = serializers.CharField(read_only=True)
    product_name = serializers.CharField(read_only=True)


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
            raise serializers.ValidationError("采购需求不能重复。")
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
    product_line_id = serializers.UUIDField()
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
            raise serializers.ValidationError({"group_id": "请选择本页中的采购需求。"})
        if (operation == "add") == ("line_id" in attrs):
            raise serializers.ValidationError({"line_id": "调整或跳过须选择原包材行，新增请直接选择归属产品。"})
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
            raise serializers.ValidationError({"batch_session_id": "保留已有采购需求时，请提供本次填写批次。"})
        return attrs
