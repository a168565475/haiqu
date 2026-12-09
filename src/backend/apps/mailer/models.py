"""发件邮箱、发件记录、收件记录、退订名单。

mailer 是底层模块：不依赖 outreach（outreach 依赖它），避免两个模块的迁移互相依赖。
"""
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.outreach.normalization import normalize_email


class SecurityMode(models.TextChoices):
    SSL = "SSL", "SSL"
    STARTTLS = "STARTTLS", "STARTTLS"
    NONE = "NONE", "不加密（仅开发）"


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
    daily_limit = models.PositiveIntegerField(default=40)
    signature_html = models.TextField(blank=True)
    is_active = models.BooleanField(default=False)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "outreach_mailbox"
        ordering = ["email_address"]
        constraints = [
            models.CheckConstraint(condition=Q(smtp_security__in=SecurityMode.values), name="outreach_mailbox_smtp_sec_valid"),
            models.CheckConstraint(condition=Q(imap_security__in=SecurityMode.values), name="outreach_mailbox_imap_sec_valid"),
            models.CheckConstraint(condition=Q(daily_limit__lte=500), name="outreach_mailbox_daily_limit_cap"),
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
    to_address = models.CharField(max_length=254, db_index=True)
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


class InboundCategory(models.TextChoices):
    UNCLASSIFIED = "UNCLASSIFIED", "未分类"
    REPLY = "REPLY", "客户回复"
    AUTO_REPLY = "AUTO_REPLY", "自动回复"
    BOUNCE = "BOUNCE", "退信"
    UNSUBSCRIBE = "UNSUBSCRIBE", "退订"
    OTHER = "OTHER", "其他"


class InboundMessage(TimeStampedModel):
    mailbox = models.ForeignKey(Mailbox, on_delete=models.PROTECT, related_name="inbound_messages", null=True, blank=True)
    message_id = models.CharField(max_length=300)
    in_reply_to = models.CharField(max_length=300, blank=True)
    from_address = models.CharField(max_length=254, db_index=True)
    subject = models.CharField(max_length=500, blank=True)
    text_body = models.TextField(blank=True)
    received_at = models.DateTimeField()
    category = models.CharField(max_length=20, choices=InboundCategory.choices, default=InboundCategory.UNCLASSIFIED)
    source_system = models.CharField(max_length=50, blank=True)
    external_id = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "outreach_inbound_message"
        constraints = [
            models.CheckConstraint(condition=Q(category__in=InboundCategory.values), name="outreach_inbound_category_valid"),
            models.UniqueConstraint(fields=["mailbox", "message_id"], name="outreach_inbound_message_uniq"),
        ]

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
