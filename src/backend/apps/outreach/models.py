"""获客线索、开发信模板、序列与草稿。

自成一体（DECISIONS D7）：不依赖 ERP 的 customers / inquiries / crm 模块，只依赖员工。
"""
import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import ArchivableModel, TimeStampedModel, country_code_validator

from .guided_options import default_presets
from .normalization import normalize_company_name, normalize_domain, normalize_email

# ── 线索 ──────────────────────────────────────────────


class CompanyType(models.TextChoices):
    UNKNOWN = "UNKNOWN", "待判断"
    BRAND = "BRAND", "品牌商"
    IMPORTER = "IMPORTER", "进口商"
    DISTRIBUTOR = "DISTRIBUTOR", "分销商"
    RETAILER = "RETAILER", "零售商"
    ECOMMERCE = "ECOMMERCE", "电商卖家"
    MANUFACTURER = "MANUFACTURER", "制造商"
    OTHER = "OTHER", "其他"


class VerifyStatus(models.TextChoices):
    PENDING = "PENDING", "排队中"
    RUNNING = "RUNNING", "核验中"
    DONE = "DONE", "已核验"
    FAILED = "FAILED", "核验失败"


class GradeSource(models.TextChoices):
    RULE = "RULE", "规则"
    AI = "AI", "AI"
    MANUAL = "MANUAL", "人工"


class LeadGrade(models.TextChoices):
    A = "A", "A"
    B = "B", "B"
    C = "C", "C"
    D = "D", "D"
    E = "E", "E"
    EXCLUDE = "EXCLUDE", "排除"


class LeadStatus(models.TextChoices):
    NEW = "NEW", "新线索"
    RESEARCHING = "RESEARCHING", "调研中"
    READY = "READY", "可开发"
    IN_SEQUENCE = "IN_SEQUENCE", "开发中"
    REPLIED = "REPLIED", "已回复"
    PAUSED = "PAUSED", "暂停"
    DISQUALIFIED = "DISQUALIFIED", "不开发"


class UnfitReason(models.TextChoices):
    """标「不合适」的原因（M8）。"""
    PEER = "PEER", "同行工厂"
    TOO_SMALL = "TOO_SMALL", "规模太小"
    UNRELATED = "UNRELATED", "不卖相关产品"
    COOPERATING = "COOPERATING", "已在合作"
    OTHER = "OTHER", "其他"


class LetterStage(models.TextChoices):
    """线索公司的开发信进度（按这家公司的联系人、开发信、发信、回信算出来，不存库）。"""
    QUEUED = "QUEUED", "排队中"
    RESEARCHING = "RESEARCHING", "背调中"
    GENERATING = "GENERATING", "生成中"
    FAILED = "FAILED", "生成失败"
    GENERATED = "GENERATED", "已生成开发信"
    SENT = "SENT", "已发送开发信"
    REPLIED = "REPLIED", "已收到回复"
    UNDELIVERED = "UNDELIVERED", "没发成"
    NO_EMAIL = "NO_EMAIL", "没有邮箱"


class GenerateStep(models.TextChoices):
    """批量生成开发信时，正在做的那家做到哪一步。"""
    RESEARCH = "RESEARCH", "背调中"
    WRITE = "WRITE", "生成中"


def source_pair_constraints(prefix: str):
    """来源系统与外部编号要么都空、要么都填；都填时唯一（保证旧数据可重复导入）。"""

    return [
        models.CheckConstraint(
            condition=Q(source_system="", external_id="") | (~Q(source_system="") & ~Q(external_id="")),
            name=f"{prefix}_source_pair_consistent",
        ),
        models.UniqueConstraint(
            fields=["source_system", "external_id"],
            condition=~Q(source_system="") & ~Q(external_id=""),
            name=f"{prefix}_external_source_uniq",
        ),
    ]


