import re
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.ai_gateway import services as ai_services
from apps.core.api.concurrency import etag_for_instance
from apps.mailer.changyou import provider_text
from apps.mailer.models import InboundCategory, Mailbox, OutboundMessage, SecurityMode, SendChannel, SendSettings, Suppression

from .. import templates as template_rules
from ..guided_options import DIRECTION_BY_CODE
from ..sequences import undelivered_text
from ..models import CompanyType, Draft, ImportBatch, InboundLink, LeadCompany, LeadGrade, LeadContact, LetterStage, LetterVariant, SearchMethod, Sequence, TemplateLetter, TemplateSet, UnfitReason


class OutreachOwnerSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    display_name = serializers.CharField()


class ContactSequenceSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    status_label = serializers.CharField()
    created_at = serializers.DateTimeField()


class LeadContactSerializer(serializers.ModelSerializer):
    email_status_label = serializers.CharField(source="get_email_status_display", read_only=True)
    sequence = serializers.SerializerMethodField()

    class Meta:
        model = LeadContact
        fields = [
            "id", "full_name", "title", "email", "email_status", "email_status_label", "phone",
            "linkedin_url", "is_decision_maker", "language_code", "sequence", "email_check_detail", "is_generic_email",
            "email_checked_at", "generate_status", "generate_step", "generate_error",
        ]

    @extend_schema_field(ContactSequenceSerializer(allow_null=True))
    def get_sequence(self, obj):
        """最近一组开发信（审核页面入口）。"""
        latest = obj.sequences.order_by("-created_at").first()
        if latest is None:
            return None
        return {"id": latest.pk, "status": latest.status, "status_label": latest.get_status_display(), "created_at": latest.created_at}


class ResendContactSerializer(serializers.ModelSerializer):
    id = serializers.CharField()

    class Meta:
        model = LeadContact
        fields = ["id", "full_name", "title", "email"]


