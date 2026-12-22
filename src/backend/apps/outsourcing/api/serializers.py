from decimal import Decimal

from rest_framework import serializers

from ..models import OutsourcingFactory, PaymentCycle


class FactoryWriteSerializer(serializers.Serializer):
    # D01 尚未确认前，界面和写接口都只允许一次提交一项工艺，避免提前产生多工艺数据。
    craft_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=1, allow_empty=False)
    name = serializers.CharField(max_length=255, trim_whitespace=True)
    processing_type = serializers.CharField(max_length=200, trim_whitespace=True)
    estimated_output = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0"), allow_null=True, required=False)
    estimated_output_unit = serializers.CharField(max_length=50, trim_whitespace=True, allow_blank=True, required=False, default="")
    estimated_output_period = serializers.CharField(max_length=50, trim_whitespace=True, allow_blank=True, required=False, default="")
    contact_name = serializers.CharField(max_length=100, trim_whitespace=True)
    contact_phone = serializers.CharField(max_length=100, trim_whitespace=True)
    address = serializers.CharField(max_length=500, trim_whitespace=True)
    remark = serializers.CharField(allow_blank=True, required=False, default="", trim_whitespace=True)
    payment_cycle = serializers.ChoiceField(choices=PaymentCycle.choices, allow_blank=True, required=False)

    def validate_craft_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("工艺不能重复选择。")
        return value


class FactoryReadSerializer(serializers.Serializer):
    def to_representation(self, instance: OutsourcingFactory):
        links = getattr(instance, "prefetched_craft_links", None)
        if links is None:
            links = instance.craft_links.select_related("craft").all()
        return {
            "id": str(instance.pk),
            "factory_number": instance.factory_number,
            "name": instance.name,
            "crafts": [
                {"id": str(link.craft_id), "name": link.craft_name_snapshot}
                for link in links
            ],
            "processing_type": instance.processing_type,
            "estimated_output": instance.estimated_output,
            "estimated_output_unit": instance.estimated_output_unit,
            "estimated_output_period": instance.estimated_output_period,
            "contact_name": instance.contact_name,
            "contact_phone": instance.contact_phone,
            "address": instance.address,
            "remark": instance.remark,
            "payment_cycle": instance.payment_cycle,
            "payment_term_months": PaymentCycle.months_for(instance.payment_cycle),
            "payment_cycle_display": instance.get_payment_cycle_display(),
            "status": instance.status,
            "status_display": instance.get_status_display(),
            "version": instance.version,
            "created_at": instance.created_at,
            "updated_at": instance.updated_at,
        }