class LeadCompany(ArchivableModel):
    name = models.CharField(max_length=250)
    normalized_name = models.CharField(max_length=250, db_index=True, editable=False)
    website_url = models.CharField(max_length=500, blank=True)
    website_domain = models.CharField(max_length=253, blank=True, editable=False)
    country_code = models.CharField(max_length=2, blank=True, validators=[country_code_validator])
    company_type = models.CharField(max_length=20, choices=CompanyType.choices, default=CompanyType.UNKNOWN)
    product_categories = models.JSONField(default=list, blank=True)
    grade = models.CharField(max_length=10, choices=LeadGrade.choices, blank=True)
    grade_reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=LeadStatus.choices, default=LeadStatus.NEW)
    owner_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT,
        related_name="outreach_companies",
    )
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)
    # 成交后关联 ERP 客户时再用；只存编号，不建外键（D7）。
    erp_customer_ref = models.CharField(max_length=100, blank=True)
    social_links = models.JSONField(default=dict, blank=True)  # {linkedin|facebook|instagram: {url, source}}
    notes = models.TextField(blank=True)
    legacy_source_data = models.JSONField(default=dict, blank=True)
    # 哪一次导入建的（M5）；页面新建的为空。
    import_batch = models.ForeignKey("ImportBatch", null=True, blank=True, on_delete=models.SET_NULL, related_name="companies")
    # 来源渠道（M5-T7）：自动搜索、XFindly 导出、展会名单……用来统计哪个来源效果好。
    source_channel = models.ForeignKey("SearchChannel", null=True, blank=True, on_delete=models.SET_NULL, related_name="companies")
    # 官网核验（M5）：读官网 → 证据 → 公司类型、品类、建议分级。人工定过的分级（grade_source=MANUAL）不被覆盖。
    grade_source = models.CharField(max_length=10, choices=GradeSource.choices, blank=True)
    verify_status = models.CharField(max_length=10, choices=VerifyStatus.choices, blank=True)
    verify_requested_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    online_research_at = models.DateTimeField(null=True, blank=True)  # 上次网上背调（亚马逊、差评、领英）的时间
    verify_error = models.CharField(max_length=300, blank=True)
    verify_result = models.JSONField(default=dict, blank=True)
    # 100 分评分（M7-T4）：有证据的维度得分之和、这些维度的满分之和；明细在 verify_result["score"]。
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    score_max = models.PositiveSmallIntegerField(null=True, blank=True)
    # 标了「不合适」（M8，见 unfit.py）：状态变成「不开发」，不再写开发信；恢复时清空。
    unfit_reason = models.CharField(max_length=20, choices=UnfitReason.choices, blank=True)
    unfit_note = models.CharField(max_length=100, blank=True)
    unfit_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    unfit_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "outreach_lead_company"
        ordering = ["name"]
        constraints = [
            *source_pair_constraints("outreach_company"),
            models.CheckConstraint(condition=Q(company_type__in=CompanyType.values), name="outreach_company_type_valid"),
            models.CheckConstraint(condition=Q(grade="") | Q(grade__in=LeadGrade.values), name="outreach_company_grade_valid"),
            models.CheckConstraint(condition=Q(status__in=LeadStatus.values), name="outreach_company_status_valid"),
            models.UniqueConstraint(
                fields=["website_domain"],
                condition=~Q(website_domain="") & Q(archived_at__isnull=True),
                name="outreach_company_domain_active_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["owner_employee", "status"], name="outreach_company_owner_idx"),
        ]

    def save(self, *args, **kwargs):
        self.normalized_name = normalize_company_name(self.name)
        self.website_domain = normalize_domain(self.website_url)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class EmailStatus(models.TextChoices):
    UNVERIFIED = "UNVERIFIED", "没验过"
    VALID = "VALID", "有效"
    RISKY = "RISKY", "有风险"
    INVALID = "INVALID", "无效"


SITE_CHECK = "官网核对"  # email_verified_by 写这个：AI 给的邮箱，去官网核过，没核到


class LeadContact(ArchivableModel):
    company = models.ForeignKey(LeadCompany, on_delete=models.PROTECT, related_name="contacts")
    full_name = models.CharField(max_length=150, blank=True)
    title = models.CharField(max_length=150, blank=True)
    email = models.CharField(max_length=254, blank=True)
    email_normalized = models.CharField(max_length=254, blank=True, db_index=True, editable=False)
    email_status = models.CharField(max_length=20, choices=EmailStatus.choices, default=EmailStatus.UNVERIFIED)
    phone = models.CharField(max_length=80, blank=True)
    whatsapp = models.CharField(max_length=80, blank=True)
    linkedin_url = models.CharField(max_length=500, blank=True)
    # 邮箱检查（M5）：格式、域名能否收信（MX）、一次性邮箱；info@ 这类通用邮箱单独标出，不算无效。
    email_checked_at = models.DateTimeField(null=True, blank=True)
    email_check_detail = models.CharField(max_length=200, blank=True)
    # 逐个邮箱验过的渠道代号（XFindly 等）；空 = 只查过域名。有值时重新核验官网不覆盖它的结果，除非域名收不了信。
    email_verified_by = models.CharField(max_length=50, blank=True)
    is_generic_email = models.BooleanField(default=False)
    # 批量生成开发信（M5）：后台排队生成，失败原因记在这里。
    generate_status = models.CharField(max_length=10, choices=VerifyStatus.choices, blank=True)
    generate_requested_at = models.DateTimeField(null=True, blank=True)
    generate_requested_by = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    generate_error = models.CharField(max_length=300, blank=True)
    generate_first = models.BooleanField(default=False)  # 单个点「生成开发信」的：排在批量前面
    generate_step = models.CharField(max_length=10, choices=GenerateStep.choices, blank=True)
    generate_options = models.JSONField(default=dict, blank=True)  # 超级开发信的指令（M10）；空 = 标准五封
    is_decision_maker = models.BooleanField(default=False)
    language_code = models.CharField(max_length=20, blank=True)
    timezone_name = models.CharField(max_length=64, blank=True)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)
    notes = models.TextField(blank=True)
    legacy_source_data = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "outreach_lead_contact"
        constraints = [
            *source_pair_constraints("outreach_contact"),
            models.CheckConstraint(condition=Q(email_status__in=EmailStatus.values), name="outreach_contact_email_status_valid"),
            models.UniqueConstraint(
                fields=["company", "email_normalized"],
                condition=~Q(email_normalized="") & Q(archived_at__isnull=True),
                name="outreach_contact_company_email_uniq",
            ),
        ]

    def save(self, *args, **kwargs):
        self.email_normalized = normalize_email(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.full_name or self.email


class EvidenceSource(models.TextChoices):
    WEBSITE = "WEBSITE", "官网"
    SEARCH_SNIPPET = "SEARCH_SNIPPET", "搜索摘要"
    XFINDLY = "XFINDLY", "XFindly"
    ONLINE = "ONLINE", "网上背调"
    MANUAL = "MANUAL", "人工"
    LEGACY = "LEGACY", "旧系统"


class Evidence(TimeStampedModel):
    company = models.ForeignKey(LeadCompany, on_delete=models.PROTECT, related_name="evidence")
    source_type = models.CharField(max_length=20, choices=EvidenceSource.choices)
    url = models.CharField(max_length=1000, blank=True)
    excerpt = models.TextField()
    retrieved_at = models.DateTimeField()

    class Meta:
        db_table = "outreach_evidence"
        constraints = [
            models.CheckConstraint(condition=Q(source_type__in=EvidenceSource.values), name="outreach_evidence_source_valid"),
        ]
        indexes = [models.Index(fields=["company", "-retrieved_at"], name="outreach_evidence_company_idx")]


class NeedStatus(models.TextChoices):
    INFERRED = "INFERRED", "推断"
    CONFIRMED = "CONFIRMED", "已确认"


class CompanyResearch(TimeStampedModel):
    company = models.ForeignKey(LeadCompany, on_delete=models.PROTECT, related_name="research")
    summary = models.JSONField(default=dict)
    need_status = models.CharField(max_length=20, choices=NeedStatus.choices, default=NeedStatus.INFERRED)
    evidence_ids = models.JSONField(default=list, blank=True)
    model_name = models.CharField(max_length=100, blank=True)
    prompt_version = models.CharField(max_length=50, blank=True)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "outreach_company_research"
        constraints = [
            models.CheckConstraint(condition=Q(need_status__in=NeedStatus.values), name="outreach_research_need_valid"),
        ]
        indexes = [models.Index(fields=["company", "-expires_at"], name="outreach_research_company_idx")]


# ── 模板 ──────────────────────────────────────────────


class TemplateSet(TimeStampedModel):
    version = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=150)
    day_offsets = models.JSONField(default=list)
    is_active = models.BooleanField(default=False)
    approved_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    # 示例模板：只用于开发测试，生产环境不能审定、不能启用。
    is_sample = models.BooleanField(default=False)

    class Meta:
        db_table = "outreach_template_set"
        permissions = [("approve_templateset", "审定和启用开发信模板")]
        constraints = [
            models.UniqueConstraint(fields=["is_active"], condition=Q(is_active=True), name="outreach_template_one_active"),
        ]

    def __str__(self):
        return self.version