class LeadCompanyListSerializer(serializers.ModelSerializer):
    company_type_label = serializers.CharField(source="get_company_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    grade_label = serializers.CharField(source="get_grade_display", read_only=True)
    owner = OutreachOwnerSerializer(source="owner_employee", allow_null=True, read_only=True)
    contact_count = serializers.IntegerField(read_only=True)
    verify_status_label = serializers.CharField(source="get_verify_status_display", read_only=True)
    unfit_reason_label = serializers.CharField(source="get_unfit_reason_display", read_only=True)
    import_file_name = serializers.SerializerMethodField()
    letter_stage = serializers.CharField(read_only=True, default="")
    letter_stage_label = serializers.SerializerMethodField()
    letter_error = serializers.SerializerMethodField()
    resend_contact = serializers.SerializerMethodField()
    contact_form_url = serializers.SerializerMethodField()

    class Meta:
        model = LeadCompany
        fields = [
            "id", "name", "website_url", "website_domain", "country_code", "company_type", "company_type_label",
            "grade", "grade_label", "status", "status_label", "unfit_reason_label", "unfit_note", "owner", "contact_count", "created_at",
            "letter_stage", "letter_stage_label", "letter_error", "resend_contact", "contact_form_url",
            "grade_source", "verify_status", "verify_status_label", "verify_error", "verified_at", "import_batch_id", "score", "score_max",
            "import_file_name", "source_channel_name", "search_method", "search_method_label", "search_direction_label",
        ]

    source_channel_name = serializers.SerializerMethodField()
    search_method = serializers.CharField(read_only=True, default="")
    search_method_label = serializers.SerializerMethodField()
    search_direction_label = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_search_method_label(self, obj):
        method = getattr(obj, "search_method", "")
        return SearchMethod(method).label if method in SearchMethod.values else ""

    @extend_schema_field(serializers.CharField())
    def get_search_direction_label(self, obj):
        direction = DIRECTION_BY_CODE.get(getattr(obj, "search_direction", ""))
        return direction.label if direction else ""

    @extend_schema_field(serializers.CharField())
    def get_contact_form_url(self, obj):
        return obj.verify_result.get("contact_form_url", "") if isinstance(obj.verify_result, dict) else ""

    @extend_schema_field(serializers.CharField())
    def get_letter_stage_label(self, obj):
        stage = getattr(obj, "letter_stage", "")
        return LetterStage(stage).label if stage in LetterStage.values else ""

    @extend_schema_field(serializers.CharField())
    def get_letter_error(self, obj):
        """生成失败、没发成的原因。"""
        if getattr(obj, "letter_stage", "") == LetterStage.UNDELIVERED:
            return undelivered_text(obj.undelivered_step, obj.undelivered_code, obj.undelivered_detail)
        return getattr(obj, "letter_error", None) or ""

    @extend_schema_field(ResendContactSerializer(allow_null=True))
    def get_resend_contact(self, obj):
        """没发成时可以换谁重发；没有能换的为空。"""
        from ..generation_queue import resend_contact

        contact = resend_contact(obj) if getattr(obj, "letter_stage", "") == LetterStage.UNDELIVERED else None
        return ResendContactSerializer(contact).data if contact else None

    @extend_schema_field(serializers.CharField())
    def get_source_channel_name(self, obj):
        return obj.source_channel.name if obj.source_channel_id else ""

    @extend_schema_field(serializers.CharField())
    def get_import_file_name(self, obj):
        return obj.import_batch.file_name if obj.import_batch_id else ""


class LeadCompanyDetailSerializer(LeadCompanyListSerializer):
    contacts = serializers.SerializerMethodField()
    unfit_by_name = serializers.CharField(source="unfit_by_employee.display_name", default="", read_only=True)

    class Meta(LeadCompanyListSerializer.Meta):
        fields = LeadCompanyListSerializer.Meta.fields + ["grade_reason", "notes", "contacts", "updated_at", "verify_result",
                                                         "product_categories", "social_links", "unfit_by_name", "unfit_at"]

    @extend_schema_field(LeadContactSerializer(many=True))
    def get_contacts(self, obj):
        rows = obj.contacts.filter(archived_at__isnull=True).order_by("full_name", "email")
        return LeadContactSerializer(rows, many=True).data


class ContactInputSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    title = serializers.CharField(max_length=150, required=False, allow_blank=True)
    email = serializers.CharField(max_length=254, required=False, allow_blank=True)


class LeadCompanyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=250)
    website_url = serializers.CharField(max_length=500, required=False, allow_blank=True)
    country_code = serializers.RegexField(r"^[A-Za-z]{2}$", required=False, allow_blank=True)
    company_type = serializers.ChoiceField(choices=CompanyType.choices, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    contact = ContactInputSerializer(required=False)

    def validate_name(self, value):
        if not value.strip():
            raise serializers.ValidationError("请填写公司名称。")
        return value


class SuppressionSerializer(serializers.ModelSerializer):
    reason_label = serializers.CharField(source="get_reason_display", read_only=True)

    class Meta:
        model = Suppression
        fields = ["id", "email", "domain", "reason", "reason_label", "detail", "source_system", "created_at"]


class SuppressionCreateSerializer(serializers.Serializer):
    email = serializers.CharField(max_length=254, required=False, allow_blank=True)
    domain = serializers.CharField(max_length=253, required=False, allow_blank=True)
    detail = serializers.CharField(max_length=500, required=False, allow_blank=True)


OUTBOUND_ERROR_TEXT = {"SEQUENCE_STOPPED": "开发信已停止，后面的信不再发送。"}


class OutboundMessageSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    error_text = serializers.SerializerMethodField()
    provider_text = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()

    class Meta:
        model = OutboundMessage
        fields = [
            "id", "from_address", "to_address", "subject", "status", "status_label",
            "scheduled_at", "sent_at", "error_code", "error_text", "created_at", "open_tracked", "opened_at", "open_count",
            "channel", "provider_text", "delivered_at", "owner_name",
        ]

    def get_owner_name(self, obj) -> str:
        """业务员：查询里算好了就直接用；单封信（如取消后）现算，规则同 selectors.outbound_messages。"""
        if hasattr(obj, "owner_display_name"):
            return obj.owner_display_name or ""
        draft = getattr(obj, "draft", None)
        owner = getattr(getattr(draft, "sequence", None), "owner_employee", None)
        owner = owner or getattr(obj.mailbox, "owner_employee", None)
        return owner.display_name if owner else ""

    def get_error_text(self, obj):
        return obj.error_detail or OUTBOUND_ERROR_TEXT.get(obj.error_code, obj.error_code)

    def get_provider_text(self, obj) -> str:
        return provider_text(obj)


class OutboundMessageDetailSerializer(OutboundMessageSerializer):
    class Meta(OutboundMessageSerializer.Meta):
        fields = OutboundMessageSerializer.Meta.fields + [
            "from_name", "reply_to", "recipient_country", "text_body", "html_body", "attempt_count",
            "error_detail", "message_id", "provider_id", "updated_at",
        ]


class SendSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SendSettings
        fields = ["daily_limit", "window_start_hour", "window_end_hour", "min_gap_seconds", "max_gap_seconds",
                  "fallback_timezone", "mailbox_daily_cap", "imap_interval_minutes", "track_opens", "updated_at"]
        read_only_fields = ["updated_at"]
        extra_kwargs = {
            "daily_limit": {"min_value": 1},
            "window_start_hour": {"min_value": 0, "max_value": 23},
            "window_end_hour": {"min_value": 1, "max_value": 24},
            "min_gap_seconds": {"min_value": 0, "max_value": 3600},
            "max_gap_seconds": {"min_value": 0, "max_value": 3600},
            "mailbox_daily_cap": {"min_value": 1},
            "imap_interval_minutes": {"min_value": 1, "max_value": 60},
        }


class MailboxSummarySerializer(serializers.ModelSerializer):
    sent_today = serializers.IntegerField(read_only=True)
    owner_name = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()
    version = serializers.SerializerMethodField()

    class Meta:
        model = Mailbox
        fields = ["id", "email_address", "display_name", "username", "smtp_host", "smtp_port", "smtp_security",
                  "is_active", "daily_limit", "sent_today", "version",
                  "use_for_sending", "send_channel", "imap_enabled", "imap_host", "imap_port", "imap_security", "imap_checked_at",
                  "imap_error_code", "imap_error_detail", "signature", "paused_at", "pause_reason", "owner_name", "is_mine"]
        read_only_fields = ["id", "email_address", "display_name", "username", "smtp_host", "smtp_port", "smtp_security",
                            "imap_checked_at", "imap_error_code",
                            "imap_error_detail", "paused_at", "pause_reason"]
        extra_kwargs = {"daily_limit": {"min_value": 1}}

    def get_version(self, obj) -> str:
        return etag_for_instance(obj)

    def get_owner_name(self, obj) -> str:
        return getattr(obj.owner_employee, "display_name", "") or ""

    def get_is_mine(self, obj) -> bool:
        employee = self.context.get("employee")
        return bool(employee and obj.owner_employee_id == employee.pk)


class SendTodaySerializer(serializers.Serializer):
    sent = serializers.IntegerField()
    limit = serializers.IntegerField()
    remaining = serializers.IntegerField()


class SendSettingsPageSerializer(serializers.Serializer):
    settings = SendSettingsSerializer()
    today = SendTodaySerializer()
    queued = serializers.IntegerField()
    mailboxes = MailboxSummarySerializer(many=True)
    is_admin = serializers.BooleanField()
    changyou = serializers.DictField(allow_null=True)
    stats = serializers.ListField(child=serializers.DictField())


class SendSettingsPageResponseSerializer(serializers.Serializer):
    data = SendSettingsPageSerializer()


def clean_host(value: str) -> str:
    value = value.strip().lower()
    if value and not all(ch.isalnum() or ch in ".-" for ch in value):
        raise serializers.ValidationError("服务器地址只能是域名或 IP，例如 smtp.163.com。")
    return value


class ChangyouUpdateSerializer(serializers.Serializer):
    """畅邮对接设置。Token Key 只写不读；不改就不提交。"""
    user_id = serializers.CharField(required=False, allow_blank=True, max_length=100)
    key = serializers.CharField(required=False, max_length=200, write_only=True)
    from_mailbox = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        return attrs


class MailboxCreateSerializer(serializers.Serializer):
    """新增发件邮箱。密码 / 授权码只写不读，加密保存。新邮箱默认不启用，测试通过后再在列表里打开。"""
    email_address = serializers.CharField(max_length=254)
    display_name = serializers.CharField(max_length=150)
    username = serializers.CharField(max_length=254, required=False, allow_blank=True)
    password = serializers.CharField(max_length=500, write_only=True, trim_whitespace=False)
    smtp_host = serializers.CharField(max_length=253)
    smtp_port = serializers.IntegerField(min_value=1, max_value=65535)
    smtp_security = serializers.ChoiceField(choices=SecurityMode.choices)
    imap_host = serializers.CharField(max_length=253, required=False, allow_blank=True)
    imap_port = serializers.IntegerField(min_value=1, max_value=65535, required=False)
    imap_security = serializers.ChoiceField(choices=SecurityMode.choices, required=False)

    def validate_email_address(self, value):
        from apps.mailer.models import Mailbox
        from apps.outreach.normalization import normalize_email

        email = normalize_email(value)
        if not email:
            raise serializers.ValidationError("邮箱地址格式不对。")
        if Mailbox.objects.filter(email_address=email).exists():
            raise serializers.ValidationError("这个邮箱已经加过了。")
        return email

    def validate_password(self, value):
        if not value.strip():
            raise serializers.ValidationError("请填密码或授权码。")
        return value

    validate_smtp_host = staticmethod(clean_host)
    validate_imap_host = staticmethod(clean_host)


class MailboxUpdateSerializer(serializers.Serializer):
    display_name = serializers.CharField(required=False, max_length=150)
    username = serializers.CharField(required=False, allow_blank=True, max_length=254)
    password = serializers.CharField(required=False, max_length=500, write_only=True, trim_whitespace=False)
    smtp_host = serializers.CharField(required=False, max_length=253)
    smtp_port = serializers.IntegerField(required=False, min_value=1, max_value=65535)
    smtp_security = serializers.ChoiceField(choices=SecurityMode.choices, required=False)
    is_active = serializers.BooleanField(required=False)
    daily_limit = serializers.IntegerField(required=False, min_value=1)
    use_for_sending = serializers.BooleanField(required=False)
    send_channel = serializers.ChoiceField(choices=SendChannel.choices, required=False)
    imap_enabled = serializers.BooleanField(required=False)
    imap_host = serializers.CharField(required=False, allow_blank=True, max_length=255)
    imap_port = serializers.IntegerField(required=False, min_value=1, max_value=65535)
    imap_security = serializers.ChoiceField(choices=SecurityMode.choices, required=False)
    signature = serializers.CharField(required=False, allow_blank=True, max_length=2000, trim_whitespace=False)
    resume = serializers.BooleanField(required=False)

    def validate_signature(self, value):
        value = "\n".join(line.rstrip() for line in value.replace("\r\n", "\n").strip().split("\n"))
        if set(re.findall(r"\{\{\s*(\w+)\s*\}\}", value)) - {"sender_name"} or re.search(r"\{\{(?!\s*sender_name\s*\}\})", value):
            raise serializers.ValidationError("签名里只能用 {{sender_name}}（发件人名字）这一个空。")
        return value

    def validate_imap_host(self, value):
        return clean_host(value)

    def validate_smtp_host(self, value):
        value = clean_host(value)
        if not value:
            raise serializers.ValidationError("请填发信服务器地址。")
        return value

    def validate_password(self, value):
        if not value.strip():
            raise serializers.ValidationError("不改密码就不要提交这一项。")
        return value


class MailboxReceiveTestSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    error_code = serializers.CharField()
    message = serializers.CharField()
    new_messages = serializers.IntegerField()


# ---- AI 模型设置 ----
REASONING_CHOICES = ["", "low", "medium", "high", "xhigh", "max"]


class AISettingsReadSerializer(serializers.Serializer):
    provider = serializers.CharField()
    provider_source = serializers.ChoiceField(choices=["page", "env"])
    openai_model = serializers.CharField()
    openai_base_url = serializers.CharField()
    reasoning_effort = serializers.CharField()
    input_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4, allow_null=True)
    output_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4, allow_null=True)
    cached_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4, allow_null=True)
    classify_replies = serializers.BooleanField()
    grading_rules = serializers.CharField()
    default_grading_rules = serializers.CharField()
    env_key_available = serializers.BooleanField()
    updated_at = serializers.DateTimeField(allow_null=True)
    updated_by_name = serializers.CharField()


class AIKeySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    hint = serializers.CharField()
    is_active = serializers.BooleanField()
    priority = serializers.IntegerField()
    last_used_at = serializers.DateTimeField(allow_null=True)
    last_error_code = serializers.CharField()
    last_error_at = serializers.DateTimeField(allow_null=True)
    calls_30d = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()
    cost_usd = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)
    balance_usd = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    balance_recorded_at = serializers.DateTimeField(allow_null=True)
    spent_since_balance = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)
    remaining_usd = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)
    version = serializers.CharField()


class AIUsageSerializer(serializers.Serializer):
    calls = serializers.IntegerField()
    failed = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()
    cost_usd = serializers.DecimalField(max_digits=14, decimal_places=4, allow_null=True)


class AIModelOptionSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    input_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4)
    cached_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4)
    output_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4)


class AISettingsPageSerializer(serializers.Serializer):
    settings = AISettingsReadSerializer()
    keys = AIKeySerializer(many=True)
    reasoning_choices = serializers.ListField(child=serializers.CharField())
    models = AIModelOptionSerializer(many=True)
    usage_today = AIUsageSerializer()
    usage_30d = AIUsageSerializer()


class AISettingsPageResponseSerializer(serializers.Serializer):
    data = AISettingsPageSerializer()


class AISettingsUpdateSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=["fake", "openai", ""], required=False)
    openai_model = serializers.ChoiceField(choices=[""] + list(ai_services.MODELS), required=False, allow_blank=True)
    openai_base_url = serializers.URLField(max_length=250, required=False, allow_blank=True)
    reasoning_effort = serializers.ChoiceField(choices=REASONING_CHOICES, required=False, allow_blank=True)
    classify_replies = serializers.BooleanField(required=False)
    grading_rules = serializers.CharField(required=False, allow_blank=True, max_length=4000, trim_whitespace=True)

    def validate_openai_base_url(self, value):
        if value and not value.startswith("https://"):
            raise serializers.ValidationError("接口地址必须是 https。")
        return value


