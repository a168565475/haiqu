from rest_framework import serializers


class TaskProductDetailSerializer(serializers.Serializer):
    name = serializers.CharField()
    specification = serializers.CharField()
    color = serializers.CharField()
    material = serializers.CharField()
    quantity = serializers.CharField()
    unit = serializers.CharField()
    voucher = serializers.CharField(required=False)
