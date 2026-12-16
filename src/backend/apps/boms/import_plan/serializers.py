"""导入计划的结构化输入。格式错误在入口拒绝，业务归属不明交给计划列出问题。"""
import re

from drf_spectacular.utils import extend_schema_field
from openpyxl.utils.cell import column_index_from_string
from rest_framework import serializers

from ..material_flow_calculations import PIPE_PURCHASE_ALLOWANCE_RULES, MaterialFlowValueError, decimal_quantity


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict) and (extra := data.keys() - self.fields.keys()):
            raise serializers.ValidationError({key: "不支持的字段。" for key in extra})
        return super().to_internal_value(data)


@extend_schema_field({"oneOf": [{"type": "string"}, {"type": "integer", "minimum": 0}],
                      "description": "非负数。小数用十进制字符串提交，最多 18 位小数。"})
class Amount(serializers.Field):
    def to_internal_value(self, value):
        if value == "" and self.allow_null:
            return None
        try:
            return decimal_quantity(value, self.field_name, places=18, max_digits=32, allow_zero=True)
        except MaterialFlowValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


def cell_address(value):
    match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", value)
    if not match or column_index_from_string(match[1]) > 16384 or int(match[2]) > 1048576:
        raise serializers.ValidationError("请填写原工作表中的单个格址，例如 D10。")


class QuantitySerializer(StrictSerializer):
    per_unit = Amount(allow_null=True, default=None)
    net_total = Amount(allow_null=True, default=None)
    purchase_per_unit = Amount(allow_null=True, default=None)
    purchase_total = Amount(allow_null=True, default=None)


class ProductSerializer(StrictSerializer):
    id = serializers.CharField()
    quantity = serializers.IntegerField(min_value=1, max_value=10**14 - 1)
    variant = serializers.CharField(allow_blank=True, default="")
    customer_color = serializers.CharField(allow_blank=True, default="")
    sales_order_delivery_batch_line_id = serializers.CharField(required=False)


class BatchSerializer(StrictSerializer):
    id = serializers.CharField()
    quantity = serializers.IntegerField(min_value=1, max_value=10**14 - 1)
    note = serializers.CharField(allow_blank=True, default="")
    product_id = serializers.CharField(required=False)


class PipeSerializer(StrictSerializer):
    cutting_length_mm = serializers.IntegerField(min_value=1, required=False)
    pieces_per_bar = serializers.IntegerField(min_value=1, required=False)
    source_raw_bar_length_m = Amount(required=False)
    source_inventory_material_id = serializers.CharField(required=False)
    material_catalog_id = serializers.CharField(required=False)
    material_selection = serializers.DictField(required=False)
    hardness = serializers.CharField(required=False, allow_blank=True)
    bar_choice = serializers.ChoiceField(("SOURCE", "ERP"), required=False,
                                         help_text="原表与 ERP 采购支数不同时，由经办人选 SOURCE 或 ERP。")
    purchase_allowance_rule = serializers.ChoiceField(PIPE_PURCHASE_ALLOWANCE_RULES, required=False)
    purchase_allowance_custom_bar_count = serializers.IntegerField(min_value=0, required=False)
    headers = serializers.DictField(child=serializers.CharField(allow_blank=True), default=dict)
    raw_values = serializers.DictField(child=serializers.CharField(allow_blank=True), default=dict)
    source_formulas = serializers.DictField(child=serializers.CharField(allow_blank=True), default=dict)

    def validate(self, attrs):
        for key in ("headers", "raw_values", "source_formulas"):
            if any(not re.fullmatch("[A-Z]{1,3}", col) or column_index_from_string(col) > 16384
                   for col in attrs[key]):
                raise serializers.ValidationError({key: "只接受工作表列字母。"})
        if ("purchase_allowance_custom_bar_count" in attrs) != (attrs.get("purchase_allowance_rule") == "CUSTOM"):
            raise serializers.ValidationError("自定义余量需同时提供选项和根数。")
        selection = attrs.get("material_selection", {})
        geometry = selection.get("attributes", {})
        if not isinstance(geometry, dict) or any(not isinstance(v, str) for v in geometry.values()):
            raise serializers.ValidationError("管材选料属性应为文字字段。")
        if any(not isinstance(selection.get(k, ""), str) for k in ("color_card", "color_code")):
            raise serializers.ValidationError("原管色卡、色号应为文字。")
        return attrs