def _validate_api_key(value):
    if value and (len(value) < 20 or any(ch.isspace() for ch in value)):
        raise serializers.ValidationError("API Key 格式不对，请完整复制 OpenAI 后台给的 Key。")
    return value


class AIKeyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    api_key = serializers.CharField(max_length=500, write_only=True)

    def validate_api_key(self, value):
        return _validate_api_key(value)


class AIKeyUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    is_active = serializers.BooleanField(required=False)
    api_key = serializers.CharField(max_length=500, required=False, allow_blank=True, write_only=True)
    balance_usd = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, allow_null=True, required=False)
    make_primary = serializers.BooleanField(required=False)

    def validate_api_key(self, value):
        return _validate_api_key(value)


class AIConnectionTestRequestSerializer(serializers.Serializer):
    key_id = serializers.UUIDField(required=False, allow_null=True)


class AIConnectionTestSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    models = serializers.ListField(child=serializers.CharField())
    error_code = serializers.CharField()
    error = serializers.CharField()
    reply = serializers.CharField()
    model = serializers.CharField()
    key_name = serializers.CharField()
    latency_ms = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()


class AIConnectionTestResponseSerializer(serializers.Serializer):
    data = AIConnectionTestSerializer()


# ---- 开发信模板 ----
class TemplateLetterSerializer(serializers.ModelSerializer):
    placeholders = serializers.SerializerMethodField()

    class Meta:
        model = TemplateLetter
        fields = ["id", "step_number", "language_code", "variant", "subject", "body", "emphasis", "placeholders", "updated_at"]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_placeholders(self, obj):
        return sorted(set(template_rules.placeholders_in(obj.subject) + template_rules.placeholders_in(obj.body)))