class LetterVariant(models.TextChoices):
    STANDARD = "STANDARD", "标准版"
    EXPLORATORY = "EXPLORATORY", "询问版"


class TemplateLetter(TimeStampedModel):
    template_set = models.ForeignKey(TemplateSet, on_delete=models.PROTECT, related_name="letters")
    step_number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    language_code = models.CharField(max_length=20)
    variant = models.CharField(max_length=20, choices=LetterVariant.choices, default=LetterVariant.STANDARD)
    subject = models.CharField(max_length=250)
    body = models.TextField()
    emphasis = models.JSONField(default=list, blank=True)
    # 中文对照（只给审核人看，不发出去）：AI 翻译一次后缓存；原文变了（source_hash 不同）就重新翻译。
    subject_zh = models.CharField(max_length=250, blank=True)
    body_zh = models.TextField(blank=True)
    zh_source_hash = models.CharField(max_length=32, blank=True)
    approved_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "outreach_template_letter"
        constraints = [
            models.CheckConstraint(condition=Q(step_number__gte=1, step_number__lte=5), name="outreach_letter_step_range"),
            models.CheckConstraint(condition=Q(variant__in=LetterVariant.values), name="outreach_letter_variant_valid"),
            models.UniqueConstraint(
                fields=["template_set", "step_number", "language_code", "variant"],
                name="outreach_letter_uniq",
            ),
        ]


# ── 序列与草稿 ─────────────────────────────────────────


class SequenceStatus(models.TextChoices):
    DRAFTING = "DRAFTING", "生成中"
    PENDING_REVIEW = "PENDING_REVIEW", "待审核"
    ACTIVE = "ACTIVE", "进行中"
    PAUSED = "PAUSED", "暂停"
    COMPLETED = "COMPLETED", "已完成"
    STOPPED = "STOPPED", "已停止"
    LEGACY_ACTIVE = "LEGACY_ACTIVE", "旧系统进行中"


# 这些状态下，同一收件邮箱只能有一条序列。
OPEN_SEQUENCE_STATUSES = (
    SequenceStatus.DRAFTING,
    SequenceStatus.PENDING_REVIEW,
    SequenceStatus.ACTIVE,
    SequenceStatus.PAUSED,
    SequenceStatus.LEGACY_ACTIVE,
)


class SequenceKind(models.TextChoices):
    STANDARD = "STANDARD", "标准开发信"
    SUPER = "SUPER", "超级开发信"


