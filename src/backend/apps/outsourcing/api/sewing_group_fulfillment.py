from rest_framework import serializers

from .tube_serializers import (
    TubeActionWriteSerializer, TubeCorrectionLineSerializer, TubeMaterialWriteSerializer,
    TubePlanDispatchBatchSerializer, TubeReceiptWriteSerializer,
)


class GroupDispatchProduct(TubeActionWriteSerializer):
    client_request_id = None
    plan_id = serializers.UUIDField()
    batches = TubePlanDispatchBatchSerializer(many=True, allow_empty=False, max_length=500)

    def validate_batches(self, batches):
        if any('materials' in batch or 'material_source_revision' in batch for batch in batches):
            raise serializers.ValidationError('共有辅料须填写在本次外发单上。')
        return batches


class GroupMaterialSerializer(TubeMaterialWriteSerializer):
    bom_line_id = None
    material_key = serializers.CharField(max_length=160)


class GroupDispatchSerializer(TubeActionWriteSerializer):
    actual_dispatch_date = serializers.DateField()
    remark = serializers.CharField(max_length=2000, required=False, allow_blank=True, default='')
    products = GroupDispatchProduct(many=True, max_length=500)
    materials = GroupMaterialSerializer(many=True, max_length=500, required=False, default=list)

    def validate(self, attrs):
        products, materials = attrs['products'], attrs['materials']
        if not (products or materials):
            raise serializers.ValidationError('至少填写一种裁片或辅料。')
        if materials and any(b['source_kind'] == 'PROCESSOR' for p in products for b in p['batches']):
            raise serializers.ValidationError('加工点直送裁片不能夹带仓库辅料。')
        keys = [(row['material_key'], row['zone_id'], row['factory_id']) for row in materials]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError({'materials': '同一辅料、库区和加工厂请合并填写数量。'})
        return attrs


class GroupReceiptProduct(TubeReceiptWriteSerializer):
    client_request_id = receipt_date = warehouse_id = remark = None
    plan_id = serializers.UUIDField()

    def validate(self, attrs):
        if not any(row['received_quantity'] for row in attrs['lines']):
            raise serializers.ValidationError('每个填写的产品须有本次实收数量。')
        if any(row['received_quantity'] and not row.get('zone_id') for row in attrs['lines']):
            raise serializers.ValidationError('实收部位必须选择入库库区。')
        return attrs


class GroupReceiptSerializer(TubeActionWriteSerializer):
    receipt_date = serializers.DateField()
    warehouse_id = serializers.UUIDField()
    remark = serializers.CharField(max_length=2000, required=False, allow_blank=True, default='')
    products = GroupReceiptProduct(many=True, allow_empty=False, max_length=500)


class GroupCorrectionProduct(TubeActionWriteSerializer):
    client_request_id = None
    record_id = serializers.UUIDField()
    lines = TubeCorrectionLineSerializer(many=True, allow_empty=False)


class GroupCorrectionSerializer(TubeActionWriteSerializer):
    record_id = serializers.UUIDField()
    record_kind = serializers.ChoiceField(choices=['DISPATCH', 'RECEIPT'])
    operation = serializers.ChoiceField(choices=['DELETE', 'UPDATE'])
    business_date = serializers.DateField(required=False)
    products = GroupCorrectionProduct(many=True, required=False, max_length=500)

    def validate(self, attrs):
        fields = {'business_date', 'products'} & attrs.keys()
        if attrs['operation'] == 'DELETE' and fields or attrs['operation'] == 'UPDATE' and len(fields) != 2:
            raise serializers.ValidationError('调整须提交日期和原产品凭证，作废无须提交明细。')
        for product in attrs.get('products', []):
            lines = product['lines']
            if len(lines) != len({v['component_identity'] for v in lines}):
                raise serializers.ValidationError('同一部件不能重复。')
        return attrs
