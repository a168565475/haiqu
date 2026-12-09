from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.api.concurrency import etag_for_instance
from apps.mailer.models import Mailbox, OutboundMessage, SendSettings, Suppression

from ..models import CompanyType, LeadCompany, LeadContact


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
class AISettingsReadSerializer(serializers.Serializer):
    provider = serializers.CharField()
    provider_source = serializers.ChoiceField(choices=["page", "env"])
    api_key_set = serializers.BooleanField()
    api_key_hint = serializers.CharField()
    api_key_source = serializers.ChoiceField(choices=["page", "env", ""])
    openai_model = serializers.CharField()
    openai_base_url = serializers.CharField()
    updated_at = serializers.DateTimeField(allow_null=True)
    updated_by_name = serializers.CharField()


class AIUsageSerializer(serializers.Serializer):
    calls = serializers.IntegerField()
    failed = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()


class AISettingsPageSerializer(serializers.Serializer):
    settings = AISettingsReadSerializer()
    usage_today = AIUsageSerializer()
    usage_30d = AIUsageSerializer()


class AISettingsPageResponseSerializer(serializers.Serializer):
    data = AISettingsPageSerializer()


class AISettingsUpdateSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=["fake", "openai", ""], required=False)
    openai_model = serializers.CharField(max_length=100, required=False, allow_blank=True)
    openai_base_url = serializers.URLField(max_length=250, required=False, allow_blank=True)
    api_key = serializers.CharField(max_length=500, required=False, allow_blank=True, write_only=True, trim_whitespace=True)
    clear_api_key = serializers.BooleanField(required=False)

    def validate_api_key(self, value):
        if value and (len(value) < 20 or any(ch.isspace() for ch in value)):
            raise serializers.ValidationError("API Key 格式不对，请完整复制 OpenAI 后台给的 Key。")
        return value

    def validate_openai_base_url(self, value):
        if value and not value.startswith("https://"):
            raise serializers.ValidationError("接口地址必须是 https。")
        return value


class AIConnectionTestSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    models = serializers.ListField(child=serializers.CharField())
    error_code = serializers.CharField()
    error = serializers.CharField()
    reply = serializers.CharField()
    model = serializers.CharField()
    latency_ms = serializers.IntegerField()
    input_tokens = serializers.IntegerField()
    output_tokens = serializers.IntegerField()


class AIConnectionTestResponseSerializer(serializers.Serializer):
    data = AIConnectionTestSerializer()