class Sequence(TimeStampedModel):
    kind = models.CharField(max_length=10, choices=SequenceKind.choices, default=SequenceKind.STANDARD)
    contact = models.ForeignKey(LeadContact, on_delete=models.PROTECT, related_name="sequences")
    owner_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="outreach_sequences",
    )
    mailbox = models.ForeignKey("mailer.Mailbox", null=True, blank=True, on_delete=models.PROTECT, related_name="sequences")
    template_set = models.ForeignKey(TemplateSet, null=True, blank=True, on_delete=models.PROTECT, related_name="sequences")
    to_email = models.CharField(max_length=254)
    language_code = models.CharField(max_length=20, blank=True)
    # 按对方国家 AI 翻好的版本（每封信的 subject_local / body_local）；空 = 不用翻（英文国家或模板本身就是这个语言）
    local_language = models.CharField(max_length=10, blank=True)
    send_english = models.BooleanField(default=False)  # 业务员选了发英文版
    status = models.CharField(max_length=20, choices=SequenceStatus.choices, default=SequenceStatus.DRAFTING)
    stop_reason = models.CharField(max_length=250, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)
    # 生成过程：填空值、中文值、引用的证据、用标准版还是询问版、检查发现的问题、AI 说明（审核页面展示）。
    generation = models.JSONField(default=dict, blank=True)
    reviewed_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "outreach_sequence"
        permissions = [("review_all_sequences", "查看和审核所有业务员的开发信")]
        constraints = [
            *source_pair_constraints("outreach_sequence"),
            models.CheckConstraint(condition=Q(status__in=SequenceStatus.values), name="outreach_sequence_status_valid"),
            models.UniqueConstraint(
                fields=["to_email"],
                condition=Q(status__in=OPEN_SEQUENCE_STATUSES),
                name="outreach_sequence_one_open_per_email",
            ),
        ]
        indexes = [models.Index(fields=["owner_employee", "status"], name="outreach_sequence_owner_idx")]

    def save(self, *args, **kwargs):
        self.to_email = normalize_email(self.to_email) or self.to_email.strip().lower()
        super().save(*args, **kwargs)


class ReviewStatus(models.TextChoices):
    PENDING = "PENDING", "待审核"
    APPROVED = "APPROVED", "已通过"
    REJECTED = "REJECTED", "已退回"


