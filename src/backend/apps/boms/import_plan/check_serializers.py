"""检查接口只收原格、候选字段和选料凭据，不收规则执行结果。"""
from rest_framework import serializers

from .serializers import (
    Amount, ExtractionRowSerializer, ImportPlanSerializer, PipeSerializer, ProductSerializer,
    QuantitySerializer, StrictSerializer, cell_address,
)


class Identifier(serializers.UUIDField):
    def to_internal_value(self, data):
        # P1 的款色、适用范围和字典索引统一用字符串。
        if not isinstance(data, str):
            self.fail("invalid")
        return str(super().to_internal_value(data))


class CheckProductSerializer(ProductSerializer):
    id = Identifier()
    material = serializers.CharField(required=False, allow_blank=True)
    product_catalog_id = Identifier(required=False, allow_null=True)
    sheet = serializers.CharField(required=False, trim_whitespace=False)
    cell = serializers.CharField(required=False, validators=[cell_address])

    def validate(self, attrs):
        if ("sheet" in attrs) != ("cell" in attrs):
            raise serializers.ValidationError("产品原格需同时指定工作表和格址。")
        return attrs


class CheckSelectionSerializer(StrictSerializer):
    unit_id = Identifier(required=False, allow_null=True)
    attributes = serializers.DictField(child=serializers.CharField(allow_blank=True), default=dict)
    scope = serializers.ChoiceField(("BASE", "SPRAY"), default="BASE")
    processing_state = serializers.ChoiceField(("RAW", "PROCESSED"), required=False)
    catalog_version = serializers.CharField(required=False)
    product_color_id = Identifier(required=False, allow_null=True)
    color_card = serializers.CharField(required=False, allow_blank=True)
    color_code = serializers.CharField(required=False, allow_blank=True)


class CheckPipeSerializer(PipeSerializer):
    material_catalog_id = Identifier(required=False)
    material_selection = CheckSelectionSerializer(required=False)


class CutLinksSerializer(StrictSerializer):
    fabric_source_row = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    parent_part_row = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class ConversionReceiptSerializer(StrictSerializer):
    sheet = serializers.CharField(trim_whitespace=False)
    cell = serializers.CharField(validators=[cell_address])
    quote = serializers.CharField()
    factor = Amount()
    # 按实际展示的小数位复算，不能把回执里的 1.83 补成十八位。
    presented_quantities = serializers.DictField(
        child=serializers.RegexField(r"^\d{1,14}(?:\.\d{1,18})?$"), allow_empty=False,
    )

    def validate_presented_quantities(self, values):
        if values.keys() - QuantitySerializer().fields.keys():
            raise serializers.ValidationError("请使用单耗、总耗、单采购量或总采购量的字段名。")
        return values


class TubeWeightSerializer(StrictSerializer):
    unit_weight_kg = Amount(required=False, allow_null=True)
    measurement_text = serializers.CharField(required=False)
    cell = serializers.CharField(required=False, validators=[cell_address])


class TubeWeightsSerializer(StrictSerializer):
    cut = TubeWeightSerializer(required=False)
    bar = TubeWeightSerializer(required=False)


class PendingNewField(serializers.BooleanField):
    def to_internal_value(self, data):
        if type(data) is not bool:
            raise serializers.ValidationError("待新建标记必须明确填写 true 或 false。")
        return data


class CheckRowSerializer(ExtractionRowSerializer):
    sheet = serializers.CharField(max_length=150, trim_whitespace=False)
    pending_new = PendingNewField(default=False)
    material_catalog_id = Identifier(required=False)
    material_selection = CheckSelectionSerializer(required=False)
    pipe = CheckPipeSerializer(required=False)
    links = CutLinksSerializer(required=False)
    applies_to = serializers.ListField(child=Identifier(), required=False, allow_empty=False)
    source_material = serializers.CharField(required=False, allow_blank=True)
    use = serializers.ChoiceField(("粉料", "面料来源", "成品包装防护", "其他"), required=False)
    remark = serializers.CharField(allow_blank=True, default="")
    finish = serializers.CharField(allow_blank=True, default="")
    tube_coating_color = serializers.CharField(required=False, allow_blank=True)
    tube_weights = TubeWeightsSerializer(required=False)
    conversion_receipt = ConversionReceiptSerializer(required=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "pipe" in attrs:
            pipe = attrs["pipe"]
            for key in ("material_selection", "material_catalog_id"):
                if key in attrs and key in pipe and attrs[key] != pipe[key]:
                    raise serializers.ValidationError({key: "原管和用料行的选料必须一致。"})
                if key in attrs:
                    pipe[key] = attrs[key]
                elif key in pipe:
                    attrs[key] = pipe[key]
        if attrs["pending_new"] and ("material_catalog_id" in attrs or "material_selection" in attrs):
            raise serializers.ValidationError({"pending_new": "待新建和已选品名不能同时指定。"})
        if "material_selection" in attrs:
            # 部位、裁片的既有品名引用按 ERP 的加工件类型存储，不代表已完成工艺。
            attrs["material_selection"].setdefault(
                "processing_state", "RAW" if attrs["role"] == "MATERIAL" else "PROCESSED",
            )
        return attrs


class CheckExtractionSerializer(ImportPlanSerializer):
    products = CheckProductSerializer(many=True, allow_empty=False)
    rows = CheckRowSerializer(many=True, allow_empty=False)


class ImportPlanCheckRequestSerializer(StrictSerializer):
    production_task_id = Identifier()
    extraction = CheckExtractionSerializer()


class ImportCheckItemSerializer(serializers.Serializer):
    rule = serializers.CharField()
    status = serializers.ChoiceField(("通过", "违规", "资料不足", "不适用"))
    product_id = serializers.UUIDField(allow_null=True)
    source_index = serializers.IntegerField(allow_null=True)
    sheet = serializers.CharField(allow_null=True)
    cell = serializers.CharField(allow_null=True)
    field = serializers.CharField()
    line_id = serializers.CharField(allow_null=True)
    expected = serializers.JSONField(allow_null=True)
    actual = serializers.JSONField(allow_null=True)
    reason = serializers.CharField()


class ImportCheckResultSerializer(serializers.Serializer):
    exit_code = serializers.ChoiceField((0, 1, 2))
    counts = serializers.DictField(child=serializers.IntegerField())
    items = ImportCheckItemSerializer(many=True)
    questions = serializers.ListField(child=serializers.DictField())
    error = serializers.CharField(required=False)


class ImportPlanCheckResponseSerializer(serializers.Serializer):
    data = ImportCheckResultSerializer()
