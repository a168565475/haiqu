"""获客线索、模板与序列的后台页面（M1 阶段的查看工具，业务页面后续再做）。

权限走 Django 模型权限（ERP 角色经 ErpModelBackend 映射到权限组）。
不提供删除：数据之间是 PROTECT 外键，停用请用归档字段。
研究、证据、序列、草稿由程序生成，只读。
"""
from django import forms
from django.contrib import admin

from .models import (
    CompanyResearch, Draft, Evidence, LeadCompany, LeadContact, Sequence, TemplateLetter, TemplateSet,
)
from .normalization import normalize_domain, normalize_email

ARCHIVE_FIELDS = ["archived_at", "archived_by_employee", "archive_reason"]
SOURCE_FIELDS = ["source_system", "external_id", "legacy_source_data", "created_at", "updated_at"]


class NoDeleteAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


class ViewOnlyAdmin(NoDeleteAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ViewOnlyInline(admin.TabularInline):
    extra = 0
    show_change_link = True
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class LeadCompanyForm(forms.ModelForm):
    class Meta:
        model = LeadCompany
        exclude = ARCHIVE_FIELDS + SOURCE_FIELDS[:3]

    def clean_website_url(self):
        # 域名在 save() 时才规范化；活动公司的域名唯一，需在表单里先查重，否则保存时报 500。
        url = self.cleaned_data.get("website_url", "").strip()
        domain = normalize_domain(url)
        if url and not domain:
            raise forms.ValidationError("无法从官网地址识别出域名。")
        if domain:
            clash = LeadCompany.objects.filter(website_domain=domain, archived_at__isnull=True).exclude(pk=self.instance.pk).first()
            if clash:
                raise forms.ValidationError(f"域名 {domain} 已属于公司「{clash.name}」。")
        return url


class LeadContactForm(forms.ModelForm):
    class Meta:
        model = LeadContact
        exclude = ARCHIVE_FIELDS + SOURCE_FIELDS[:3]

    def clean(self):
        cleaned = super().clean()
        raw = (cleaned.get("email") or "").strip()
        email = normalize_email(raw)
        if raw and not email:
            self.add_error("email", "邮箱格式不正确。")
        company = cleaned.get("company")
        if email and company and LeadContact.objects.filter(
            company=company, email_normalized=email, archived_at__isnull=True,
        ).exclude(pk=self.instance.pk).exists():
            self.add_error("email", "该公司下已有这个邮箱的联系人。")
        return cleaned


class ContactInline(ViewOnlyInline):
    model = LeadContact
    fields = ["full_name", "title", "email", "email_status", "is_decision_maker", "archived_at"]
    readonly_fields = fields


@admin.register(LeadCompany)
class LeadCompanyAdmin(NoDeleteAdmin):
    form = LeadCompanyForm
    list_display = ["name", "website_domain", "country_code", "company_type", "grade", "status", "owner_employee", "source_system", "archived_at"]
    list_filter = ["grade", "status", "company_type", "source_system", "country_code"]
    search_fields = ["name", "normalized_name", "website_domain", "external_id"]
    raw_id_fields = ["owner_employee"]
    readonly_fields = ["normalized_name", "website_domain", *SOURCE_FIELDS, *ARCHIVE_FIELDS]
    inlines = [ContactInline]


@admin.register(LeadContact)
class LeadContactAdmin(NoDeleteAdmin):
    form = LeadContactForm
    list_display = ["full_name", "email", "company", "title", "email_status", "is_decision_maker", "source_system", "archived_at"]
    list_filter = ["email_status", "is_decision_maker", "source_system"]
    search_fields = ["full_name", "email_normalized", "company__name", "external_id"]
    raw_id_fields = ["company"]
    readonly_fields = ["email_normalized", *SOURCE_FIELDS, *ARCHIVE_FIELDS]
    list_select_related = ["company"]


@admin.register(Evidence)
class EvidenceAdmin(ViewOnlyAdmin):
    list_display = ["company", "source_type", "url", "retrieved_at"]
    list_filter = ["source_type"]
    search_fields = ["company__name", "url", "excerpt"]
    list_select_related = ["company"]


@admin.register(CompanyResearch)
class CompanyResearchAdmin(ViewOnlyAdmin):
    list_display = ["company", "need_status", "model_name", "prompt_version", "expires_at", "created_at"]
    list_filter = ["need_status", "model_name"]
    search_fields = ["company__name"]
    list_select_related = ["company"]


class TemplateLetterInline(admin.StackedInline):
    model = TemplateLetter
    extra = 0
    can_delete = False
    raw_id_fields = ["approved_by_employee"]


@admin.register(TemplateSet)
class TemplateSetAdmin(NoDeleteAdmin):
    list_display = ["version", "name", "is_active", "approved_by_employee", "approved_at"]
    list_filter = ["is_active"]
    raw_id_fields = ["approved_by_employee"]
    readonly_fields = ["created_at", "updated_at"]
    inlines = [TemplateLetterInline]


class DraftInline(ViewOnlyInline):
    model = Draft
    fields = ["step_number", "subject", "review_status", "scheduled_at", "outbound_message"]
    readonly_fields = fields


@admin.register(Sequence)
class SequenceAdmin(ViewOnlyAdmin):
    list_display = ["to_email", "contact", "owner_employee", "mailbox", "status", "started_at", "source_system"]
    list_filter = ["status", "source_system"]
    search_fields = ["to_email", "contact__full_name", "contact__company__name", "external_id"]
    list_select_related = ["contact", "mailbox"]
    inlines = [DraftInline]


@admin.register(Draft)
class DraftAdmin(ViewOnlyAdmin):
    list_display = ["sequence", "step_number", "subject", "review_status", "scheduled_at"]
    list_filter = ["review_status", "step_number"]
    search_fields = ["sequence__to_email", "subject"]
    list_select_related = ["sequence"]