class ExtractionRowSerializer(StrictSerializer):
    # Excel 工作表名是定位键，首尾空格也属于原名。
    sheet = serializers.CharField(trim_whitespace=False)
    cell = serializers.CharField(validators=[cell_address])
    source_row = serializers.IntegerField(min_value=1, required=False)
    source_text = serializers.CharField(trim_whitespace=False)
    category = serializers.CharField(allow_blank=True)
    name = serializers.CharField(allow_blank=True)
    role = serializers.ChoiceField(("MATERIAL", "CUT_PIECE", "SEWN_PART"), default="MATERIAL")
    item_key = serializers.CharField(default="")
    material_catalog_id = serializers.CharField(required=False)
    material = serializers.CharField(allow_blank=True, default="")
    specification = serializers.CharField(allow_blank=True, default="")
    color = serializers.CharField(allow_blank=True, default="")
    width = serializers.CharField(allow_blank=True, default="")
    links = serializers.DictField(required=False)
    unit = serializers.CharField(allow_blank=True)
    target_unit = serializers.CharField(required=False)
    pieces_per_set = serializers.IntegerField(min_value=1, required=False)
    units_per_box = serializers.IntegerField(min_value=1, max_value=10**14 - 1, required=False,
                                            help_text="纸箱实际每箱成品件数，禁止从近似单耗反推。")
    supply = serializers.ChoiceField(("自购", "外供", "客供", "客户供料", "客户提供", "库存", "待核"), default="待核")
    quantity = QuantitySerializer()
    has_net = serializers.BooleanField(default=False, help_text="原表另列净耗，不能套用采购量。")
    has_loss = serializers.BooleanField(default=False, help_text="原表另列损耗，不能套用采购量。")
    cut_cell = serializers.CharField(validators=[cell_address], required=False,
                                     help_text="本行裁片量原格，quantity.per_unit 保留原格片数。")
    cut_basis = serializers.ChoiceField(("PER_PRODUCT", "PER_PART", "UNKNOWN"), required=False,
                                       help_text="每件成品用 PER_PRODUCT，每个部位用 PER_PART，未明确用 UNKNOWN。")
    purchase_cell = serializers.CharField(validators=[cell_address], required=False)
    scope = serializers.ChoiceField(("ALL", "UNKNOWN"), required=False)
    applies_to = serializers.ListField(child=serializers.CharField(), allow_empty=False, required=False)
    product_quantities = serializers.DictField(child=serializers.IntegerField(min_value=1), allow_empty=False,
                                              required=False)
    pipe = PipeSerializer(required=False)
    hardware_weight_input = serializers.DictField(required=False)

    def validate(self, attrs):
        number = int(re.search(r"\d+", attrs["cell"])[0])
        if attrs.setdefault("source_row", number) != number:
            raise serializers.ValidationError({"source_row": "原行号和格址不一致。"})
        if "cut_cell" in attrs or "cut_basis" in attrs:
            if (attrs["role"] != "CUT_PIECE" or attrs.get("target_unit", attrs["unit"]) != attrs["unit"]
                    or "pipe" in attrs or "hardware_weight_input" in attrs):
                raise serializers.ValidationError({"cut_basis": "裁片口径仅适用于原单位的裁片行。"})
            if "cut_cell" in attrs and int(re.search(r"\d+", attrs["cut_cell"])[0]) != number:
                raise serializers.ValidationError({"cut_cell": "裁片量须与裁片名称在同一原行。"})
        if "scope" in attrs and "applies_to" in attrs:
            raise serializers.ValidationError("请只指定整单范围或适用款色之一。")
        ids = attrs.get("applies_to", [])
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("同一行不能重复指定同一款色。")
        if "pipe" in attrs and (attrs["unit"] not in ("支", "根") or attrs.get("target_unit", "米") != "米"):
            raise serializers.ValidationError("长料采购请填支或根，换算目标为米。")
        if "bar_choice" in attrs.get("pipe", {}) and (
                not attrs.get("purchase_cell") or not attrs["quantity"]["purchase_total"]
                or attrs["supply"] != "自购" or attrs["role"] != "MATERIAL"
                or "purchase_allowance_rule" in attrs["pipe"]):
            raise serializers.ValidationError({"pipe": "请保留自购原管的原支数和格址，选择后不能另加余量。"})
        if "pipe" in attrs and "hardware_weight_input" in attrs:
            raise serializers.ValidationError("请将原管与五金件拆成不同用料项。")
        if "units_per_box" in attrs and (attrs["category"] != "包材类" or attrs["role"] != "MATERIAL"):
            raise serializers.ValidationError({"units_per_box": "实际装箱数仅用于包材中的纸箱。"})
        if "pipe" in attrs and "material_catalog_id" in attrs:
            if attrs["pipe"].setdefault("material_catalog_id", attrs["material_catalog_id"]) != attrs["material_catalog_id"]:
                raise serializers.ValidationError("管材选料与行目录编号不一致。")
        return attrs


class ImportPlanSerializer(StrictSerializer):
    task = serializers.CharField()
    products = ProductSerializer(many=True, allow_empty=False)
    delivery_batches = BatchSerializer(many=True, required=False, default=list)
    sales_order_delivery_batch_id = serializers.CharField(required=False)
    rows = ExtractionRowSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        for key in ("products", "delivery_batches"):
            if len({r["id"] for r in attrs[key]}) != len(attrs[key]):
                raise serializers.ValidationError({key: "编号重复，无法唯一定位。"})
        return attrs