class TemplateIssueSerializer(serializers.Serializer):
    level = serializers.ChoiceField(choices=["error", "warning"])
    message = serializers.CharField()
    step_number = serializers.IntegerField(allow_null=True)
    language_code = serializers.CharField()
    variant = serializers.CharField()


def _template_status(obj):
    if obj.is_active:
        return "ACTIVE"
    return "APPROVED" if obj.approved_at else "DRAFT"


class TemplateSetListSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    languages = serializers.SerializerMethodField()
    letter_count = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()

    class Meta:
        model = TemplateSet
        fields = ["id", "version", "name", "day_offsets", "is_sample", "is_active", "status", "languages", "letter_count",
                  "approved_at", "approved_by_name", "updated_at"]

    @extend_schema_field(serializers.ChoiceField(choices=["DRAFT", "APPROVED", "ACTIVE"]))
    def get_status(self, obj):
        return _template_status(obj)

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_languages(self, obj):
        return sorted({letter.language_code for letter in obj.letters.all()})

    @extend_schema_field(serializers.IntegerField())
    def get_letter_count(self, obj):
        return len(obj.letters.all())

    @extend_schema_field(serializers.CharField())
    def get_approved_by_name(self, obj):
        return getattr(obj.approved_by_employee, "display_name", "") or ""


class TemplateSetDetailSerializer(TemplateSetListSerializer):
    letters = serializers.SerializerMethodField()
    issues = serializers.SerializerMethodField()

    class Meta(TemplateSetListSerializer.Meta):
        fields = TemplateSetListSerializer.Meta.fields + ["notes", "letters", "issues"]

    @extend_schema_field(TemplateLetterSerializer(many=True))
    def get_letters(self, obj):
        letters = sorted(obj.letters.all(), key=lambda l: (l.step_number, l.language_code != "en", l.language_code, l.variant))
        return TemplateLetterSerializer(letters, many=True).data

    @extend_schema_field(TemplateIssueSerializer(many=True))
    def get_issues(self, obj):
        return [issue.as_dict() for issue in template_rules.check_template_set(obj, list(obj.letters.all()))]


class TemplateSetResponseSerializer(serializers.Serializer):
    data = TemplateSetDetailSerializer()


class TemplateSetWriteSerializer(serializers.Serializer):
    version = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=150)
    day_offsets = serializers.ListField(child=serializers.IntegerField(min_value=0), min_length=1, max_length=5)
    notes = serializers.CharField(required=False, allow_blank=True)


class TemplateSetUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    day_offsets = serializers.ListField(child=serializers.IntegerField(min_value=0), min_length=1, max_length=5, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)


class TemplateLetterWriteSerializer(serializers.Serializer):
    step_number = serializers.IntegerField(min_value=1, max_value=5)
    language_code = serializers.CharField(max_length=20)
    variant = serializers.ChoiceField(choices=LetterVariant.choices)
    subject = serializers.CharField(max_length=250)
    body = serializers.CharField(trim_whitespace=False)
    emphasis = serializers.ListField(child=serializers.CharField(max_length=300), required=False, default=list, max_length=10)


class TemplateCopySerializer(serializers.Serializer):
    version = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=150, required=False, allow_blank=True)


class TemplatePlaceholderSerializer(serializers.Serializer):
    name = serializers.CharField()
    label = serializers.CharField()
    filled_by = serializers.ChoiceField(choices=["ai", "system"])
    example = serializers.CharField()
    evidence_required = serializers.BooleanField()


class TemplateOptionsSerializer(serializers.Serializer):
    placeholders = TemplatePlaceholderSerializer(many=True)
    required_language = serializers.CharField()
    max_steps = serializers.IntegerField()


class TemplateOptionsResponseSerializer(serializers.Serializer):
    data = TemplateOptionsSerializer()


# ---- 开发信序列（审核） ----
class SequenceListSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="contact.company.name")
    company_id = serializers.UUIDField(source="contact.company_id")
    contact_id = serializers.UUIDField()
    contact_name = serializers.CharField(source="contact.full_name")
    status_label = serializers.CharField(source="get_status_display")
    owner_name = serializers.SerializerMethodField()
    variant = serializers.SerializerMethodField()
    needs_attention = serializers.SerializerMethodField()
    step_count = serializers.SerializerMethodField()
    kind_label = serializers.CharField(source="get_kind_display")

    class Meta:
        model = Sequence
        fields = ["id", "kind", "kind_label", "company_id", "company_name", "contact_id", "contact_name", "to_email", "language_code", "status", "status_label",
                  "stop_reason", "owner_name", "variant", "needs_attention", "step_count", "created_at", "started_at"]

    @extend_schema_field(serializers.CharField())
    def get_owner_name(self, obj):
        return getattr(obj.owner_employee, "display_name", "") or ""

    @extend_schema_field(serializers.ChoiceField(choices=["STANDARD", "EXPLORATORY", ""]))
    def get_variant(self, obj):
        return obj.generation.get("variant", "")

    @extend_schema_field(serializers.BooleanField())
    def get_needs_attention(self, obj):
        return bool(obj.generation.get("needs_attention"))

    @extend_schema_field(serializers.IntegerField())
    def get_step_count(self, obj):
        return len(obj.drafts.all())


