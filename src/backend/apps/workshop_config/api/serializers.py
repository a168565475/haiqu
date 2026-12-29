from functools import cached_property

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.organizations.models import Employee

from ..constants import METAL_WORKSHOP_NAME
from ..models import Craft, CraftType, Operation, PlanCategory, RecordStatus, Workshop
from ..selectors import ROLE_WORKSHOP_NAMES, employee_role_workshop_name, employee_workshop_ids


def _normalized_text(value, label):
    normalized = value.strip()
    if not normalized:
        raise serializers.ValidationError(f"请输入{label}。")
    return normalized


class WorkshopSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    employee_count = serializers.IntegerField(read_only=True, default=0)
    active_employee_count = serializers.IntegerField(read_only=True, default=0)
    active_supervisor_count = serializers.IntegerField(read_only=True, default=0)
    craft_count = serializers.IntegerField(read_only=True, default=0)
    active_craft_count = serializers.IntegerField(read_only=True, default=0)
    operation_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Workshop
        fields = [
            "id", "name", "status", "status_display", "employee_count", "active_employee_count",
            "active_supervisor_count", "craft_count", "active_craft_count", "operation_count",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "name", "status", "status_display", "employee_count", "active_employee_count", "active_supervisor_count",
            "craft_count", "active_craft_count", "operation_count", "created_at", "updated_at",
        ]


class WorkshopEmployeeSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="display_name", read_only=True)
    employee = serializers.UUIDField(source="pk", read_only=True)
    employee_name = serializers.CharField(source="display_name", read_only=True)
    employee_status = serializers.CharField(source="status", read_only=True)
    employee_archived = serializers.BooleanField(read_only=True, default=False)
    department = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    workshop_name = serializers.CharField(source="workshop.name", read_only=True, default="未安排")
    position = serializers.CharField(source="workshop_position", allow_blank=True, required=False)
    is_supervisor = serializers.BooleanField(source="workshop_is_supervisor", required=False)
    status = serializers.ChoiceField(source="workshop_status", choices=["ACTIVE", "LEFT"], required=False)
    status_display = serializers.CharField(source="get_workshop_status_display", read_only=True)
    can_edit = serializers.SerializerMethodField()
    role_workshop = serializers.SerializerMethodField()
    role_workshop_name = serializers.SerializerMethodField()
    is_local = serializers.BooleanField(read_only=True, default=False)
    roster_hidden = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = Employee
        fields = [
            "id", "workshop", "workshop_name", "position", "name", "is_supervisor", "status",
            "employee", "employee_code", "employee_name", "employee_status", "employee_archived", "department", "roles",
            "status_display", "can_edit", "role_workshop", "role_workshop_name",
            "is_local", "roster_hidden", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "employee_code", "created_at", "updated_at"]

    def validate(self, attrs):
        if "name" in self.initial_data or "employee" in self.initial_data:
            raise serializers.ValidationError({"employee": "员工直接使用行政档案，不能在此新增或更换。"})
        workshop = attrs.get("workshop", self.instance.workshop)
        position = attrs.get("workshop_position", self.instance.workshop_position).strip()
        if workshop and workshop.status != RecordStatus.ACTIVE:
            raise serializers.ValidationError({"workshop": "请选择启用的车间。"})
        if bool(workshop) != bool(position):
            raise serializers.ValidationError({"position": "车间和岗位必须同时填写或同时清空。"})
        if "workshop_position" in attrs:
            attrs["workshop_position"] = position
        if not workshop:
            attrs["workshop_is_supervisor"] = False
        return attrs

    def get_department(self, obj):
        rows = getattr(obj, "_workshop_departments", None)
        if rows is None:
            return "未分配"
        names = []
        for row in rows:
            name = row.organization_unit.unit_name
            if name and name not in names:
                names.append(name)
        return "、".join(names) or "未分配"

    def get_can_edit(self, obj) -> bool:
        ids = employee_workshop_ids(self.context.get("request"), "workshop_config.change_workshopemployee")
        target_id = obj.workshop_id or self.get_role_workshop(obj)
        return ids is None or (target_id is not None and str(target_id) in ids)

    def get_role_workshop_name(self, obj) -> str | None:
        return employee_role_workshop_name(obj)

    @cached_property
    def role_workshop_ids(self):
        return dict(Workshop.objects.filter(name__in=ROLE_WORKSHOP_NAMES.values()).values_list("name", "pk"))

    @extend_schema_field(serializers.UUIDField(allow_null=True))
    def get_role_workshop(self, obj) -> str | None:
        if obj.workshop_id is not None:
            return None
        name = employee_role_workshop_name(obj)
        workshop_id = self.role_workshop_ids.get(name) if name else None
        return str(workshop_id) if workshop_id else None

    def get_roles(self, obj):
        rows = getattr(obj, "_workshop_roles", None)
        if rows is None:
            return "未分配"
        names = []
        for row in rows:
            name = row.role_profile.display_name
            if name and name not in names:
                names.append(name)
        return "、".join(names) or "未分配"