class Draft(TimeStampedModel):
    sequence = models.ForeignKey(Sequence, on_delete=models.PROTECT, related_name="drafts")
    step_number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    research = models.ForeignKey(CompanyResearch, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    fill_values = models.JSONField(default=dict, blank=True)
    custom_paragraph = models.TextField(blank=True)
    kb_refs = models.JSONField(default=list, blank=True)
    subject = models.CharField(max_length=250)
    body = models.TextField()
    subject_zh = models.CharField(max_length=250, blank=True)
    body_zh = models.TextField(blank=True)
    subject_local = models.CharField(max_length=250, blank=True)
    body_local = models.TextField(blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    review_status = models.CharField(max_length=20, choices=ReviewStatus.choices, default=ReviewStatus.PENDING)
    reviewed_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    outbound_message = models.OneToOneField(
        "mailer.OutboundMessage", null=True, blank=True, on_delete=models.PROTECT, related_name="draft",
    )

    class Meta:
        db_table = "outreach_draft"
        constraints = [
            models.CheckConstraint(condition=Q(step_number__gte=1, step_number__lte=5), name="outreach_draft_step_range"),
            models.CheckConstraint(condition=Q(review_status__in=ReviewStatus.values), name="outreach_draft_review_valid"),
            models.UniqueConstraint(fields=["sequence", "step_number"], name="outreach_draft_step_uniq"),
        ]
        indexes = [models.Index(fields=["review_status", "scheduled_at"], name="outreach_draft_review_idx")]


class ReplyLabel(models.TextChoices):
    INTERESTED = "INTERESTED", "有兴趣"
    QUESTION = "QUESTION", "提问 / 要资料"
    NOT_INTERESTED = "NOT_INTERESTED", "不感兴趣"
    UNSUBSCRIBE = "UNSUBSCRIBE", "要求退订"
    OUT_OF_OFFICE = "OUT_OF_OFFICE", "休假 / 自动回复"
    OTHER = "OTHER", "其他"


class InboundLink(TimeStampedModel):
    """收到的一封信对上的线索联系人、开发信，以及业务员有没有处理（M4）。

    发信模块不知道线索和业务员，所以这层对应关系放在获客模块。
    """

    inbound = models.OneToOneField("mailer.InboundMessage", on_delete=models.CASCADE, related_name="outreach_link")
    contact = models.ForeignKey(LeadContact, null=True, blank=True, on_delete=models.SET_NULL, related_name="inbound_links")
    company = models.ForeignKey(LeadCompany, null=True, blank=True, on_delete=models.SET_NULL, related_name="inbound_links")
    sequence = models.ForeignKey(Sequence, null=True, blank=True, on_delete=models.SET_NULL, related_name="inbound_links")
    owner_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    # 需要人看的（客户回信、对不上的信）没处理前 handled_at 为空；其余自动处理的直接记为已处理。
    handled_at = models.DateTimeField(null=True, blank=True)
    handled_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    ai_label = models.CharField(max_length=20, choices=ReplyLabel.choices, blank=True)
    ai_summary_zh = models.TextField(blank=True)
    # 回信草稿：AI 按知识库和我们发的那封信写，业务员改完从 ERP 发出（发出的信记在 reply_message）。
    reply_subject = models.CharField(max_length=250, blank=True)
    reply_body = models.TextField(blank=True)
    reply_check_zh = models.JSONField(default=list, blank=True)  # 发之前要核对的地方
    reply_drafted_at = models.DateTimeField(null=True, blank=True)
    reply_message = models.ForeignKey("mailer.OutboundMessage", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")

    class Meta:
        db_table = "outreach_inbound_link"
        indexes = [models.Index(fields=["owner_employee", "handled_at"], name="outreach_inbound_owner_idx")]


class ImportStatus(models.TextChoices):
    PREVIEW = "PREVIEW", "待确认"
    IMPORTED = "IMPORTED", "已导入"
    CANCELLED = "CANCELLED", "已取消"


class ImportBatch(TimeStampedModel):
    """一次名单导入（M5）：上传的表格原样存下（最多 2000 行），认列、预览、人工决定疑似重复后再导入。"""

    file_name = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=ImportStatus.choices, default=ImportStatus.PREVIEW)
    uploaded_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    owner_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    headers = models.JSONField(default=list)
    rows = models.JSONField(default=list)  # [[单元格文字, ...], ...]，和 headers 对齐
    mapping = models.JSONField(default=dict)  # 字段名 → 列号
    decisions = models.JSONField(default=dict)  # 疑似重复的组号 → MERGE / NEW / SKIP
    analysis = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    imported_at = models.DateTimeField(null=True, blank=True)
    source_channel = models.ForeignKey("SearchChannel", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        db_table = "outreach_import_batch"
        ordering = ["-created_at"]


# ── 客户搜索（M5-T7）──────────────────────────────────────────


class ChannelKind(models.TextChoices):
    AUTO_SEARCH = "AUTO_SEARCH", "自动找公司"
    EMAIL_FINDER = "EMAIL_FINDER", "补邮箱"
    IMPORT = "IMPORT", "导入名单"
    MANUAL = "MANUAL", "手动查询"


class SearchChannel(TimeStampedModel):
    """客户来源渠道。内置渠道（code 固定）由迁移建好；手动查询 / 导入类可以在页面上自己加。

    自动渠道（目前只有 openai_web）用「AI 模型设置」里的 OpenAI Key，不另存密钥。
    额度用完、Key 失效时自动暂停（paused_at），在页面上点「恢复」或测试通过后继续。
    """

    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=ChannelKind.choices)
    url = models.CharField(max_length=500, blank=True)
    is_builtin = models.BooleanField(default=False)
    is_enabled = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=100)
    # 自动渠道：每天 / 每月最多搜索几次（0 = 不限）。
    daily_limit = models.PositiveIntegerField(default=0)
    monthly_limit = models.PositiveIntegerField(default=0)
    # 美元 / 每 1000 次搜索，只用来估算花费。
    price_per_1k = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    paused_at = models.DateTimeField(null=True, blank=True)
    pause_reason = models.CharField(max_length=300, blank=True)
    last_ok_at = models.DateTimeField(null=True, blank=True)
    last_error_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    # 查联系人渠道（Hunter.io / Snov.io）的 API 密钥：JSON 加密后保存，不回显
    api_credentials = models.TextField(blank=True)

    class Meta:
        db_table = "outreach_search_channel"
        ordering = ["sort_order", "name"]
        constraints = [models.CheckConstraint(condition=Q(kind__in=ChannelKind.values), name="outreach_search_channel_kind_valid")]

    def __str__(self):
        return self.name


class ContactLookupStatus(models.TextChoices):
    QUEUED = "QUEUED", "排队中"
    RUNNING = "RUNNING", "查询中"
    DONE = "DONE", "查完"
    FAILED = "FAILED", "失败"


class XfindlyAccount(TimeStampedModel):
    """连到 ERP 的一个 XFindly 账号（OAuth 授权）。令牌加密保存，不回显；指定给业务员的优先给他用，没指定的公用。"""

    tenant_id = models.CharField(max_length=40, unique=True)
    label = models.CharField(max_length=100, blank=True)
    owner_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    connected_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    token_ciphertext = models.TextField(blank=True)
    scopes = models.JSONField(default=list, blank=True)
    needs_reauth = models.BooleanField(default=False)
    # 最近一次查到的额度：type / limit / used / remaining / resets_at / expires_at
    quota = models.JSONField(default=dict, blank=True)
    quota_checked_at = models.DateTimeField(null=True, blank=True)
    exhausted_until = models.DateTimeField(null=True, blank=True)  # 额度用完，到这个时间再用
    last_ok_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "outreach_xfindly_account"
        ordering = ["created_at"]

    def __str__(self):
        return self.label or self.tenant_id


class XfindlyAutoLimit(TimeStampedModel):
    """核验完自动查 XFindly：每个业务员每天最多自动查几家（算在公司负责人头上）。没设或 0 就不自动查。"""

    employee = models.OneToOneField("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    daily_limit = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "outreach_xfindly_auto_limit"


class ContactLookup(TimeStampedModel):
    """一次查联系人（Hunter.io / Snov.io 按官网域名查）。people 是查到的人，勾选后才加进联系人。
    auto：核验完自动排的 XFindly 查询，查完直接把人加进联系人。"""

    company = models.ForeignKey(LeadCompany, on_delete=models.CASCADE, related_name="contact_lookups")
    channel = models.ForeignKey(SearchChannel, on_delete=models.PROTECT, related_name="contact_lookups")
    domain = models.CharField(max_length=253)
    requested_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    status = models.CharField(max_length=10, choices=ContactLookupStatus.choices, default=ContactLookupStatus.QUEUED)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    people = models.JSONField(default=list, blank=True)
    by_name = models.BooleanField(default=False)  # 按名字查一个人的邮箱（只记扣的点，不当作一次查联系人）
    credits_used = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    # XFindly：用的哪个账号；extra 是联系人以外的资料（展会记录、海关进口摘要）
    xfindly_account = models.ForeignKey(XfindlyAccount, null=True, blank=True, on_delete=models.SET_NULL, related_name="lookups")
    extra = models.JSONField(default=dict, blank=True)
    auto = models.BooleanField(default=False)
    # 自动查遇到限流、连不上：放回去排着，retry_at 之后再查；retries 是已经放回去几次
    retry_at = models.DateTimeField(null=True, blank=True)
    retries = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "outreach_contact_lookup"
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(status__in=ContactLookupStatus.values),
                                              name="outreach_contact_lookup_status_valid")]
        indexes = [models.Index(fields=["status", "created_at"], name="outreach_lookup_status_idx")]


