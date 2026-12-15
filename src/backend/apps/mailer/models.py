"""发件邮箱、发件记录、收件记录、退订名单。

mailer 是底层模块：不依赖 outreach（outreach 依赖它），避免两个模块的迁移互相依赖。
"""
import secrets
import uuid

from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.outreach.normalization import normalize_email


class SecurityMode(models.TextChoices):
    SSL = "SSL", "SSL"
    STARTTLS = "STARTTLS", "STARTTLS"
    NONE = "NONE", "不加密（仅开发）"


class SendChannel(models.TextChoices):
    SMTP = "SMTP", "邮箱直发"
    CHANGYOU = "CHANGYOU", "畅邮云投"


class Mailbox(TimeStampedModel):
    owner_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="outreach_mailboxes",
    )
    email_address = models.CharField(max_length=254, unique=True)
    display_name = models.CharField(max_length=150)
    username = models.CharField(max_length=254)
    # Fernet 密文，密钥见 OUTREACH_MAILBOX_FERNET_KEYS；明文永不入库。
    password_ciphertext = models.TextField(blank=True)
    smtp_host = models.CharField(max_length=253)
    smtp_port = models.PositiveIntegerField(default=465)
    smtp_security = models.CharField(max_length=10, choices=SecurityMode.choices, default=SecurityMode.SSL)
    imap_host = models.CharField(max_length=253, blank=True)
    imap_port = models.PositiveIntegerField(default=993)
    imap_security = models.CharField(max_length=10, choices=SecurityMode.choices, default=SecurityMode.SSL)
    imap_last_uid = models.CharField(max_length=50, blank=True)
    # 收信（M4）：只读收件箱，不删不标已读。UIDVALIDITY 变了说明服务器重建了编号，要从头按日期读。
    imap_enabled = models.BooleanField(default=False)
    imap_uidvalidity = models.CharField(max_length=50, blank=True)
    imap_checked_at = models.DateTimeField(null=True, blank=True)
    imap_next_check_at = models.DateTimeField(null=True, blank=True)
    imap_error_code = models.CharField(max_length=50, blank=True)
    imap_error_detail = models.CharField(max_length=500, blank=True)
    # 只用来收信的地址（如业务员自己的回复邮箱）不参与发信。
    use_for_sending = models.BooleanField(default=True)
    # 开发信怎么发：邮箱直发（SMTP），或交给畅邮云投代发。回客户的信始终用邮箱自己发。
    send_channel = models.CharField(max_length=10, choices=SendChannel.choices, default=SendChannel.SMTP)
    daily_limit = models.PositiveIntegerField(default=40)
    # 下一封最早可发时间：同一发件地址两封信之间随机间隔，避免像机器群发。
    next_send_at = models.DateTimeField(null=True, blank=True)
    # 纯文本签名（开发信是纯文本）。填了就替换信末「名字 + 公司」两行；可以写 {{sender_name}}。
    signature = models.TextField(blank=True)
    is_active = models.BooleanField(default=False)
    # 退信率过高 / 收到投诉时自动暂停（M6-T4），人工恢复。
    paused_at = models.DateTimeField(null=True, blank=True)
    pause_reason = models.CharField(max_length=300, blank=True)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "outreach_mailbox"
        ordering = ["email_address"]
        constraints = [
            models.CheckConstraint(condition=Q(smtp_security__in=SecurityMode.values), name="outreach_mailbox_smtp_sec_valid"),
            models.CheckConstraint(condition=Q(imap_security__in=SecurityMode.values), name="outreach_mailbox_imap_sec_valid"),
            models.CheckConstraint(condition=Q(daily_limit__lte=500), name="outreach_mailbox_daily_limit_cap"),
            models.CheckConstraint(condition=Q(send_channel__in=SendChannel.values), name="outreach_mailbox_channel_valid"),
        ]

    def save(self, *args, **kwargs):
        self.email_address = normalize_email(self.email_address) or self.email_address.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email_address


