from decimal import Decimal

from rest_framework import serializers

from .manual_payable_models import ManualPayable, ManualPayableLine


class ManualLinePriceInput(serializers.Serializer):
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0"),
                                          allow_null=True, required=False)
    amount = serializers.DecimalField(max_digits=22, decimal_places=2, min_value=Decimal("0"),
                                      allow_null=True, required=False)


class ManualLineInput(ManualLinePriceInput):
    line_number = serializers.IntegerField(min_value=1, max_value=2147483647)
    task_number = serializers.CharField(max_length=100, allow_blank=True, default="")
    item_name = serializers.CharField(max_length=255)
    specification = serializers.CharField(max_length=500, allow_blank=True, default="")
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0001"))
    unit = serializers.CharField(max_length=50)


class ManualPayableCreate(serializers.Serializer):
    request_key = serializers.UUIDField()
    supplier_id = serializers.UUIDField(allow_null=True, required=False)
    factory_id = serializers.UUIDField(allow_null=True, required=False)
    business_date = serializers.DateField()
    document_number = serializers.CharField(max_length=100, allow_blank=True, default="")
    note = serializers.CharField(max_length=1000, allow_blank=True, default="")
    confirm = serializers.BooleanField(required=False, default=False)
    lines = ManualLineInput(many=True, allow_empty=False)

    def validate(self, data):
        if bool(data.get("supplier_id")) == bool(data.get("factory_id")):
            raise serializers.ValidationError("请选择一家材料供应商或一家加工厂。")
        numbers = [line["line_number"] for line in data["lines"]]
        if len(numbers) != len(set(numbers)):
            raise serializers.ValidationError({"lines": "同一张应付单内的行号不能重复。"})
        return data


class ManualLinePriceChange(ManualLinePriceInput):
    id = serializers.UUIDField()

    def validate(self, data):
        if "unit_price" not in data and "amount" not in data:
            raise serializers.ValidationError("请填写要更新的单价或金额。")
        return data


class ManualPayablePriceChange(serializers.Serializer):
    lines = ManualLinePriceChange(many=True, allow_empty=False)
    confirm = serializers.BooleanField(required=False, default=False)

    def validate_lines(self, lines):
        if len({line["id"] for line in lines}) != len(lines):
            raise serializers.ValidationError("同一行不能重复核价。")
        return lines


class ManualPayableLineOutput(serializers.ModelSerializer):
    class Meta:
        model = ManualPayableLine
        fields = ("id", "line_number", "task_number", "item_name", "specification", "quantity", "unit",
                  "unit_price", "amount")


class ManualPayableOutput(serializers.ModelSerializer):
    lines = ManualPayableLineOutput(many=True)
    party_type = serializers.CharField(read_only=True)
    source_type = serializers.CharField(read_only=True)
    paid_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal("0.00"))
    remaining_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal("0.00"))
    payment_status = serializers.CharField(read_only=True, default="DRAFT")

    class Meta:
        model = ManualPayable
        fields = ("id", "number", "source_type", "party_type", "party_name", "supplier_id", "factory_id",
                  "business_date", "document_number", "note", "status", "payment_status", "amount",
                  "paid_amount", "remaining_amount", "payment_term_months", "due_month",
                  "recorded_by_name", "confirmed_by_name", "created_at", "confirmed_at", "lines")


class ManualPayableResponse(serializers.Serializer):
    data = ManualPayableOutput()


class ManualPartyOption(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.CharField()
    name = serializers.CharField()


class ManualPayableOptions(serializers.Serializer):
    suppliers = ManualPartyOption(many=True)
    factories = ManualPartyOption(many=True)


class ManualPayableOptionsResponse(serializers.Serializer):
    data = ManualPayableOptions()


class ManualPayableQuery(serializers.Serializer):
    q = serializers.CharField(max_length=255, required=False, allow_blank=True)
    party_type = serializers.ChoiceField(choices=("SUPPLIER", "FACTORY"), required=False)
    status = serializers.ChoiceField(choices=("DRAFT", "CONFIRMED", "WAITING_PAYMENT", "PARTIALLY_PAID", "PAID"), required=False)
