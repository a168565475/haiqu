"""业务部向外面工厂买成品的订单、合同和供应商。和工厂的物料采购完全独立，没有任何外键指过去。"""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel, UUIDPrimaryKeyModel

from .pinyin import search_pinyin


EMPLOYEE = "organizations.Employee"
FILE = "files.BusinessFile"


class OrderStatus(models.TextChoices):
    DRAFT = "DRAFT", "草稿"
    ACTIVE = "ACTIVE", "进行中"
    COMPLETED = "COMPLETED", "已完成"
    CANCELLED = "CANCELLED", "已取消"


class DeliveryKind(models.TextChoices):
    DATE = "DATE", "固定日期"
    AFTER_READY = "AFTER_READY", "条件齐后 N 天"
    BATCHES = "BATCHES", "分批"
    TEXT = "TEXT", "文字"


class PaymentTerm(models.TextChoices):
    FULL_MONTHLY = "FULL_MONTHLY", "全款月结"
    FULL_ON_DELIVERY = "FULL_ON_DELIVERY", "全款现结"
    D20_ON_DELIVERY = "D20_ON_DELIVERY", "20% 定金 + 80% 尾款现结"
    D20_MONTHLY = "D20_MONTHLY", "20% 定金 + 80% 尾款月结"
    D30_ON_DELIVERY = "D30_ON_DELIVERY", "30% 定金 + 70% 尾款现结"
    D30_MONTHLY = "D30_MONTHLY", "30% 定金 + 70% 尾款月结"
    OTHER = "OTHER", "其他"


class AttachmentUse(models.TextChoices):
    APPENDIX = "APPENDIX", "印在合同后面"
    ARCHIVE = "ARCHIVE", "只存档"
    SIGNED = "SIGNED", "正本扫描件"


class PhraseKind(models.TextChoices):
    PRODUCT = "PRODUCT", "品名"
    SPEC = "SPEC", "规格"
    NOTE = "NOTE", "产品备注"
    PACKING = "PACKING", "包装方式"


def _employee(related_name="+", null=True):
    return models.ForeignKey(EMPLOYEE, null=null, blank=null, on_delete=models.PROTECT, related_name=related_name)


def _rating(label):
    return models.PositiveSmallIntegerField(
        label, null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])


class BuyerCompany(TimeStampedModel):
    full_name = models.CharField(max_length=255, unique=True)
    short_name = models.CharField(max_length=50, blank=True)
    return_address = models.CharField("合同寄回地址和收件人", max_length=500, blank=True)
    # 公章图片，生成合同时盖在甲方那里；换了新章，以前的合同还是当时的章
    seal = models.ForeignKey(FILE, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    is_disabled = models.BooleanField(default=False)

    class Meta:
        db_table = "biz_buyer_company"
        ordering = ["full_name"]
        default_permissions = ()
        permissions = [("manage_bizsettings", "业务采购设置")]


class BizSupplier(TimeStampedModel):
    full_name = models.CharField(max_length=255, unique=True)
    short_name = models.CharField(max_length=50, blank=True)
    address = models.CharField(max_length=500, blank=True)
    contact = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=100, blank=True)
    wechat = models.CharField(max_length=100, blank=True)
    factory_area = models.CharField(max_length=100, blank=True)
    strengths = models.CharField("擅长产品", max_length=500, blank=True)
    quality = _rating("品质")
    price = _rating("价格")
    delivery = _rating("交期")
    cooperation = _rating("配合度")
    remark = models.TextField(blank=True)
    account_holder = models.CharField(max_length=255, blank=True)
    account_bank = models.CharField(max_length=255, blank=True)
    account_number = models.CharField(max_length=100, blank=True)
    recorded_by = _employee()
    recorded_by_name = models.CharField("录入采购", max_length=150, blank=True)
    pinyin = models.CharField("首字母和全拼，搜索用", max_length=1000, blank=True, editable=False)
    is_disabled = models.BooleanField(default=False)

    class Meta:
        db_table = "biz_supplier"
        ordering = ["-created_at", "-id"]
        default_permissions = ()
        permissions = [("view_bizsupplier", "查看供应商"), ("change_bizsupplier", "维护供应商"),
                       ("view_bizsupplieraccount", "查看和修改收款账户")]
        constraints = [
            models.CheckConstraint(condition=Q(**{f"{name}__isnull": True}) | Q(**{f"{name}__gte": 1, f"{name}__lte": 5}),
                                   name=f"biz_supplier_{name}_valid")
            for name in ("quality", "price", "delivery", "cooperation")
        ]

    def save(self, *args, **kwargs):
        self.pinyin = search_pinyin(self.full_name, self.short_name)
        super().save(*args, **kwargs)


