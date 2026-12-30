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
    SIGNED = "SIGNED", "盖章合同"


class ReviewStatus(models.TextChoices):
    """供应商盖过章的合同，业务部经理审没审。换一版合同就从头来。"""

    NONE = "", "还没交审核"
    PENDING = "PENDING", "待审核"
    APPROVED = "APPROVED", "审核通过"
    REJECTED = "REJECTED", "审核退回"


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
    review = models.CharField(max_length=20, choices=ReviewStatus.choices, default=ReviewStatus.NONE, blank=True)
    review_sent_by = _employee()
    review_sent_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = _employee()
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_reason = models.CharField("退回原因", max_length=500, blank=True)
    # 从哪份旧 Excel 合同导进来的；自己录的是空的
    imported_from = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "biz_order"
        ordering = ["-created_at", "-id"]
        default_permissions = ()
        permissions = [("view_bizorder", "查看订单"), ("change_bizorder", "新建和修改订单"),
                       ("follow_bizorder", "选供应商、上传盖章合同、完成订单")]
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
    # 盖章合同是哪一版的；别的附件是空的
    contract_version = models.PositiveIntegerField(null=True, blank=True)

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


class PaymentKind(models.TextChoices):
    DEPOSIT = "DEPOSIT", "定金"
    BALANCE = "BALANCE", "尾款"
    SAMPLE = "SAMPLE", "样品费"


class PaymentStatus(models.TextChoices):
    PENDING = "PENDING", "等审批"
    APPROVED = "APPROVED", "等付款"
    PAID = "PAID", "已付款"
    REJECTED = "REJECTED", "已退回"
    WITHDRAWN = "WITHDRAWN", "已撤回"


class AdjustmentKind(models.TextChoices):
    ADJUST = "ADJUST", "扣款加款"
    REFUND = "REFUND", "供应商退款"
    SAMPLE_OFFSET = "SAMPLE_OFFSET", "样品费抵货款"


class SampleRefund(models.TextChoices):
    NONE = "", "还没定"
    WAITING = "WAITING", "待退"
    REFUNDED = "REFUNDED", "已退"
    OFFSET = "OFFSET", "抵货款"
    NOT_NEEDED = "NOT_NEEDED", "不用退"


class BizApprover(TimeStampedModel):
    """付款一级一级批：step 从 1 起，同一级里任一人批就到下一级。step 是 0 的不批，是批完以后付款的人。"""

    employee = models.ForeignKey(EMPLOYEE, on_delete=models.CASCADE, related_name="+")
    step = models.PositiveSmallIntegerField(default=1)

    class Meta:
        db_table = "biz_approver"
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["step", "employee"], name="biz_approver_once_a_step")]


class BizReviewer(TimeStampedModel):
    """谁审盖章合同，任一人通过就行；超级管理员也能审。"""

    employee = models.OneToOneField(EMPLOYEE, on_delete=models.CASCADE, related_name="+")

    class Meta:
        db_table = "biz_reviewer"
        default_permissions = ()


def default_delivery_days():
    return [7, 3, 0]


class BizReminderRule(TimeStampedModel):
    """提醒设置，只有一条。默认关着，在采购设置里打开。"""

    enabled = models.BooleanField(default=False)
    delivery_days = models.JSONField("交期前几天提醒", default=default_delivery_days)
    invoice_days = models.PositiveSmallIntegerField("出货后几天开始催发票", default=3)
    last_run_on = models.DateField(null=True, blank=True)
    previous_run_on = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "biz_reminder_rule"
        default_permissions = ()


class BizSample(TimeStampedModel):
    """一条是一家供应商的一个样品。编号会重复：同一个样品单能找好几家打样。"""

    sample_no = models.CharField(max_length=50, db_index=True)
    supplier = models.ForeignKey(BizSupplier, null=True, blank=True, on_delete=models.PROTECT, related_name="samples")
    purchaser = _employee()
    salesperson = _employee()
    created_by = _employee()
    name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField(null=True, blank=True)
    fee = models.DecimalField("样品费，0 是免费", max_digits=18, decimal_places=2, null=True, blank=True)
    ordered_on = models.DateField("下单日期", null=True, blank=True)
    due_on = models.DateField("样品交期", null=True, blank=True)
    # 是否下单：空是还没定
    is_ordered = models.BooleanField(null=True, blank=True)
    refund = models.CharField(max_length=20, choices=SampleRefund.choices, blank=True, default="")
    # 哪天变成“待退”，提醒从这天算
    refund_due_on = models.DateField(null=True, blank=True)
    refunded_on = models.DateField(null=True, blank=True)
    remark = models.TextField("异常情况说明", blank=True)
    # 下面几项只印在给工厂的样品生产任务单上
    model_no = models.CharField("产品型号", max_length=100, blank=True)
    coating = models.CharField("喷塑颜色", max_length=200, blank=True)
    packing = models.CharField("包装", max_length=500, blank=True)
    specification = models.TextField("规格说明", blank=True)
    print_note = models.CharField("印在单子上的备注", max_length=500, blank=True)
    images = models.ManyToManyField(FILE, related_name="+", db_table="biz_sample_image")

    class Meta:
        db_table = "biz_sample"
        ordering = ["-created_at", "-id"]
        default_permissions = ()
        constraints = [models.CheckConstraint(condition=Q(fee__isnull=True) | Q(fee__gte=0), name="biz_sample_fee_nonneg")]


