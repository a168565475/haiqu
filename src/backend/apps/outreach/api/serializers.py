from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.api.concurrency import etag_for_instance
from apps.mailer.models import Mailbox, OutboundMessage, SendSettings, Suppression

from .. import templates as template_rules
from ..models import CompanyType, LeadCompany, LeadContact, LetterVariant, TemplateLetter, TemplateSet


class OutreachOwnerSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    display_name = serializers.CharField()


class LeadContactSerializer(serializers.ModelSerializer):
    email_status_label = serializers.CharField(source="get_email_status_display", read_only=True)

    class Meta:
        model = LeadContact
        fields = [
            "id", "full_name", "title", "email", "email_status", "email_status_label", "phone",
            "linkedin_url", "is_decision_maker", "language_code",
        ]


class LeadCompanyListSerializer(serializers.ModelSerializer):
    company_type_label = serializers.CharField(source="get_company_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    grade_label = serializers.CharField(source="get_grade_display", read_only=True)
    owner = OutreachOwnerSerializer(source="owner_employee", allow_null=True, read_only=True)
    contact_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = LeadCompany
        fields = [
            "id", "name", "website_url", "website_domain", "country_code", "company_type", "company_type_label",
            "grade", "grade_label", "status", "status_label", "owner", "contact_count", "created_at",
        ]


class LeadCompanyDetailSerializer(LeadCompanyListSerializer):
    contacts = serializers.SerializerMethodField()

    class Meta(LeadCompanyListSerializer.Meta):
        fields = LeadCompanyListSerializer.Meta.fields + ["grade_reason", "notes", "contacts", "updated_at"]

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


class OutboundMessageSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = OutboundMessage
        fields = [
            "id", "from_address", "to_address", "subject", "status", "status_label",
            "scheduled_at", "sent_at", "error_code", "created_at",
        ]


class OutboundMessageDetailSerializer(OutboundMessageSerializer):
    class Meta(OutboundMessageSerializer.Meta):
        fields = OutboundMessageSerializer.Meta.fields + [
            "from_name", "reply_to", "recipient_country", "text_body", "html_body", "attempt_count",
            "error_detail", "message_id", "updated_at",
        ]


class SendSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SendSettings
        fields = ["daily_limit", "window_start_hour", "window_end_hour", "min_gap_seconds", "max_gap_seconds",
                  "fallback_timezone", "updated_at"]
        read_only_fields = ["updated_at"]
        extra_kwargs = {
            "daily_limit": {"min_value": 1, "max_value": 5000},
            "window_start_hour": {"min_value": 0, "max_value": 23},
            "window_end_hour": {"min_value": 1, "max_value": 24},
            "min_gap_seconds": {"min_value": 0, "max_value": 3600},
            "max_gap_seconds": {"min_value": 0, "max_value": 3600},
        }


class MailboxSummarySerializer(serializers.ModelSerializer):
    sent_today = serializers.IntegerField(read_only=True)
    version = serializers.SerializerMethodField()

    class Meta:
        model = Mailbox
        fields = ["id", "email_address", "display_name", "smtp_host", "is_active", "daily_limit", "sent_today", "version"]
        read_only_fields = ["id", "email_address", "display_name", "smtp_host"]
        extra_kwargs = {"daily_limit": {"min_value": 1, "max_value": 500}}

    def get_version(self, obj) -> str:
        return etag_for_instance(obj)


class SendTodaySerializer(serializers.Serializer):
    sent = serializers.IntegerField()
    limit = serializers.IntegerField()
    remaining = serializers.IntegerField()


class SendSettingsPageSerializer(serializers.Serializer):
    settings = SendSettingsSerializer()
    today = SendTodaySerializer()
    queued = serializers.IntegerField()
    mailboxes = MailboxSummarySerializer(many=True)


class SendSettingsPageResponseSerializer(serializers.Serializer):
    data = SendSettingsPageSerializer()


class MailboxUpdateSerializer(serializers.Serializer):
    is_active = serializers.BooleanField(required=False)
    daily_limit = serializers.IntegerField(required=False, min_value=1, max_value=500)


# ---- AI 模型设置 ----
REASONING_CHOICES = ["", "none", "minimal", "low", "medium", "high", "xhigh"]
PRICE_FIELD = dict(max_digits=10, decimal_places=4, min_value=0, allow_null=True, required=False)


class AISettingsReadSerializer(serializers.Serializer):
    provider = serializers.CharField()
    provider_source = serializers.ChoiceField(choices=["page", "env"])
    openai_model = serializers.CharField()
    openai_base_url = serializers.CharField()
    reasoning_effort = serializers.CharField()
    input_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4, allow_null=True)
    output_price_per_m = serializers.DecimalField(max_digits=10, decimal_places=4, allow_null=True)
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


class AISettingsPageSerializer(serializers.Serializer):
    settings = AISettingsReadSerializer()
    keys = AIKeySerializer(many=True)
    reasoning_choices = serializers.ListField(child=serializers.CharField())
    usage_today = AIUsageSerializer()
    usage_30d = AIUsageSerializer()


class AISettingsPageResponseSerializer(serializers.Serializer):
    data = AISettingsPageSerializer()


class AISettingsUpdateSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=["fake", "openai", ""], required=False)
    openai_model = serializers.CharField(max_length=100, required=False, allow_blank=True)
    openai_base_url = serializers.URLField(max_length=250, required=False, allow_blank=True)
    reasoning_effort = serializers.ChoiceField(choices=REASONING_CHOICES, required=False, allow_blank=True)
    input_price_per_m = serializers.DecimalField(**PRICE_FIELD)
    output_price_per_m = serializers.DecimalField(**PRICE_FIELD)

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
        fields = ["id", "step_number", "language_code", "variant", "subject", "body", "placeholders", "updated_at"]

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
