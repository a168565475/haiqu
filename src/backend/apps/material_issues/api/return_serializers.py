from decimal import Decimal

from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers


class ReturnSearchSerializer(serializers.Serializer):
    search = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class ReturnTaskQuerySerializer(serializers.Serializer):
    task_id = serializers.UUIDField()


class ReturnItemWriteSerializer(serializers.Serializer):
    source_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0001"))


class MaterialReturnWriteSerializer(ReturnTaskQuerySerializer):
    request_id = serializers.UUIDField()
    lines = ReturnItemWriteSerializer(many=True, allow_empty=False)

    def validate_lines(self, lines):
        if len({line["source_id"] for line in lines}) != len(lines):
            raise serializers.ValidationError("同一条出库明细只能选择一次。")
        return lines


class ReturnTaskOptionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    task_number = serializers.CharField()


class ReturnCandidateSerializer(serializers.Serializer):
    source_id = serializers.UUIDField()
    source_kind = serializers.CharField()
    issue_scope = serializers.CharField(default="PRODUCT")
    issue_line_id = serializers.UUIDField()
    issue_number = serializers.CharField()
    line_type = serializers.CharField()
    section_code = serializers.CharField()
    material_number = serializers.CharField()
    material_name = serializers.CharField()
    part_name = serializers.CharField()
    processing_status = serializers.CharField()
    specification = serializers.CharField()
    color = serializers.CharField()
    unit = serializers.CharField()
    warehouse_name = serializers.CharField()
    zone_name = serializers.CharField()
    issued_quantity = serializers.CharField()
    returned_quantity = serializers.CharField()
    available_quantity = serializers.CharField()
    integer_required = serializers.BooleanField()
    workshop_name = serializers.CharField()
    product_name = serializers.CharField()


class ReturnLineReadSerializer(ReturnCandidateSerializer):
    quantity = serializers.CharField()

    def to_representation(self, instance):
        return super().to_representation({**instance.snapshot, "quantity": instance.quantity})


class MaterialReturnReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    return_number = serializers.CharField()
    task_id = serializers.UUIDField(source="production_task_id")
    task_number = serializers.CharField(source="production_task.task_number")
    actor_name = serializers.CharField(source="actor_employee.display_name")
    created_at = serializers.DateTimeField()
    lines = ReturnLineReadSerializer(many=True)


class ReturnPageMetaSerializer(serializers.Serializer):
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    total = serializers.IntegerField()
    total_pages = serializers.IntegerField()


@extend_schema_serializer(many=False)
class MaterialReturnListResponse(serializers.Serializer):
    data = MaterialReturnReadSerializer(many=True)
    meta = ReturnPageMetaSerializer()