class OutboundStatus(models.TextChoices):
    QUEUED = "QUEUED", "排队中"
    SENDING = "SENDING", "发送中"
    SENT = "SENT", "已发送"
    FAILED = "FAILED", "发送失败"
    BLOCKED = "BLOCKED", "已拦截"
    CANCELLED = "CANCELLED", "已取消"


class OutboundMessage(TimeStampedModel):
    mailbox = models.ForeignKey(Mailbox, on_delete=models.PROTECT, related_name="outbound_messages", null=True, blank=True)
    # 同一幂等键只会发送一次：重试、重复点击、worker 重启都不会重发。
    idempotency_key = models.CharField(max_length=200, unique=True)
    message_id = models.CharField(max_length=300, blank=True)
    from_address = models.CharField(max_length=254)
    from_name = models.CharField(max_length=150, blank=True)
    # 客户回信直接到业务员真实邮箱。
    reply_to = models.CharField(max_length=254, blank=True)
    to_address = models.CharField(max_length=254, db_index=True)
    # 收件人所在国家（ISO 两位代码），用于按对方工作时间发送；未知时用发信设置里的默认时区。
    recipient_country = models.CharField(max_length=2, blank=True)
    language_code = models.CharField(max_length=10, blank=True)  # 信是什么语言写的；退订那行跟着用这个语言
    # 一键退订链接里的令牌；不可猜测，不暴露邮件 ID。
    unsubscribe_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    subject = models.CharField(max_length=250)
    text_body = models.TextField(blank=True)
    html_body = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=OutboundStatus.choices, default=OutboundStatus.QUEUED)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    lease_owner = models.UUIDField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=100, blank=True)
    error_detail = models.TextField(blank=True)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)
    # 回客户的信（不是开发信）：接在对方来信后面，不加退订尾巴，不等对方工作时间、不占每天上限。
    is_reply = models.BooleanField(default=False)
    in_reply_to = models.CharField(max_length=300, blank=True)
    references = models.TextField(blank=True)
    open_tracked = models.BooleanField(default=False)  # 发出时带了打开追踪
    opened_at = models.DateTimeField(null=True, blank=True)  # 第一次打开
    open_count = models.PositiveIntegerField(default=0)
    # 实际走的通道（发出时记下）；畅邮代发的信记畅邮返回的任务编号，回调按它对上这封信。
    channel = models.CharField(max_length=10, blank=True)
    provider_id = models.CharField(max_length=100, blank=True, db_index=True)
    provider_event = models.CharField(max_length=20, blank=True)  # 畅邮回调的最新事件：deliver、invalid、soft_bounce……
    provider_substat = models.CharField(max_length=10, blank=True)
    provider_updated_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "outreach_outbound_message"
        constraints = [
            models.CheckConstraint(condition=Q(status__in=OutboundStatus.values), name="outreach_outbound_status_valid"),
            models.CheckConstraint(
                condition=~Q(status=OutboundStatus.SENT) | Q(sent_at__isnull=False),
                name="outreach_outbound_sent_has_time",
            ),
            models.UniqueConstraint(
                fields=["source_system", "external_id"],
                condition=~Q(source_system="") & ~Q(external_id=""),
                name="outreach_outbound_external_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "scheduled_at"], name="outreach_outbound_queue_idx"),
            models.Index(fields=["mailbox", "sent_at"], name="outreach_outbound_mailbox_idx"),
        ]

    def save(self, *args, **kwargs):
        self.to_address = normalize_email(self.to_address) or self.to_address.strip().lower()
        super().save(*args, **kwargs)


class SendSettings(TimeStampedModel):
    """全系统发信设置，只有一行（用 load() 读取）。"""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    daily_limit = models.PositiveIntegerField(default=200)
    window_start_hour = models.PositiveSmallIntegerField(default=9)
    window_end_hour = models.PositiveSmallIntegerField(default=17)
    min_gap_seconds = models.PositiveIntegerField(default=60)
    max_gap_seconds = models.PositiveIntegerField(default=180)
    fallback_timezone = models.CharField(max_length=64, default="Europe/Berlin")
    # 管理员定的上限：每个发件地址每天最多发多少（业务员给自己邮箱设的上限不能超过它）
    mailbox_daily_cap = models.PositiveIntegerField(default=50)
    # 每个开了收信的邮箱隔多久读一次新邮件
    imap_interval_minutes = models.PositiveSmallIntegerField(default=2)
    # 打开追踪：信里带一张看不见的小图，对方邮件客户端加载图片时记一次「打开」。默认关。
    track_opens = models.BooleanField(default=False)

    class Meta:
        db_table = "outreach_send_settings"
        constraints = [
            models.CheckConstraint(condition=Q(singleton=True), name="outreach_send_settings_singleton"),
            models.CheckConstraint(condition=Q(daily_limit__lte=5000), name="outreach_send_settings_limit_cap"),
            models.CheckConstraint(
                condition=Q(window_start_hour__lt=models.F("window_end_hour")) & Q(window_end_hour__lte=24),
                name="outreach_send_settings_window_valid",
            ),
            models.CheckConstraint(
                condition=Q(min_gap_seconds__lte=models.F("max_gap_seconds")),
                name="outreach_send_settings_gap_valid",
            ),
        ]

    @classmethod
    def load(cls) -> "SendSettings":
        obj, _ = cls.objects.get_or_create(singleton=True)
        return obj


class ChangyouSettings(TimeStampedModel):
    """畅邮云投的对接设置，只有一行。Token Key 只存密文（OUTREACH_MAILBOX_FERNET_KEYS），永不从接口返回。"""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    user_id = models.CharField(max_length=100, blank=True)  # 畅邮叫 Token ID / user_id
    key_ciphertext = models.TextField(blank=True)  # Token Key / user_key
    key_hint = models.CharField(max_length=20, blank=True)
    # 发件地址：关 = 畅邮随机地址（不显示代发）；开 = 用业务员邮箱当发件地址（收件人会看到「代发」）。
    from_mailbox = models.BooleanField(default=False)
    # 回调地址里的随机串：畅邮回调不带签名，只认这个串。
    callback_token = models.CharField(max_length=64, blank=True)
    summary = models.JSONField(default=dict, blank=True)  # 上次「测试连接」查到的账号信息（余额、白名单 IP 等）
    checked_at = models.DateTimeField(null=True, blank=True)
    check_error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "outreach_changyou_settings"
        constraints = [models.CheckConstraint(condition=Q(singleton=True), name="outreach_changyou_settings_singleton")]

    @property
    def configured(self) -> bool:
        return bool(self.user_id and self.key_ciphertext)

    @classmethod
    def load(cls) -> "ChangyouSettings":
        obj, _ = cls.objects.get_or_create(singleton=True)
        if not obj.callback_token:
            obj.callback_token = secrets.token_urlsafe(24)
            obj.save(update_fields=["callback_token", "updated_at"])
        return obj


class ChangyouEvent(TimeStampedModel):
    """畅邮推过来的回调，一条一行：收到先存，worker 再处理（回调接口要马上返回 200）。"""

    kind = models.CharField(max_length=20)  # status、track、task、forward、verify、unknown
    # 同一条回调畅邮可能推多次，按它去重。
    dedupe_key = models.CharField(max_length=300, unique=True)
    payload = models.JSONField(default=dict)
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "outreach_changyou_event"
        indexes = [models.Index(fields=["processed_at", "created_at"], name="outreach_changyou_event_idx")]


class InboundCategory(models.TextChoices):
    UNCLASSIFIED = "UNCLASSIFIED", "未分类"
    REPLY = "REPLY", "客户回复"
    AUTO_REPLY = "AUTO_REPLY", "自动回复"
    BOUNCE = "BOUNCE", "退信"
    UNSUBSCRIBE = "UNSUBSCRIBE", "退订"
    COMPLAINT = "COMPLAINT", "投诉"
    OTHER = "OTHER", "其他"


class ClassifiedBy(models.TextChoices):
    RULE = "RULE", "规则"
    AI = "AI", "AI"
    MANUAL = "MANUAL", "人工"


class InboundMessage(TimeStampedModel):
    mailbox = models.ForeignKey(Mailbox, on_delete=models.PROTECT, related_name="inbound_messages", null=True, blank=True)
    message_id = models.CharField(max_length=300)
    in_reply_to = models.CharField(max_length=300, blank=True)
    references = models.TextField(blank=True)
    imap_uid = models.CharField(max_length=50, blank=True)
    from_address = models.CharField(max_length=254, db_index=True)
    from_name = models.CharField(max_length=200, blank=True)
    to_address = models.CharField(max_length=500, blank=True)
    subject = models.CharField(max_length=500, blank=True)
    text_body = models.TextField(blank=True)
    attachment_names = models.JSONField(default=list, blank=True)
    received_at = models.DateTimeField()
    category = models.CharField(max_length=20, choices=InboundCategory.choices, default=InboundCategory.UNCLASSIFIED)
    classified_by = models.CharField(max_length=10, choices=ClassifiedBy.choices, blank=True)
    classify_reason = models.CharField(max_length=300, blank=True)
    # 这封信说的是哪个邮箱：客户回信 = 发件人；退信 = 投递失败的收件人。
    counterpart_email = models.CharField(max_length=254, blank=True, db_index=True)
    # 回信 / 退信对应我们发出的哪封信（按 In-Reply-To、References、退信里附带的原邮件头匹配）。
    outbound_message = models.ForeignKey("OutboundMessage", null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="inbound_messages")
    bounce_status = models.CharField(max_length=20, blank=True)  # 如 5.1.1
    bounce_permanent = models.BooleanField(null=True, blank=True)
    bounce_diagnostic = models.CharField(max_length=500, blank=True)
    action_taken = models.CharField(max_length=300, blank=True)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "outreach_inbound_message"
        constraints = [
            models.CheckConstraint(condition=Q(category__in=InboundCategory.values), name="outreach_inbound_category_valid"),
            models.UniqueConstraint(fields=["mailbox", "message_id"], name="outreach_inbound_message_uniq"),
        ]
        indexes = [models.Index(fields=["category", "received_at"], name="outreach_inbound_cat_idx")]

    def save(self, *args, **kwargs):
        self.from_address = normalize_email(self.from_address) or self.from_address.strip().lower()
        super().save(*args, **kwargs)


class SuppressionReason(models.TextChoices):
    HARD_BOUNCE = "HARD_BOUNCE", "硬退信"
    UNSUBSCRIBE = "UNSUBSCRIBE", "退订"
    COMPLAINT = "COMPLAINT", "投诉"
    MANUAL = "MANUAL", "人工"
    LEGACY = "LEGACY", "旧系统"


class Suppression(TimeStampedModel):
    """禁止发送名单：按完整邮箱（email）或整个域名（domain）拦截。只增不删，解除需人工归档记录。"""

    email = models.CharField(max_length=254, blank=True)
    domain = models.CharField(max_length=253, blank=True)
    reason = models.CharField(max_length=20, choices=SuppressionReason.choices)
    detail = models.CharField(max_length=500, blank=True)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "outreach_suppression"
        constraints = [
            models.CheckConstraint(condition=Q(reason__in=SuppressionReason.values), name="outreach_suppression_reason_valid"),
            models.CheckConstraint(
                condition=(~Q(email="") & Q(domain="")) | (Q(email="") & ~Q(domain="")),
                name="outreach_suppression_email_xor_domain",
            ),
            models.UniqueConstraint(fields=["email"], condition=~Q(email=""), name="outreach_suppression_email_uniq"),
            models.UniqueConstraint(fields=["domain"], condition=~Q(domain=""), name="outreach_suppression_domain_uniq"),
        ]

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email) if self.email else ""
        self.domain = self.domain.strip().lower().lstrip("@")
        super().save(*args, **kwargs)
