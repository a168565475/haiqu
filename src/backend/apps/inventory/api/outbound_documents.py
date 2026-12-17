"""材料与半成品出库的整单展示字段。"""
from rest_framework import serializers


class OutboundMovementSerializer(serializers.Serializer):
    number = serializers.CharField()
    product = serializers.CharField()
    product_color = serializers.CharField()
    quantity = serializers.CharField()
    actor = serializers.CharField()
    before_quantity = serializers.CharField(required=False)
    after_quantity = serializers.CharField(required=False)


class OutboundLineSerializer(serializers.Serializer):
    item_name = serializers.CharField()
    specification = serializers.CharField()
    color = serializers.CharField()
    quantity = serializers.CharField()
    unit = serializers.CharField()
    warehouse = serializers.CharField()
    zone = serializers.CharField()
    counterparty = serializers.CharField(required=False)
    note = serializers.CharField(required=False)
    kind = serializers.CharField(required=False)
    product = serializers.CharField(required=False)
    product_color = serializers.CharField(required=False)
    material = serializers.CharField(required=False)
    category = serializers.CharField(required=False)
    thickness = serializers.CharField(required=False)
    spray_color = serializers.CharField(required=False)
    stage = serializers.CharField(required=False)
    input_material_selection_snapshot = serializers.DictField(required=False)
    movements = OutboundMovementSerializer(many=True)


class OutboundUnitTotalSerializer(serializers.Serializer):
    unit = serializers.CharField()
    quantity = serializers.CharField()


class OutboundProductSerializer(serializers.Serializer):
    name = serializers.CharField()
    specification = serializers.CharField()
    color = serializers.CharField()
    material = serializers.CharField()
    voucher = serializers.CharField()
    totals = OutboundUnitTotalSerializer(many=True)


class OutboundDocumentSerializer(serializers.Serializer):
    number = serializers.CharField()
    workshop = serializers.CharField(required=False)
    order_number = serializers.CharField(required=False)
    business_date = serializers.CharField(required=False)
    lines = OutboundLineSerializer(many=True)
    products = OutboundProductSerializer(many=True, required=False)