class SearchTermSource(models.TextChoices):
    AI = "AI", "AI 翻译"
    MANUAL = "MANUAL", "人工改过"


class LocalSearchTerm(TimeStampedModel):
    """搜索词对照表：英文词在某个语言里，当地人实际搜索用的说法（见 search_terms.py）。"""

    language = models.CharField(max_length=10)
    english = models.CharField(max_length=100)
    english_key = models.CharField(max_length=100, editable=False)
    terms = models.JSONField(default=list, blank=True)  # 空列表 = 人工决定这个词不用当地说法
    source = models.CharField(max_length=10, choices=SearchTermSource.choices)
    updated_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        db_table = "outreach_local_search_term"
        ordering = ["language", "english_key"]
        constraints = [
            models.UniqueConstraint(fields=["language", "english_key"], name="outreach_local_search_term_uniq"),
            models.CheckConstraint(condition=Q(source__in=SearchTermSource.values), name="outreach_local_search_term_source_valid"),
        ]

    def save(self, *args, **kwargs):
        self.english = " ".join(self.english.split())
        self.english_key = self.english.lower()
        super().save(*args, **kwargs)


class SearchSettings(TimeStampedModel):
    """搜什么：市场 × 品类 × 买家类型，每次搜一个组合。全系统一份。"""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    markets = models.JSONField(default=list)  # 国家代码
    products = models.JSONField(default=list)  # 英文品类词
    buyer_types = models.JSONField(default=list)  # 英文买家类型词
    # 排除：带点的按域名（含子域名）排除；不带点的按名字排除（decathlon = 所有 decathlon.* 网站）。
    exclude_domains = models.JSONField(default=list)
    # 每次（每个国家）最多找几家：业务员搜索时填的数量不能超过它；自动搜索就按它找
    companies_per_search = models.PositiveSmallIntegerField(default=10, validators=[MinValueValidator(1), MaxValueValidator(30)])
    # 业务员一次最多选几个国家（每个国家单独搜一次，按次收费）
    max_markets_per_search = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(20)])
    guided_presets = models.JSONField(default=default_presets)  # 指令搜索的现成指令（M8）
    # 背调卡（M9）：每个业务员每天最多查几家；新进来的 A 级客户要不要自动查、每天最多几家
    research_daily_limit = models.PositiveSmallIntegerField(default=10, validators=[MinValueValidator(1), MaxValueValidator(200)])
    research_auto_enabled = models.BooleanField(default=True)
    research_auto_daily_limit = models.PositiveSmallIntegerField(default=20, validators=[MinValueValidator(1), MaxValueValidator(200)])
    active_customers = models.JSONField(default=list, blank=True)  # 在合作客户的网站域名：不能写超级开发信（M10）
    auto_enabled = models.BooleanField(default=False)
    auto_searches_per_day = models.PositiveSmallIntegerField(default=10, validators=[MaxValueValidator(200)])
    repeat_after_days = models.PositiveSmallIntegerField(default=30, validators=[MinValueValidator(1), MaxValueValidator(365)])
    owner_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    updated_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        db_table = "outreach_search_settings"
        constraints = [models.CheckConstraint(condition=Q(singleton=True), name="outreach_search_settings_singleton")]

    @classmethod
    def load(cls) -> "SearchSettings":
        obj, _ = cls.objects.get_or_create(singleton=True)
        return obj


