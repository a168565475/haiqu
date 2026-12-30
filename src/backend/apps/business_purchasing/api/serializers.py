from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from rest_framework import serializers

from apps.organizations.models import Employee

from ..models import (
    AttachmentUse, BizSupplier, BuyerCompany, ContractTemplateVersion, DeliveryKind, OrderStatus, PaymentKind, PaymentTerm, PhraseKind, SampleRefund,
)
from ..ledger import INVOICE_FILTERS, PAY_FILTERS
from ..permissions import ORDER_ROLES
from ..settings_services import readable_text
from ..stages import STAGES
from ..suppliers import ORDERINGS


class CleanCharField(serializers.CharField):
    def to_internal_value(self, data):
        return super().to_internal_value(readable_text(data) if isinstance(data, str) else data)


def text(limit, **options):
    return CleanCharField(max_length=limit, allow_blank=True, **{"default": "", **options})


def related(queryset, **options):
    return serializers.PrimaryKeyRelatedField(queryset=queryset, allow_null=True, **{"default": None, **options})


class SupplierWriteSerializer(serializers.Serializer):
    full_name = CleanCharField(max_length=255)
    short_name = serializers.CharField(max_length=50, allow_blank=True, required=False)
    address = serializers.CharField(max_length=500, allow_blank=True, required=False)
    contact = serializers.CharField(max_length=100, allow_blank=True, required=False)
    phone = serializers.CharField(max_length=100, allow_blank=True, required=False)
    wechat = serializers.CharField(max_length=100, allow_blank=True, required=False)
    factory_area = serializers.CharField(max_length=100, allow_blank=True, required=False)
    strengths = serializers.CharField(max_length=500, allow_blank=True, required=False)
    remark = serializers.CharField(max_length=5000, allow_blank=True, required=False)
    account_holder = serializers.CharField(max_length=255, allow_blank=True, required=False)
    account_bank = serializers.CharField(max_length=255, allow_blank=True, required=False)
    account_number = serializers.CharField(max_length=100, allow_blank=True, required=False)
    is_disabled = serializers.BooleanField(required=False)
    photo_ids = serializers.ListField(child=serializers.UUIDField(), max_length=20, required=False)

    def get_fields(self):
        fields = super().get_fields()
        for name in ("quality", "price", "delivery", "cooperation"):
            fields[name] = serializers.IntegerField(allow_null=True, required=False,
                                                    validators=[MinValueValidator(1), MaxValueValidator(5)])
        return fields


class SupplierQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
    is_disabled = serializers.BooleanField(required=False, allow_null=True, default=None)
    ordering = serializers.ChoiceField(choices=ORDERINGS, required=False)


class BuyerWriteSerializer(serializers.ModelSerializer):
    full_name = CleanCharField(max_length=255)
    seal_id = serializers.UUIDField(allow_null=True, required=False)

    class Meta:
        model = BuyerCompany
        fields = ("full_name", "short_name", "return_address", "is_disabled", "seal_id")


class TemplateWriteSerializer(serializers.Serializer):
    content = serializers.JSONField()
    base_version = serializers.IntegerField(min_value=0)


class AliasSerializer(serializers.Serializer):
    employee_id = serializers.UUIDField()
    alias = serializers.CharField(max_length=30, allow_blank=True)


class AliasesWriteSerializer(serializers.Serializer):
    aliases = AliasSerializer(many=True)


class PhraseSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=PhraseKind.choices)
    label = text(50)
    text = CleanCharField(max_length=500)
    is_default = serializers.BooleanField(default=False)


class SpecSerializer(serializers.Serializer):
    label = text(50)
    value = text(5000)


class LineSerializer(serializers.Serializer):
    id = serializers.UUIDField(allow_null=True, default=None)
    # 页面给每行起的临时编号，批次数量靠它找到是哪一行
    key = serializers.CharField(max_length=60)
    color = text(300)
    color_image_id = serializers.UUIDField(allow_null=True, default=None)
    quantity = serializers.IntegerField(min_value=1, max_value=100_000_000, allow_null=True, default=None)
    cartons = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, allow_null=True, default=None)
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=4, min_value=0, allow_null=True, default=None)
    is_sample = serializers.BooleanField(default=False)


class ProductSerializer(serializers.Serializer):
    id = serializers.UUIDField(allow_null=True, default=None)
    name = text(200)
    specs = SpecSerializer(many=True, default=list)
    note = text(5000)
    internal_note = text(5000)
    image_ids = serializers.ListField(child=serializers.UUIDField(), max_length=10, default=list)
    lines = LineSerializer(many=True, default=list)


