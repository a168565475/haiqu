from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.mailer.models import OutboundMessage, Suppression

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
