from rest_framework import serializers

from apps.boms.api.serializers import BomChangeRecordSerializer

from ..models import PurchaseProblemReason, PurchaseSkipReason
from .group_serializers import PurchaseGroupProgressLineSerializer
from .serializers import PurchaseSetPricingSerializer


class TaskOrderLineInputSerializer(serializers.Serializer):
    """采购员填到哪算哪，不要求填全；填错格式的不收。"""
    id = serializers.UUIDField()
    supplier_id = serializers.UUIDField(required=False, allow_null=True)
    delivery_date = serializers.DateField(required=False, allow_null=True)
    actual_purchase_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0, required=False, allow_null=True)
    actual_bar_count = serializers.IntegerField(min_value=1, max_value=99999999999999, required=False, allow_null=True)
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0, required=False, allow_null=True)
    set_pricing = PurchaseSetPricingSerializer(required=False, allow_null=True)
    extra = serializers.BooleanField(required=False)


class TaskOrderSaveSerializer(serializers.Serializer):
    lines = TaskOrderLineInputSerializer(many=True, max_length=5000)

    def validate_lines(self, lines):
        if len({line["id"] for line in lines}) != len(lines):
            raise serializers.ValidationError("同一行不能重复提交。")
        return lines


class TaskOrderPlaceSerializer(TaskOrderSaveSerializer):
    request_id = serializers.UUIDField()
    currency_id = serializers.UUIDField()
    line_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=5000)
    # 不发布就是“先看采购表再下单”，之后在采购表编辑页里发布。
    publish = serializers.BooleanField(default=True)


class TaskOrderMarkSerializer(serializers.Serializer):
    # 一样一样标的只给 line_id，整类一起标的给 line_ids。
    line_id = serializers.UUIDField(required=False)
    line_ids = serializers.ListField(child=serializers.UUIDField(), required=False, allow_empty=False, max_length=500)

    def validate(self, attrs):
        ids = [*attrs.pop("line_ids", []), *filter(None, [attrs.pop("line_id", None)])]
        if not ids:
            raise serializers.ValidationError({"line_ids": "请选择物料。"})
        return {**attrs, "line_ids": list(dict.fromkeys(ids))}


class TaskOrderSkipSerializer(TaskOrderMarkSerializer):
    reason = serializers.ChoiceField(choices=PurchaseSkipReason.choices, allow_blank=True)


class TaskOrderFlagSerializer(TaskOrderMarkSerializer):
    reason = serializers.ChoiceField(choices=PurchaseProblemReason.choices, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")


class TaskOrderOfflineSerializer(serializers.Serializer):
    offline = serializers.BooleanField()


class TaskOrderBomChangesSeenSerializer(serializers.Serializer):
    # 页面上看到的最新一条的时间，看的时候又改的那次还会再提示。
    until = serializers.DateTimeField()


class TaskOrderQuerySerializer(serializers.Serializer):
    # OPEN 是还没下完单的，等于待采购加采购中，和菜单角标同一批。
    status = serializers.ChoiceField(choices=["", "OPEN", "PENDING", "PURCHASING", "DONE"], default="")
    search = serializers.CharField(default="", allow_blank=True, max_length=100)


class TaskOrderRowProductSerializer(serializers.Serializer):
    product_name = serializers.CharField()
    specification = serializers.CharField()
    color_name = serializers.CharField()
    material = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    unit_name = serializers.CharField()


class TaskOrderRowSerializer(serializers.Serializer):
    production_task_id = serializers.UUIDField()
    task_number = serializers.CharField()
    order_number = serializers.CharField()
    delivery_date = serializers.DateField(allow_null=True)
    products = TaskOrderRowProductSerializer(many=True)
    status = serializers.ChoiceField(choices=["PENDING", "PURCHASING", "DONE"])
    progress_percent = serializers.IntegerField()
    ordered_offline = serializers.BooleanField()


class TaskOrderLastPurchaseSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField()
    supplier_name = serializers.CharField()
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, allow_null=True)
    ordered_on = serializers.DateField()
    same_specification = serializers.BooleanField()


class TaskOrderLineSerializer(PurchaseGroupProgressLineSerializer):
    terms = serializers.JSONField()
    skip_reason = serializers.CharField()
    problem_reason = serializers.CharField()
    problem_text = serializers.CharField()
    is_ordered = serializers.BooleanField()
    blocked_reason = serializers.CharField()
    last_purchase = TaskOrderLastPurchaseSerializer(allow_null=True)


class TaskOrderProductSerializer(serializers.Serializer):
    product_line_id = serializers.UUIDField()
    product_name = serializers.CharField()
    specification = serializers.CharField()
    material = serializers.CharField()
    color_name = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    unit_name = serializers.CharField()
    bom_id = serializers.UUIDField(allow_null=True)
    blocked_reason = serializers.CharField()


class TaskOrderProblemSerializer(serializers.Serializer):
    bom_id = serializers.UUIDField()
    bom_line_id = serializers.UUIDField()
    section_title = serializers.CharField()
    line_number = serializers.IntegerField()
    name = serializers.CharField()
    product_name = serializers.CharField()
    reason = serializers.CharField()


class TaskOrderSupplierSerializer(serializers.Serializer):
    purchase_order_id = serializers.UUIDField()
    order_number = serializers.CharField()
    supplier_id = serializers.UUIDField(allow_null=True)
    supplier_name = serializers.CharField()
    line_count = serializers.IntegerField()
    total_amount = serializers.DecimalField(max_digits=22, decimal_places=4, allow_null=True)
    ordered_at = serializers.DateTimeField()
    delivery_date = serializers.DateField(allow_null=True)
    waiting_line_count = serializers.IntegerField()
    sheet_id = serializers.UUIDField(allow_null=True)
    sheet_status = serializers.CharField()


class TaskOrderPageSerializer(serializers.Serializer):
    production_task_id = serializers.UUIDField()
    task_number = serializers.CharField()
    order_number = serializers.CharField()
    delivery_date = serializers.DateField(allow_null=True)
    group_id = serializers.UUIDField(allow_null=True)
    group_number = serializers.CharField()
    closed = serializers.ChoiceField(choices=["OFFLINE", "COMPLETED"], allow_blank=True)
    can_order = serializers.BooleanField()
    bom_confirmed_at = serializers.DateTimeField(allow_null=True)
    products = TaskOrderProductSerializer(many=True)
    lines = TaskOrderLineSerializer(many=True)
    bom_changes = BomChangeRecordSerializer(many=True)
    problem_lines = TaskOrderProblemSerializer(many=True)
    suppliers = TaskOrderSupplierSerializer(many=True)
    placed_order_id = serializers.UUIDField(required=False)