class SequenceDraftSerializer(serializers.ModelSerializer):
    day_offset = serializers.SerializerMethodField()
    message_status = serializers.SerializerMethodField()
    message_status_label = serializers.SerializerMethodField()
    message_id = serializers.UUIDField(source="outbound_message_id", allow_null=True)
    sent_at = serializers.SerializerMethodField()
    emphasis = serializers.SerializerMethodField()

    class Meta:
        model = Draft
        fields = ["id", "step_number", "day_offset", "subject", "body", "emphasis", "subject_zh", "body_zh", "subject_local",
                  "body_local", "review_status",
                  "scheduled_at", "message_id", "message_status", "message_status_label", "sent_at"]

    @extend_schema_field(serializers.IntegerField())
    def get_day_offset(self, obj):
        days = obj.sequence.template_set.day_offsets if obj.sequence.template_set_id else []
        return days[obj.step_number - 1] if obj.step_number <= len(days) else 0

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_emphasis(self, obj):
        return obj.sequence.generation.get("emphasis", {}).get(str(obj.step_number), [])

    @extend_schema_field(serializers.CharField())
    def get_message_status(self, obj):
        return obj.outbound_message.status if obj.outbound_message_id else ""

    @extend_schema_field(serializers.CharField())
    def get_message_status_label(self, obj):
        return obj.outbound_message.get_status_display() if obj.outbound_message_id else ""

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_sent_at(self, obj):
        return obj.outbound_message.sent_at if obj.outbound_message_id else None


class SendLanguageSerializer(serializers.Serializer):
    english = serializers.BooleanField()


class SequenceEvidenceSerializer(serializers.Serializer):
    ref = serializers.CharField()
    source = serializers.CharField()
    url = serializers.CharField()
    text = serializers.CharField()


class SequenceDetailSerializer(SequenceListSerializer):
    email_status = serializers.CharField(source="contact.email_status")
    email_status_label = serializers.CharField(source="contact.get_email_status_display")
    drafts = serializers.SerializerMethodField()
    generation = serializers.JSONField()
    research = serializers.SerializerMethodField()
    evidence = serializers.SerializerMethodField()
    mailbox = serializers.SerializerMethodField()
    reply_to = serializers.SerializerMethodField()
    template_version = serializers.CharField(source="template_set.version", allow_null=True, default=None)
    poster = serializers.SerializerMethodField()
    reviewed_by_name = serializers.SerializerMethodField()
    ai_check = serializers.SerializerMethodField()
    local_language_label = serializers.SerializerMethodField()

    class Meta(SequenceListSerializer.Meta):
        fields = SequenceListSerializer.Meta.fields + [
            "email_status", "email_status_label", "poster", "drafts", "generation", "research", "evidence", "mailbox", "reply_to", "template_version",
            "reviewed_by_name", "reviewed_at", "ai_check", "local_language", "local_language_label", "send_english",
        ]


    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_poster(self, obj):
        """超级开发信第 2 封的海报；图片另外取（sequences/{id}/poster/）。"""
        from .. import super_letters

        poster = getattr(obj, "poster", None)
        if poster is None:
            return None
        words = {name: poster.texts[name] for name in ("kicker", "headline", "sub")}
        return {"photo": poster.photo, "photos": [{"id": photo.id, "caption": photo.caption} for photo in super_letters.poster_photos(poster)],
                **words, "zh": poster.texts_zh, "has_local": bool(poster.texts_local), "version": poster.updated_at.isoformat()}

    @extend_schema_field(serializers.CharField())
    def get_local_language_label(self, obj):
        from ..generation.localize import language_name

        return language_name(obj.local_language) if obj.local_language else ""

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_ai_check(self, obj):
        from ..letter_check import current

        return current(obj)

    @extend_schema_field(SequenceDraftSerializer(many=True))
    def get_drafts(self, obj):
        return SequenceDraftSerializer(sorted(obj.drafts.all(), key=lambda d: d.step_number), many=True).data

    @extend_schema_field(serializers.JSONField())
    def get_research(self, obj):
        draft = next(iter(obj.drafts.all()), None)
        research = draft.research if draft else None
        if research is None:
            return None
        summary = research.summary
        return {key: summary.get(key) for key in ("summary_zh", "business_type", "products", "buyer_needs", "brand", "notes_zh")} | {
            "created_at": research.created_at, "model_name": research.model_name}

    @extend_schema_field(SequenceEvidenceSerializer(many=True))
    def get_evidence(self, obj):
        from ..generation import evidence as evidence_mod

        return [{"ref": item.ref, "source": item.source, "url": item.url, "text": item.text}
                for item in evidence_mod.collect(obj.contact.company)]

    @extend_schema_field(serializers.CharField())
    def get_mailbox(self, obj):
        return f"{obj.mailbox.display_name} <{obj.mailbox.email_address}>" if obj.mailbox_id else ""

    @extend_schema_field(serializers.CharField())
    def get_reply_to(self, obj):
        return getattr(obj.owner_employee, "email", "") or ""

    @extend_schema_field(serializers.CharField())
    def get_reviewed_by_name(self, obj):
        return getattr(obj.reviewed_by_employee, "display_name", "") or ""