class BatchSerializer(serializers.Serializer):
    id = serializers.UUIDField(allow_null=True, default=None)
    delivery_on = serializers.DateField(allow_null=True, default=None)
    note = text(300)
    quantities = serializers.DictField(child=serializers.IntegerField(min_value=0, max_value=100_000_000), default=dict)


class AttachmentSerializer(serializers.Serializer):
    file_id = serializers.UUIDField()
    use = serializers.ChoiceField(choices=AttachmentUse.choices, default=AttachmentUse.ARCHIVE)


class OrderWriteSerializer(serializers.Serializer):
    order_no = text(50)
    signed_on = serializers.DateField(allow_null=True, default=None)
    delivery_kind = serializers.ChoiceField(choices=DeliveryKind.choices, default=DeliveryKind.DATE)
    delivery_on = serializers.DateField(allow_null=True, default=None)
    delivery_days = serializers.IntegerField(min_value=1, max_value=999, allow_null=True, default=None)
    delivery_ready_on = serializers.DateField(allow_null=True, default=None)
    delivery_text = text(300)
    payment_term = serializers.ChoiceField(choices=PaymentTerm.choices, allow_blank=True, default="")
    payment_text = text(1000)
    deposit_overridden = serializers.BooleanField(default=False)
    deposit_amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0, allow_null=True, default=None)
    taxed = serializers.BooleanField(default=True)
    internal_note = text(5000)
    template_version = related(ContractTemplateVersion.objects.all())
    clauses = serializers.JSONField(allow_null=True, default=None)
    products = ProductSerializer(many=True, default=list)
    batches = BatchSerializer(many=True, default=list)
    attachments = AttachmentSerializer(many=True, default=list)

    def get_fields(self):
        fields = super().get_fields()
        fields["buyer"] = related(BuyerCompany.objects.all())
        fields["supplier"] = related(BizSupplier.objects.all())
        for role in ORDER_ROLES:
            fields[role] = related(Employee.objects.all())
        return fields

    def validate(self, data):
        keys = [line["key"] for product in data["products"] for line in product["lines"]]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError({"products": "颜色行重复了，请刷新后重试。"})
        if len(data["products"]) > 100 or len(keys) > 500 or len(data["batches"]) > 60:
            raise serializers.ValidationError({"products": "一张订单最多 100 个产品、500 个颜色行、60 批。"})
        if data["taxed"] is None:
            data["taxed"] = True
        return data


class OrderQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
    supplier = serializers.UUIDField(required=False)
    salesperson = serializers.UUIDField(required=False)
    order_follower = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(choices=OrderStatus.choices, required=False)
    stage = serializers.ChoiceField(choices=list(STAGES), required=False)
    original = serializers.ChoiceField(choices=["RECEIVED", "MISSING"], required=False)
    payment = serializers.ChoiceField(choices=list(PAY_FILTERS), required=False)
    invoice = serializers.ChoiceField(choices=list(INVOICE_FILTERS), required=False)
    delivery_from = serializers.DateField(required=False)
    delivery_to = serializers.DateField(required=False)


class ReasonSerializer(serializers.Serializer):
    reason = text(500)


class SignedContractSerializer(serializers.Serializer):
    file_ids = serializers.ListField(child=serializers.UUIDField(), max_length=20)


class LastPriceQuerySerializer(serializers.Serializer):
    product_name = serializers.CharField(max_length=200)
    supplier = serializers.UUIDField(required=False)
    exclude_order = serializers.UUIDField(required=False)


class UploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    kind = serializers.ChoiceField(choices=["image", "document"])


def money(**options):
    return serializers.DecimalField(max_digits=18, decimal_places=2, **options)


def file_ids():
    return serializers.ListField(child=serializers.UUIDField(), max_length=10, default=list)


class AccountSerializer(serializers.Serializer):
    holder = text(255)
    bank = text(255)
    number = CleanCharField(max_length=100)


class ApplySampleFeeSerializer(serializers.Serializer):
    note = text(500)
    account = AccountSerializer(allow_null=True, default=None)


class ApplyPaymentSerializer(ApplySampleFeeSerializer):
    kind = serializers.ChoiceField(choices=[PaymentKind.DEPOSIT, PaymentKind.BALANCE])
    amount = money(min_value=Decimal("0.01"))


class PaymentQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["PENDING", "APPROVED", "PAID", "CLOSED"], default="PENDING")
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)