class WorkshopLocalEmployeeSerializer(serializers.Serializer):
    workshop = serializers.UUIDField()
    name = serializers.CharField(max_length=50, error_messages={"blank": "请填写姓名。", "max_length": "姓名不能超过 50 个字。"})


class WorkshopRosterSerializer(serializers.Serializer):
    hidden = serializers.BooleanField()


class WorkshopEmployeeOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Workshop
        fields = ["id", "name", "status"]
        read_only_fields = fields


class WorkshopEmployeeOptionsSerializer(serializers.Serializer):
    workshops = WorkshopEmployeeOptionSerializer(many=True)
    editable_workshops = WorkshopEmployeeOptionSerializer(many=True)


class WorkshopEmployeeOptionsResponseSerializer(serializers.Serializer):
    data = WorkshopEmployeeOptionsSerializer()


class CraftSerializer(serializers.ModelSerializer):
    craft_type_display = serializers.CharField(source="get_craft_type_display", read_only=True)
    workshop_name = serializers.CharField(source="workshop.name", read_only=True, allow_null=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    outsourcing_code_display = serializers.CharField(source="get_outsourcing_code_display", read_only=True, allow_null=True)
    operation_count = serializers.IntegerField(read_only=True, default=0)
    active_operation_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Craft
        fields = [
            "id", "craft_type", "craft_type_display", "workshop", "workshop_name", "name", "plan_category", "outsourcing_code", "outsourcing_code_display", "status",
            "status_display", "operation_count", "active_operation_count", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "craft_type_display", "workshop_name", "status_display", "operation_count",
            "active_operation_count", "outsourcing_code_display", "created_at", "updated_at",
        ]

    def validate_name(self, value):
        return _normalized_text(value, "工艺名称")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        craft_type = attrs.get("craft_type", getattr(self.instance, "craft_type", None))
        workshop = attrs.get("workshop", getattr(self.instance, "workshop", None))
        status = attrs.get("status", getattr(self.instance, "status", RecordStatus.ACTIVE))
        plan_category = attrs.get("plan_category", getattr(self.instance, "plan_category", None))
        outsourcing_code = attrs.get("outsourcing_code", getattr(self.instance, "outsourcing_code", None))
        if craft_type == CraftType.INTERNAL and workshop is None:
            raise serializers.ValidationError({"workshop": "厂内工艺必须选择车间。"})
        if craft_type == CraftType.EXTERNAL and workshop is not None:
            raise serializers.ValidationError({"workshop": "厂外工艺不能填写车间。"})
        if craft_type == CraftType.EXTERNAL and attrs.get("plan_category", getattr(self.instance, "plan_category", None)):
            raise serializers.ValidationError({"plan_category": "厂外工艺不能映射厂内计划。"})
        if plan_category == PlanCategory.METAL and (
            workshop is None or workshop.name != METAL_WORKSHOP_NAME
        ):
            raise serializers.ValidationError({"plan_category": "金工计划只能映射金工车间的工艺。"})
        if craft_type == CraftType.INTERNAL and outsourcing_code:
            raise serializers.ValidationError({"outsourcing_code": "厂内工艺不能绑定委外业务编码。"})
        if self.instance and (
            craft_type != self.instance.craft_type or outsourcing_code != self.instance.outsourcing_code
        ):
            if self.instance.outsourcing_factories.exists() or self.instance.tube_outsourcing_orders.exists():
                raise serializers.ValidationError({"outsourcing_code": "已用于委外业务的工艺不能修改类型或委外编码。"})
        if status == RecordStatus.ACTIVE and workshop and workshop.status != RecordStatus.ACTIVE:
            raise serializers.ValidationError({"workshop": "启用工艺不能关联已停用车间。"})
        return attrs


class OperationSerializer(serializers.ModelSerializer):
    operation_number = serializers.CharField(required=False, allow_blank=True, default="")
    product_name = serializers.CharField(required=False, allow_blank=True, default="")
    craft_name = serializers.CharField(source="craft.name", read_only=True)
    craft_type = serializers.CharField(source="craft.craft_type", read_only=True)
    craft_type_display = serializers.CharField(source="craft.get_craft_type_display", read_only=True)
    workshop = serializers.UUIDField(source="craft.workshop_id", read_only=True, allow_null=True)
    workshop_name = serializers.CharField(source="craft.workshop.name", read_only=True, allow_null=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    reporting_unit_name = serializers.CharField(source="reporting_unit.unit_name", read_only=True, allow_null=True)

    class Meta:
        model = Operation
        fields = [
            "id", "operation_number", "product_name", "craft", "craft_name", "craft_type",
            "craft_type_display", "workshop", "workshop_name", "name", "reporting_unit", "reporting_unit_name",
            "status", "status_display", "unit_price", "times_per_product",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "craft_name", "craft_type", "unit_price", "times_per_product", "craft_type_display", "workshop", "workshop_name",
            "reporting_unit_name", "status_display", "created_at", "updated_at",
        ]

    def validate_operation_number(self, value):
        value = str(value or "").strip()
        return value.upper() if value else ""

    def validate_product_name(self, value):
        return str(value or "").strip()

    def validate_name(self, value):
        return _normalized_text(value, "工序名称")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance and "operation_number" in attrs and attrs["operation_number"] not in {"", self.instance.operation_number}:
            raise serializers.ValidationError({"operation_number": "工序编号由系统维护，不能修改。"})
        if self.instance and not attrs.get("operation_number"):
            attrs.pop("operation_number", None)
        craft = attrs.get("craft", getattr(self.instance, "craft", None))
        status = attrs.get("status", getattr(self.instance, "status", RecordStatus.ACTIVE))
        if status == RecordStatus.ACTIVE and craft and craft.status != RecordStatus.ACTIVE:
            raise serializers.ValidationError({"craft": "启用工序不能关联已停用工艺。"})
        product_name = attrs.get("product_name", getattr(self.instance, "product_name", "")).strip()
        is_metal_workshop = (
            craft
            and craft.workshop
            and craft.workshop.name == METAL_WORKSHOP_NAME
        )
        if is_metal_workshop:
            attrs["product_name"] = ""
        elif not product_name:
            raise serializers.ValidationError({"product_name": "非金工工序必须填写品名。"})
        if self.instance and self.instance.wage_work_items.exists():
            if craft and craft.pk != self.instance.craft_id:
                raise serializers.ValidationError({"craft": "工序已有工价工作项，不能更换所属工艺。"})
        return attrs


class OperationSchemeCopySerializer(serializers.Serializer):
    craft = serializers.PrimaryKeyRelatedField(queryset=Craft.objects.filter(
        craft_type=CraftType.INTERNAL, status=RecordStatus.ACTIVE,
    ).exclude(workshop__name=METAL_WORKSHOP_NAME))
    source_name = serializers.CharField(max_length=200, trim_whitespace=False)
    target_name = serializers.CharField(max_length=200)

    def validate(self, attrs):
        if attrs["source_name"] == attrs["target_name"]:
            raise serializers.ValidationError({"target_name": "请输入不同的新方案名称。"})
        return attrs


class OperationSchemeCopyResultSerializer(serializers.Serializer):
    copied_count = serializers.IntegerField()


class OperationPriceSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=4, min_value=0, required=False, allow_null=True)
    times_per_product = serializers.IntegerField(min_value=1, max_value=9999, required=False, allow_null=True)


class OperationSchemeRowSerializer(OperationPriceSerializer):
    id = serializers.UUIDField(required=False, allow_null=True)
    name = serializers.CharField(max_length=150)


def _checked_rows(serializer_class, rows):
    """逐行检查，出错时说清是第几行。"""
    labels = {"name": "工序名称", "unit_price": "单价", "times_per_product": "次数"}
    checked = []
    for number, row in enumerate(rows, 1):
        serializer = serializer_class(data=row)
        if not serializer.is_valid():
            field, errors = next(iter(serializer.errors.items()))
            raise serializers.ValidationError(f"第 {number} 行{labels.get(field, '')}不对：{errors[0]}")
        checked.append(dict(serializer.validated_data))
    return checked


def _scheme_craft():
    return serializers.PrimaryKeyRelatedField(queryset=Craft.objects.filter(
        craft_type=CraftType.INTERNAL, status=RecordStatus.ACTIVE))


class OperationSchemeQuerySerializer(serializers.Serializer):
    craft = _scheme_craft()
    name = serializers.CharField(max_length=200, allow_blank=True, default="")


class OperationSchemeSaveSerializer(OperationSchemeQuerySerializer):
    version = serializers.CharField(max_length=32, allow_blank=True, default="")
    rows = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=200)

    def validate_rows(self, rows):
        rows = _checked_rows(OperationSchemeRowSerializer, rows)
        names = [row["name"] for row in rows]
        if repeated := next((name for name in names if names.count(name) > 1), None):
            raise serializers.ValidationError(f"工序“{repeated}”重复了，同一个方案里只留一行。")
        ids = [row["id"] for row in rows if row.get("id")]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("有工序重复提交，请刷新后再保存。")
        return rows


class OperationSchemePricesSerializer(serializers.Serializer):
    craft = _scheme_craft()
    rows = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=200)

    def validate_rows(self, rows):
        rows = _checked_rows(OperationPriceSerializer, rows)
        if len({row["id"] for row in rows}) != len(rows):
            raise serializers.ValidationError("同一道工序只能存一个单价。")
        return rows