class SequenceResponseSerializer(serializers.Serializer):
    data = SequenceDetailSerializer()


class SequenceGenerateSerializer(serializers.Serializer):
    contact_id = serializers.UUIDField()


class LetterEditSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=400, allow_blank=True, trim_whitespace=False)
    body = serializers.CharField(max_length=8000, allow_blank=True, trim_whitespace=False)


class SuperOptionsSerializer(serializers.Serializer):
    """超级开发信的指令。pain 是痛点清单里的第几个；own_pain 是业务员自己写的。"""
    contact_id = serializers.UUIDField()
    pain = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    own_pain = serializers.CharField(max_length=300, required=False, allow_blank=True)
    product = serializers.CharField(max_length=40)
    second_product = serializers.CharField(max_length=40, required=False, allow_blank=True)
    model = serializers.CharField(max_length=20)
    hook = serializers.CharField(max_length=20)
    tone = serializers.CharField(max_length=20)
    follow_up = serializers.CharField(max_length=20)
    wait_days = serializers.IntegerField(min_value=1, max_value=10)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class SuperSentenceSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=500)


class PosterEditSerializer(serializers.Serializer):
    photo = serializers.CharField(max_length=100, required=False)
    kicker = serializers.CharField(max_length=80, required=False)
    headline = serializers.ListField(child=serializers.CharField(max_length=60), min_length=2, max_length=2, required=False)
    sub = serializers.CharField(max_length=160, required=False)


class SequenceValuesSerializer(serializers.Serializer):
    brand = serializers.CharField(max_length=200, required=False, allow_blank=True)
    product_category = serializers.CharField(max_length=200, required=False, allow_blank=True)
    buyer_need = serializers.CharField(max_length=300, required=False, allow_blank=True)
    custom_paragraph = serializers.CharField(max_length=1000, required=False, allow_blank=True, trim_whitespace=False)
    review_paragraph = serializers.CharField(max_length=1000, required=False, allow_blank=True, trim_whitespace=False)
    variant = serializers.ChoiceField(choices=["STANDARD", "EXPLORATORY"], required=False)


class SequenceRegenerateSerializer(serializers.Serializer):
    force_research = serializers.BooleanField(required=False, default=False)


class SequenceNoteSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


# ---- 收到的邮件（M4） ----
class InboundListSerializer(serializers.ModelSerializer):
    inbound_id = serializers.UUIDField(source="inbound.id")
    mailbox_address = serializers.CharField(source="inbound.mailbox.email_address")
    from_address = serializers.CharField(source="inbound.from_address")
    from_name = serializers.CharField(source="inbound.from_name")
    subject = serializers.CharField(source="inbound.subject")
    received_at = serializers.DateTimeField(source="inbound.received_at")
    category = serializers.CharField(source="inbound.category")
    category_label = serializers.CharField(source="inbound.get_category_display")
    classified_by = serializers.CharField(source="inbound.classified_by")
    classify_reason = serializers.CharField(source="inbound.classify_reason")
    action_taken = serializers.CharField(source="inbound.action_taken")
    counterpart_email = serializers.CharField(source="inbound.counterpart_email")
    company_name = serializers.SerializerMethodField()
    contact_name = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    handled = serializers.SerializerMethodField()
    ai_label_text = serializers.CharField(source="get_ai_label_display")

    class Meta:
        model = InboundLink
        fields = ["id", "inbound_id", "mailbox_address", "from_address", "from_name", "subject", "received_at", "category",
                  "category_label", "classified_by", "classify_reason", "action_taken", "counterpart_email", "company_id",
                  "company_name", "contact_id", "contact_name", "sequence_id", "owner_name", "handled", "handled_at",
                  "ai_label", "ai_label_text", "ai_summary_zh"]

    @extend_schema_field(serializers.CharField())
    def get_company_name(self, obj):
        return obj.company.name if obj.company_id else ""

    @extend_schema_field(serializers.CharField())
    def get_contact_name(self, obj):
        return obj.contact.full_name if obj.contact_id else ""

    @extend_schema_field(serializers.CharField())
    def get_owner_name(self, obj):
        return getattr(obj.owner_employee, "display_name", "") or ""

    @extend_schema_field(serializers.BooleanField())
    def get_handled(self, obj):
        return obj.handled_at is not None