class BizPayment(TimeStampedModel):
    """一次付款申请。退回、撤回后再申请是新的一条。"""

    kind = models.CharField(max_length=20, choices=PaymentKind.choices)
    status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    order = models.ForeignKey(BizOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    sample = models.ForeignKey(BizSample, null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    note = models.CharField(max_length=500, blank=True)
    # 申请时该提醒审批人的话，比如正本还没收到
    warnings = models.JSONField(default=list, blank=True)
    # 申请时的收款账户，以后改了供应商资料也不影响这一笔
    payee = models.JSONField(default=dict)
    # 用哪家公司付，审批的人定；不一定是合同上的购货单位
    payer = models.ForeignKey(BuyerCompany, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    step = models.PositiveSmallIntegerField("批到第几级", default=1)
    applied_by = _employee(null=False)
    # 走哪种审批；接了钉钉，在途的照旧走原来的
    channel = models.CharField(max_length=20, default="ERP")
    external_id = models.CharField(max_length=100, blank=True)
    decided_by = _employee()
    decided_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField("退回原因", max_length=500, blank=True)
    paid_on = models.DateField(null=True, blank=True)
    paid_by = _employee()
    receipts = models.ManyToManyField(FILE, related_name="+", db_table="biz_payment_receipt")

    class Meta:
        db_table = "biz_payment"
        ordering = ["-created_at", "-id"]
        default_permissions = ()
        permissions = [("pay_bizpayment", "登记付款和供应商退款")]
        indexes = [models.Index(fields=["status", "-created_at"], name="biz_payment_status_recent")]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="biz_payment_amount_positive"),
            models.CheckConstraint(condition=Q(kind="SAMPLE", sample__isnull=False, order__isnull=True)
                                   | Q(kind__in=["DEPOSIT", "BALANCE"], order__isnull=False, sample__isnull=True),
                                   name="biz_payment_one_source"),
            models.CheckConstraint(condition=Q(status="PAID", paid_on__isnull=False) | (~Q(status="PAID") & Q(paid_on__isnull=True)),
                                   name="biz_payment_paid_on"),
            models.UniqueConstraint(fields=["sample"], condition=Q(status__in=["PENDING", "APPROVED", "PAID"]), name="biz_payment_one_per_sample"),
        ]


class BizPaymentDecision(TimeStampedModel):
    """每一级谁批的、什么时候批的。"""

    payment = models.ForeignKey(BizPayment, on_delete=models.CASCADE, related_name="decisions")
    step = models.PositiveSmallIntegerField()
    employee = _employee()
    approved = models.BooleanField()
    reason = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "biz_payment_decision"
        ordering = ["created_at", "id"]
        default_permissions = ()


class BizShipment(TimeStampedModel):
    order = models.ForeignKey(BizOrder, on_delete=models.PROTECT, related_name="shipments")
    batch = models.ForeignKey(BizOrderBatch, null=True, blank=True, on_delete=models.PROTECT, related_name="shipments")
    shipped_on = models.DateField()
    quantity = models.PositiveIntegerField()
    note = models.CharField(max_length=500, blank=True)
    created_by = _employee()

    class Meta:
        db_table = "biz_shipment"
        ordering = ["shipped_on", "created_at"]
        default_permissions = ()
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="biz_shipment_quantity_positive")]


class BizInvoice(TimeStampedModel):
    order = models.ForeignKey(BizOrder, on_delete=models.PROTECT, related_name="invoices")
    received_on = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    files = models.ManyToManyField(FILE, related_name="+", db_table="biz_invoice_file")
    created_by = _employee()

    class Meta:
        db_table = "biz_invoice"
        ordering = ["received_on", "created_at"]
        default_permissions = ()
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="biz_invoice_amount_positive")]