class SearchRunStatus(models.TextChoices):
    QUEUED = "QUEUED", "排队中"
    RUNNING = "RUNNING", "搜索中"
    DONE = "DONE", "完成"
    FAILED = "FAILED", "失败"
    SKIPPED = "SKIPPED", "没搜"


class SearchTrigger(models.TextChoices):
    MANUAL = "MANUAL", "手动"
    AUTO = "AUTO", "自动"


class SearchKind(models.TextChoices):
    COMBO = "COMBO", "按品类"
    LOOKALIKE = "LOOKALIKE", "找同类"
    GUIDED = "GUIDED", "指令搜索"


class SearchMethod(models.TextChoices):
    """客户是怎么搜来的（按把它加进来的那次搜索算出来，不存库）。"""
    NORMAL = "NORMAL", "普通搜索"
    GUIDED = "GUIDED", "指令搜索"
    LOOKALIKE = "LOOKALIKE", "找同类"
    AUTO = "AUTO", "自动搜索"


class SearchRun(TimeStampedModel):
    channel = models.ForeignKey(SearchChannel, on_delete=models.PROTECT, related_name="runs")
    kind = models.CharField(max_length=10, choices=SearchKind.choices, default=SearchKind.COMBO)
    # 找同类：参考的线索公司 [{id, name, domain, country_code}]，和比较的维度
    seeds = models.JSONField(default=list, blank=True)
    dimensions = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=SearchRunStatus.choices, default=SearchRunStatus.QUEUED)
    trigger = models.CharField(max_length=10, choices=SearchTrigger.choices, default=SearchTrigger.MANUAL)
    market = models.CharField(max_length=2, validators=[country_code_validator])
    product = models.CharField(max_length=500, blank=True)  # 多选时用「, 」连起来
    buyer_type = models.CharField(max_length=500, blank=True)
    target_count = models.PositiveSmallIntegerField(null=True, blank=True)  # 业务员填的「找几家」；空 = 按搜索设置
    # 指令搜索（M8）：一条指令按「国家 × 方向」排成几次，batch 相同；同一国家按 step 一次一次搜
    direction = models.CharField(max_length=20, blank=True)
    batch = models.UUIDField(null=True, blank=True, db_index=True)
    step = models.PositiveSmallIntegerField(default=1)
    brief = models.JSONField(default=dict, blank=True)  # {request: 点选的内容, text: 中文指令}
    search_terms = models.JSONField(default=dict, blank=True)  # 这次一起搜的当地词 {语言: {英文词: [当地说法]}}
    requested_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    search_calls = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    counts = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "outreach_search_run"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"], name="outreach_search_run_status_idx")]


class CandidateResult(models.TextChoices):
    CREATED = "CREATED", "已入库"
    DUPLICATE = "DUPLICATE", "已有"
    EXCLUDED = "EXCLUDED", "排除"
    UNSOURCED = "UNSOURCED", "无来源"
    INVALID = "INVALID", "无官网"


class SearchCandidate(TimeStampedModel):
    run = models.ForeignKey(SearchRun, on_delete=models.CASCADE, related_name="candidates")
    name = models.CharField(max_length=250)
    website = models.CharField(max_length=500, blank=True)
    domain = models.CharField(max_length=253, blank=True)
    country_code = models.CharField(max_length=2, blank=True)
    company_type = models.CharField(max_length=20, blank=True)
    products = models.JSONField(default=list, blank=True)
    public_email = models.CharField(max_length=254, blank=True)
    reason = models.TextField(blank=True)
    # 指令搜索：{found|size|pain: {text, url}}，网页都是搜索时真的打开过的
    proof = models.JSONField(default=dict, blank=True)
    result = models.CharField(max_length=10, choices=CandidateResult.choices)
    company = models.ForeignKey(LeadCompany, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        db_table = "outreach_search_candidate"
        ordering = ["created_at"]


# ── 超级开发信（M10） ────────────────────────────────────────


class PainList(TimeStampedModel):
    """一家公司可以拿来开头的几个痛点，AI 从已有资料里挑，业务员写超级开发信时选一个。"""

    company = models.OneToOneField(LeadCompany, on_delete=models.CASCADE, related_name="pain_list")
    status = models.CharField(max_length=10, choices=VerifyStatus.choices, default=VerifyStatus.PENDING)
    items = models.JSONField(default=list, blank=True)  # 见 super_letters.find_pains
    requested_at = models.DateTimeField(null=True, blank=True)
    requested_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    finished_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "outreach_pain_list"


class LetterPoster(TimeStampedModel):
    """超级开发信第二封里的海报：真实产品照片 + 固定版式，AI 只写字。通过审核时把图定下来，之后不再变。"""

    sequence = models.OneToOneField("outreach.Sequence", on_delete=models.CASCADE, related_name="poster")
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)  # 对外图片地址用，猜不到
    product_code = models.CharField(max_length=40)
    photo = models.CharField(max_length=100)
    texts = models.JSONField(default=dict)  # 英文，见 posters.TEXT_FIELDS
    texts_zh = models.JSONField(default=dict, blank=True)
    texts_local = models.JSONField(default=dict, blank=True)  # 对方语言；空 = 用英文
    image = models.BinaryField(null=True, blank=True)  # 实际发出去的那张（JPEG）；空 = 还没通过审核，外面打不开

    class Meta:
        db_table = "outreach_letter_poster"