class InboundDetailSerializer(InboundListSerializer):
    text_body = serializers.CharField(source="inbound.text_body")
    to_address = serializers.CharField(source="inbound.to_address")
    attachment_names = serializers.ListField(source="inbound.attachment_names", child=serializers.CharField())
    bounce_status = serializers.CharField(source="inbound.bounce_status")
    bounce_diagnostic = serializers.CharField(source="inbound.bounce_diagnostic")
    handled_by_name = serializers.SerializerMethodField()
    outbound_subject = serializers.SerializerMethodField()
    outbound_sent_at = serializers.SerializerMethodField()
    reply_sent = serializers.SerializerMethodField()
    can_reply = serializers.SerializerMethodField()

    class Meta(InboundListSerializer.Meta):
        fields = InboundListSerializer.Meta.fields + ["text_body", "to_address", "attachment_names", "bounce_status",
                                                      "bounce_diagnostic", "handled_by_name", "outbound_subject",
                                                      "outbound_sent_at", "reply_subject", "reply_body", "reply_check_zh",
                                                      "reply_drafted_at", "reply_sent", "can_reply"]

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_reply_sent(self, obj):
        from ..reply_drafts import reply_status

        return reply_status(obj)

    @extend_schema_field(serializers.BooleanField())
    def get_can_reply(self, obj) -> bool:
        mailbox = obj.inbound.mailbox
        return obj.inbound.category == "REPLY" and bool(mailbox and mailbox.is_active)

    @extend_schema_field(serializers.CharField())
    def get_handled_by_name(self, obj):
        return getattr(obj.handled_by_employee, "display_name", "") or ""

    @extend_schema_field(serializers.CharField())
    def get_outbound_subject(self, obj):
        outbound = obj.inbound.outbound_message
        return outbound.subject if outbound else ""

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_outbound_sent_at(self, obj):
        outbound = obj.inbound.outbound_message
        return outbound.sent_at if outbound else None


class InboundResponseSerializer(serializers.Serializer):
    data = InboundDetailSerializer()


class InboundHandleSerializer(serializers.Serializer):
    handled = serializers.BooleanField(default=True)


class InboundReclassifySerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=[c for c in InboundCategory.choices if c[0] != InboundCategory.UNCLASSIFIED])


class InboundReplySerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=250)
    body = serializers.CharField(max_length=20000)


class InboundSummarySerializer(serializers.Serializer):
    unhandled = serializers.IntegerField()
    categories = serializers.ListField(child=serializers.DictField())


# ---- 名单导入、核验、批量（M5） ----
class LeadGradeUpdateSerializer(serializers.Serializer):
    grade = serializers.ChoiceField(choices=[("", "交回系统")] + list(LeadGrade.choices), allow_blank=True)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000, default="")


class LeadUnfitSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(choices=UnfitReason.choices)
    note = serializers.CharField(required=False, allow_blank=True, max_length=100, default="")


class LeadBulkSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=500)
    action = serializers.ChoiceField(choices=["verify", "assign", "generate"])
    owner_id = serializers.UUIDField(required=False, allow_null=True)


class SequenceQueueResultSerializer(serializers.Serializer):
    message = serializers.CharField()


class LeadBulkResultSerializer(serializers.Serializer):
    action = serializers.CharField()
    count = serializers.IntegerField()
    skipped = serializers.IntegerField()
    message = serializers.CharField()


class ImportBatchListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    uploaded_by_name = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    owner_id = serializers.UUIDField(source="owner_employee_id", read_only=True, allow_null=True)
    counts = serializers.SerializerMethodField()

    class Meta:
        model = ImportBatch
        fields = ["id", "file_name", "status", "status_label", "uploaded_by_name", "owner_id", "owner_name", "counts", "result",
                  "created_at", "imported_at"]

    @extend_schema_field(serializers.CharField())
    def get_uploaded_by_name(self, obj):
        return getattr(obj.uploaded_by_employee, "display_name", "") or ""

    @extend_schema_field(serializers.CharField())
    def get_owner_name(self, obj):
        return getattr(obj.owner_employee, "display_name", "") or ""

    @extend_schema_field(serializers.DictField())
    def get_counts(self, obj):
        return obj.analysis.get("counts", {})


class ImportBatchDetailSerializer(ImportBatchListSerializer):
    fields_info = serializers.SerializerMethodField()
    version = serializers.SerializerMethodField()

    class Meta(ImportBatchListSerializer.Meta):
        fields = ImportBatchListSerializer.Meta.fields + ["headers", "mapping", "decisions", "analysis", "fields_info", "version",
                                                         "source_channel_id", "source_options"]

    source_channel_id = serializers.UUIDField(read_only=True, allow_null=True)
    source_options = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_source_options(self, obj):
        from ..models import ChannelKind, SearchChannel

        channels = SearchChannel.objects.filter(kind=ChannelKind.IMPORT, is_enabled=True)
        return [{"value": str(channel.pk), "label": channel.name} for channel in channels]

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_fields_info(self, obj):
        from ..imports import FIELDS

        return [{"value": key, "label": label, "required": key == "company_name"} for key, (label, _) in FIELDS.items()]

    def get_version(self, obj) -> str:
        return etag_for_instance(obj)


class ImportBatchResponseSerializer(serializers.Serializer):
    data = ImportBatchDetailSerializer()


class ImportUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    owner_id = serializers.UUIDField(required=False, allow_null=True)


class ImportUpdateSerializer(serializers.Serializer):
    mapping = serializers.DictField(child=serializers.IntegerField(allow_null=True), required=False)
    decisions = serializers.DictField(child=serializers.CharField(allow_blank=True), required=False)
    owner_id = serializers.UUIDField(required=False)
    source_channel_id = serializers.UUIDField(required=False, allow_null=True)