class BizSupplierPhoto(TimeStampedModel):
    supplier = models.ForeignKey(BizSupplier, on_delete=models.CASCADE, related_name="photos")
    file = models.ForeignKey(FILE, on_delete=models.PROTECT, related_name="+")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "biz_supplier_photo"
        ordering = ["position", "created_at"]
        default_permissions = ()


class ContractTemplate(TimeStampedModel):
    name = models.CharField(max_length=100, unique=True)
    current_version_number = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "biz_contract_template"
        default_permissions = ()


class ContractTemplateVersion(TimeStampedModel):
    template = models.ForeignKey(ContractTemplate, on_delete=models.PROTECT, related_name="versions")
    version_number = models.PositiveIntegerField()
    content = models.JSONField()
    created_by = _employee()

    class Meta:
        db_table = "biz_contract_template_version"
        ordering = ["-version_number"]
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["template", "version_number"], name="biz_template_version_unique")]


class StaffAlias(TimeStampedModel):
    """合同上印的负责人代号；没有就印姓名。"""

    employee = models.OneToOneField(EMPLOYEE, on_delete=models.CASCADE, related_name="+")
    alias = models.CharField(max_length=30)

    class Meta:
        db_table = "biz_staff_alias"
        default_permissions = ()


class BizPhrase(TimeStampedModel):
    """录单时能直接挑的常用内容。订单上存的是文字，这里删改不影响已有的单子。"""

    kind = models.CharField(max_length=20, choices=PhraseKind.choices)
    label = models.CharField("哪一项规格", max_length=50, blank=True)
    text = models.CharField(max_length=500)
    used_count = models.PositiveIntegerField(default=0)
    # 新单子先带出来的那种包装方式
    is_default = models.BooleanField(default=False)

    class Meta:
        db_table = "biz_phrase"
        ordering = ["-is_default", "-used_count", "-created_at", "-id"]
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["kind", "label", "text"], name="biz_phrase_unique"),
            models.UniqueConstraint(fields=["kind"], condition=Q(is_default=True), name="biz_phrase_one_default"),
        ]