# ── 背调卡（M9） ──────────────────────────────────────────────


class ResearchVerdict(models.TextChoices):
    GOOD = "GOOD", "值得做"
    TRY = "TRY", "可以试试"
    HOLD = "HOLD", "先放一放"
    UNKNOWN = "UNKNOWN", "查不清"


class ResearchCardStatus(models.TextChoices):
    QUEUED = "QUEUED", "排队中"
    SEARCHING = "SEARCHING", "搜索中"
    WRITING = "WRITING", "整理中"
    DONE = "DONE", "完成"
    FAILED = "FAILED", "失败"


OPEN_CARD_STATUSES = (ResearchCardStatus.QUEUED, ResearchCardStatus.SEARCHING, ResearchCardStatus.WRITING)


class ResearchCard(TimeStampedModel):
    """一次背调。结论由程序按 5 项核对算出来；风险、股东这些只存在这里，不进 Evidence，写开发信读不到。"""

    company = models.ForeignKey(LeadCompany, on_delete=models.CASCADE, related_name="research_cards")
    status = models.CharField(max_length=10, choices=ResearchCardStatus.choices, default=ResearchCardStatus.QUEUED)
    verdict = models.CharField(max_length=10, choices=ResearchVerdict.choices, blank=True)
    result = models.JSONField(default=dict, blank=True)  # 见 research_card.write
    auto = models.BooleanField(default=False)  # 系统自动排的（新进来的 A 级客户），没有发起人
    requested_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    model_name = models.CharField(max_length=100, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "outreach_research_card"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(status__in=ResearchCardStatus.values), name="outreach_research_card_status_valid"),
            models.UniqueConstraint(fields=["company"], condition=Q(status__in=OPEN_CARD_STATUSES), name="outreach_research_card_one_open"),
        ]
        indexes = [models.Index(fields=["status", "created_at"], name="outreach_card_status_idx")]


# ── 业务助手（M7-T1） ──────────────────────────────────────────────


class AssistantThread(TimeStampedModel):
    """一次业务助手对话：一个场景，可关联一家线索公司，按员工保存。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="+")
    scenario = models.CharField(max_length=30)
    company = models.ForeignKey(LeadCompany, null=True, blank=True, on_delete=models.SET_NULL, related_name="assistant_threads")
    title = models.CharField(max_length=200)

    class Meta:
        db_table = "outreach_assistant_thread"
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["employee", "-updated_at"], name="outreach_asst_thread_emp_idx")]


class AssistantStatus(models.TextChoices):
    QUEUED = "QUEUED", "排队中"
    RUNNING = "RUNNING", "思考中"
    DONE = "DONE", "完成"
    FAILED = "FAILED", "失败"


class AssistantMessage(TimeStampedModel):
    """一问一答。问题由员工写；回答由 worker 调模型写入 result（结论、依据、待补充、下一步、草稿）。"""

    thread = models.ForeignKey(AssistantThread, on_delete=models.CASCADE, related_name="messages")
    question = models.TextField()
    attachment = models.TextField(blank=True)  # 粘贴的客户来信、资料
    details = models.JSONField(default=dict, blank=True)  # 点选式场景填的内容（激活沉睡客户），见 assistant.reactivation
    use_web = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=AssistantStatus.choices, default=AssistantStatus.QUEUED)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    result = models.JSONField(default=dict, blank=True)
    methods = models.JSONField(default=list, blank=True)  # [{id, title}]
    kb_refs = models.JSONField(default=list, blank=True)  # [{id, title}]
    sources = models.JSONField(default=list, blank=True)  # 联网看过的网址
    model_name = models.CharField(max_length=100, blank=True)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "outreach_assistant_message"
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(status__in=AssistantStatus.values), name="outreach_asst_msg_status_valid"),
        ]
        indexes = [models.Index(fields=["status", "created_at"], name="outreach_asst_msg_status_idx")]


class AssistantFile(TimeStampedModel):
    """业务员给业务助手上传的 PDF / 图片（聊天截图）：提问时原样交给模型读。只给上传的人用，不进知识库。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    message = models.ForeignKey(AssistantMessage, null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    filename = models.CharField(max_length=200)
    size = models.PositiveIntegerField()
    content = models.BinaryField()

    class Meta:
        db_table = "outreach_assistant_file"
        ordering = ["created_at"]


class WeeklyReport(TimeStampedModel):
    """每周简报：上周发了多少、谁回了、哪些市场和品类有反应，AI 写总结和下周去哪搜。全团队一份，每周一自动生成。"""

    week_start = models.DateField(unique=True)  # 周一
    stats = models.JSONField(default=dict, blank=True)
    summary_zh = models.TextField(blank=True)
    findings = models.JSONField(default=list, blank=True)  # ["…"]
    next_searches = models.JSONField(default=list, blank=True)  # [{market, product, buyer_type, reason_zh}]
    error = models.CharField(max_length=300, blank=True)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    generated_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        db_table = "outreach_weekly_report"
        ordering = ["-week_start"]