class PaySerializer(serializers.Serializer):
    paid_on = serializers.DateField()
    file_ids = file_ids()


class ShipmentSerializer(serializers.Serializer):
    shipped_on = serializers.DateField()
    quantity = serializers.IntegerField(min_value=1, max_value=100_000_000)
    batch = serializers.UUIDField(allow_null=True, default=None)
    note = text(500)


class InvoiceSerializer(serializers.Serializer):
    received_on = serializers.DateField()
    amount = money(min_value=Decimal("0.01"))
    file_ids = file_ids()


class AdjustmentSerializer(serializers.Serializer):
    happened_on = serializers.DateField()
    amount = money()
    reason = CleanCharField(max_length=500)

    def validate_amount(self, value):
        if not value:
            raise serializers.ValidationError("金额不能是 0。")
        return value


class RefundSerializer(AdjustmentSerializer):
    amount = money(min_value=Decimal("0.01"))


RECORD_SERIALIZERS = {"shipment": ShipmentSerializer, "invoice": InvoiceSerializer, "adjustment": AdjustmentSerializer, "refund": RefundSerializer}


class ApproversSerializer(serializers.Serializer):
    employee_ids = serializers.ListField(child=serializers.UUIDField(), max_length=50)


class ApprovalStepsSerializer(serializers.Serializer):
    steps = serializers.ListField(child=serializers.ListField(child=serializers.UUIDField(), max_length=20), max_length=9)
    payers = serializers.ListField(child=serializers.UUIDField(), max_length=20)


class ApproveSerializer(serializers.Serializer):
    payer = serializers.UUIDField(allow_null=True, required=False, default=None)


class SampleWriteSerializer(serializers.Serializer):
    sample_no = CleanCharField(max_length=50)
    name = CleanCharField(max_length=200)
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000, allow_null=True, default=None)
    fee = money(min_value=0, allow_null=True, default=None)
    ordered_on = serializers.DateField(allow_null=True, default=None)
    due_on = serializers.DateField(allow_null=True, default=None)
    is_ordered = serializers.BooleanField(allow_null=True, default=None)
    refund = serializers.ChoiceField(choices=SampleRefund.choices, allow_blank=True, default="")
    refunded_on = serializers.DateField(allow_null=True, default=None)
    offset_order = serializers.UUIDField(allow_null=True, default=None)
    remark = text(5000)
    model_no = text(100)
    coating = text(200)
    packing = text(500)
    specification = text(5000)
    print_note = text(500)
    image_ids = file_ids()

    def get_fields(self):
        fields = super().get_fields()
        fields["supplier"] = related(BizSupplier.objects.all())
        for role in ("purchaser", "salesperson"):
            fields[role] = related(Employee.objects.all())
        return fields


class SampleQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
    supplier = serializers.UUIDField(required=False)
    purchaser = serializers.UUIDField(required=False)
    salesperson = serializers.UUIDField(required=False)
    ordered = serializers.ChoiceField(choices=["YES", "NO", "OPEN"], required=False)
    refund = serializers.ChoiceField(choices=[value for value in SampleRefund.values if value], required=False)
    fee = serializers.ChoiceField(choices=["UNPAID", "PAID"], required=False)


class ApprovalFormSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    client_id = serializers.CharField(allow_blank=True, max_length=100)
    secret = serializers.CharField(required=False, default="", allow_blank=True, max_length=200, write_only=True)
    process_code = serializers.CharField(allow_blank=True, max_length=100)
    mapping = serializers.DictField(child=serializers.DictField(), default=dict)


class DingPersonSerializer(serializers.Serializer):
    employee_id = serializers.UUIDField()
    mobile = serializers.RegexField(r"^(1\d{10}|\+\d{1,4}-\d{5,15})$", allow_blank=True, default="", error_messages={"invalid": "手机号不对，要 11 位数字。"})

    def validate_employee_id(self, value):
        if not Employee.objects.filter(pk=value, archived_at__isnull=True).exists():
            raise serializers.ValidationError("有员工不存在，请刷新后重试。")
        return value


class DingPeopleSerializer(serializers.Serializer):
    people = DingPersonSerializer(many=True, max_length=200)


class RobotSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    webhook = serializers.CharField(required=False, allow_blank=True, max_length=500, write_only=True)
    secret = serializers.CharField(required=False, allow_blank=True, max_length=300, write_only=True)


class ReminderRuleSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    delivery_days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=90), min_length=1, max_length=10)
    invoice_days = serializers.IntegerField(min_value=0, max_value=60)