class BizOrder(TimeStampedModel):
    """一份合同一条。同一个订单号可以有好几家供应商，所以订单号不唯一。"""

    order_no = models.CharField(max_length=50, blank=True, db_index=True)
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.DRAFT)
    buyer = models.ForeignKey(BuyerCompany, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    supplier = models.ForeignKey(BizSupplier, null=True, blank=True, on_delete=models.PROTECT, related_name="orders")
    salesperson = _employee()
    purchaser = _employee()
    order_follower = _employee()
    inspector = _employee()
    created_by = _employee()
    signed_on = models.DateField(null=True, blank=True)
    delivery_kind = models.CharField(max_length=20, choices=DeliveryKind.choices, default=DeliveryKind.DATE)
    # 固定日期直接填；条件齐后 N 天由下面两项算出；文字交期另填一个预计日期用来倒计时
    delivery_on = models.DateField(null=True, blank=True)
    delivery_days = models.PositiveSmallIntegerField(null=True, blank=True)
    delivery_ready_on = models.DateField("条件齐全日期", null=True, blank=True)
    delivery_text = models.CharField(max_length=300, blank=True)
    payment_term = models.CharField(max_length=30, choices=PaymentTerm.choices, blank=True)
    payment_text = models.CharField(max_length=1000, blank=True)
    deposit_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    deposit_overridden = models.BooleanField(default=False)
    taxed = models.BooleanField(default=True)
    clauses = models.JSONField(default=list, blank=True)
    template_version = models.ForeignKey(ContractTemplateVersion, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    internal_note = models.TextField(blank=True)
    original_received_on = models.DateField(null=True, blank=True)
    original_version_number = models.PositiveIntegerField(null=True, blank=True)
    status_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "biz_order"
        ordering = ["-created_at", "-id"]
        default_permissions = ()
        permissions = [("view_bizorder", "查看订单"), ("change_bizorder", "新建和修改订单"),
                       ("follow_bizorder", "登记正本、完成订单")]
        indexes = [models.Index(fields=["status", "delivery_on"], name="biz_order_status_delivery"),
                   models.Index(fields=["supplier", "-created_at"], name="biz_order_supplier_recent")]
        constraints = [
            models.CheckConstraint(condition=Q(status__in=OrderStatus.values), name="biz_order_status_valid"),
            models.CheckConstraint(condition=Q(deposit_amount__isnull=True) | Q(deposit_amount__gte=0), name="biz_order_deposit_nonneg"),
        ]


class BizOrderProduct(TimeStampedModel):
    order = models.ForeignKey(BizOrder, on_delete=models.CASCADE, related_name="products")
    position = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=200, blank=True, db_index=True)
    specs = models.JSONField(default=list, blank=True)
    note = models.TextField("产品备注，进合同", blank=True)
    internal_note = models.TextField("内部备注，不进合同", blank=True)

    class Meta:
        db_table = "biz_order_product"
        ordering = ["position", "created_at"]
        default_permissions = ()


class BizOrderProductImage(TimeStampedModel):
    product = models.ForeignKey(BizOrderProduct, on_delete=models.CASCADE, related_name="images")
    file = models.ForeignKey(FILE, on_delete=models.PROTECT, related_name="+")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "biz_order_product_image"
        ordering = ["position", "created_at"]
        default_permissions = ()


class BizOrderLine(TimeStampedModel):
    product = models.ForeignKey(BizOrderProduct, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    color = models.CharField(max_length=300, blank=True)
    color_image = models.ForeignKey(FILE, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField(null=True, blank=True)
    cartons = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    # 产前样、大货样：印在合同上，不算进订单数量和件数
    is_sample = models.BooleanField(default=False)

    class Meta:
        db_table = "biz_order_line"
        ordering = ["position", "created_at"]
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=Q(quantity__isnull=True) | Q(quantity__gt=0), name="biz_order_line_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price__isnull=True) | Q(unit_price__gte=0), name="biz_order_line_price_nonneg"),
        ]


class BizOrderBatch(TimeStampedModel):
    order = models.ForeignKey(BizOrder, on_delete=models.CASCADE, related_name="batches")
    position = models.PositiveSmallIntegerField(default=0)
    delivery_on = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "biz_order_batch"
        ordering = ["position", "created_at"]
        default_permissions = ()


class BizBatchQuantity(TimeStampedModel):
    batch = models.ForeignKey(BizOrderBatch, on_delete=models.CASCADE, related_name="quantities")
    line = models.ForeignKey(BizOrderLine, on_delete=models.CASCADE, related_name="batch_quantities")
    quantity = models.PositiveIntegerField()

    class Meta:
        db_table = "biz_order_batch_quantity"
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["batch", "line"], name="biz_batch_line_unique")]


class BizOrderAttachment(TimeStampedModel):
    order = models.ForeignKey(BizOrder, on_delete=models.CASCADE, related_name="attachments")
    file = models.ForeignKey(FILE, on_delete=models.PROTECT, related_name="+")
    use = models.CharField(max_length=20, choices=AttachmentUse.choices, default=AttachmentUse.ARCHIVE)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "biz_order_attachment"
        ordering = ["position", "created_at"]
        default_permissions = ()


class BizContractVersion(TimeStampedModel):
    order = models.ForeignKey(BizOrder, on_delete=models.PROTECT, related_name="contracts")
    version_number = models.PositiveIntegerField()
    snapshot = models.JSONField()
    digest = models.CharField(max_length=64)
    created_by = _employee()

    class Meta:
        db_table = "biz_contract_version"
        ordering = ["-version_number"]
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["order", "version_number"], name="biz_contract_version_unique")]


class BizUpload(TimeStampedModel):
    """本模块上传的文件；没挂到单子上之前只有上传的人能看、能用。"""

    file = models.OneToOneField(FILE, on_delete=models.CASCADE, related_name="+")
    # 批量导入时录入的人可能不在 ERP 里
    uploaded_by = _employee()

    class Meta:
        db_table = "biz_upload"
        default_permissions = ()


class BizMutationKey(UUIDPrimaryKeyModel):
    actor_employee = _employee(null=False)
    action = models.CharField(max_length=60)
    key = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    resource_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "biz_mutation_key"
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["actor_employee", "action", "key"], name="biz_mutation_key_unique")]