class BizAdjustment(TimeStampedModel):
    """改变这张订单该付多少的：扣款是负数，加款是正数；供应商退回来的钱记正数。"""

    order = models.ForeignKey(BizOrder, on_delete=models.PROTECT, related_name="adjustments")
    kind = models.CharField(max_length=20, choices=AdjustmentKind.choices, default=AdjustmentKind.ADJUST)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    happened_on = models.DateField()
    reason = models.CharField(max_length=500)
    sample = models.OneToOneField(BizSample, null=True, blank=True, on_delete=models.PROTECT, related_name="offset")
    created_by = _employee()

    class Meta:
        db_table = "biz_adjustment"
        ordering = ["happened_on", "created_at"]
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=~Q(amount=0), name="biz_adjustment_amount_nonzero"),
            models.CheckConstraint(condition=Q(kind="SAMPLE_OFFSET", sample__isnull=False, amount__lt=0)
                                   | Q(kind="REFUND", sample__isnull=True, amount__gt=0)
                                   | Q(kind="ADJUST", sample__isnull=True), name="biz_adjustment_kind_valid"),
        ]


class BizRobot(TimeStampedModel):
    """钉钉群机器人，只有一条。地址和密钥加密存，不回显；本机同步正式站数据时会被清空。"""

    enabled = models.BooleanField(default=False)
    webhook_ciphertext = models.TextField(blank=True)
    secret_ciphertext = models.TextField(blank=True)

    class Meta:
        db_table = "biz_robot"
        default_permissions = ()


class RobotEvent(models.TextChoices):
    APPLY = "APPLY", "申请"
    PAID = "PAID", "付了"
    WITHDRAWN = "WITHDRAWN", "撤回"


class RobotMessageStatus(models.TextChoices):
    PENDING = "PENDING", "等发送"
    SENDING = "SENDING", "正在发"
    SENT = "SENT", "发出去了"
    FAILED = "FAILED", "没发出去"


class BizRobotMessage(TimeStampedModel):
    """要发到群里的一条。内容在申请那一刻定下来；样品单删了，撤回的消息照样要发。"""

    payment = models.ForeignKey(BizPayment, null=True, blank=True, on_delete=models.SET_NULL, related_name="robot_messages")
    event = models.CharField(max_length=20, choices=RobotEvent.choices)
    title = models.CharField(max_length=200)
    body = models.TextField()
    link = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=20, choices=RobotMessageStatus.choices, default=RobotMessageStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "biz_robot_message"
        ordering = ["created_at", "id"]
        default_permissions = ()
        indexes = [models.Index(fields=["status", "created_at"], name="biz_robot_message_queue")]


class BizApprovalForm(TimeStampedModel):
    """货款走客户自己的钉钉审批，只有一条：用哪个应用、哪张审批单、每个格子填什么。"""

    enabled = models.BooleanField(default=False)
    client_id = models.CharField(max_length=100, blank=True)
    secret_ciphertext = models.TextField(blank=True)
    process_code = models.CharField("审批单的模板编号", max_length=100, blank=True)
    form_name = models.CharField(max_length=200, blank=True)
    # 从钉钉读来的格子，和每个格子填 ERP 的什么
    fields = models.JSONField(default=list, blank=True)
    mapping = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "biz_approval_form"
        default_permissions = ()


class BizDingPerson(TimeStampedModel):
    """申请人在钉钉里是谁。按手机号去钉钉查，查到了记下来。"""

    employee = models.OneToOneField("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    mobile = models.CharField(max_length=30)
    ding_user = models.CharField(max_length=100, blank=True)
    ding_department = models.CharField(max_length=50, blank=True)

    class Meta:
        db_table = "biz_ding_person"
        default_permissions = ()


class ApprovalStatus(models.TextChoices):
    WAITING = "WAITING", "等着发到钉钉"
    SENDING = "SENDING", "正在发"
    RUNNING = "RUNNING", "钉钉审批中"
    FINISHED = "FINISHED", "有结果了"
    FAILED = "FAILED", "没发成"


class BizApproval(TimeStampedModel):
    """一笔付款在钉钉里的那张审批单。填什么在申请那一刻定下来；订单删了，还没撤掉的照样去撤。"""

    payment = models.OneToOneField(BizPayment, null=True, blank=True, on_delete=models.SET_NULL, related_name="approval")
    status = models.CharField(max_length=20, choices=ApprovalStatus.choices, default=ApprovalStatus.WAITING)
    process_code = models.CharField(max_length=100)
    applicant = _employee(null=False)
    # 要填的格子 [{"name", "value"}]；联系人、部门两种格子发的时候才知道填什么
    values = models.JSONField(default=list)
    instance_id = models.CharField(max_length=100, blank=True)
    # 上次发完没等到回答：先去钉钉查有没有这张，没有再发，免得批两张
    unsure_since = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "biz_approval"
        ordering = ["created_at", "id"]
        default_permissions = ()
        indexes = [models.Index(fields=["status", "created_at"], name="biz_approval_queue")]
        constraints = [models.UniqueConstraint(fields=["instance_id"], condition=~Q(instance_id=""), name="biz_approval_instance_unique")]
