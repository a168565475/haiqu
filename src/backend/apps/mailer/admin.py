"""发件邮箱、收发记录与退订名单的后台页面。

权限走 Django 模型权限（ERP 角色经 ErpModelBackend 映射到权限组）。
任何页面都不允许删除：发送记录要留痕，退订名单删了就可能给退订客户再发信。
"""
from django import forms
from django.contrib import admin

from apps.outreach.normalization import normalize_email

from .credentials import encrypt_password
from .models import InboundMessage, Mailbox, OutboundMessage, Suppression


class ViewOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class MailboxForm(forms.ModelForm):
    password = forms.CharField(
        label="邮箱密码或授权码",
        required=False,
        strip=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="只写入、不回显；修改时留空表示保持原密码。",
    )

    class Meta:
        model = Mailbox
        exclude = ["password_ciphertext"]

    def clean_email_address(self):
        # 模型 save() 才做规范化，唯一性校验要在这里先按规范化后的值做，否则重复地址会在保存时报 500。
        value = normalize_email(self.cleaned_data["email_address"])
        if not value:
            raise forms.ValidationError("邮箱地址格式不正确。")
        if Mailbox.objects.filter(email_address=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("该发件邮箱已存在。")
        return value

    def clean(self):
        cleaned = super().clean()
        if not self.instance.password_ciphertext and not cleaned.get("password"):
            self.add_error("password", "新建邮箱必须填写密码或授权码。")
        return cleaned

    def save(self, commit=True):
        password = self.cleaned_data.get("password")
        if password:
            self.instance.password_ciphertext = encrypt_password(password)
        return super().save(commit=commit)


@admin.register(Mailbox)
class MailboxAdmin(admin.ModelAdmin):
    form = MailboxForm
    list_display = ["email_address", "display_name", "owner_employee", "send_channel", "daily_limit", "is_active", "has_password"]
    list_filter = ["is_active", "smtp_security", "send_channel"]
    search_fields = ["email_address", "display_name", "username"]
    raw_id_fields = ["owner_employee"]
    # 发信方式只在「发信设置」页改，那里会先确认畅邮已配置
    readonly_fields = ["send_channel", "imap_last_uid", "source_system", "external_id", "created_at", "updated_at"]

    @admin.display(boolean=True, description="已设密码")
    def has_password(self, obj):
        return bool(obj.password_ciphertext)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OutboundMessage)
class OutboundMessageAdmin(ViewOnlyAdmin):
    list_display = ["to_address", "subject", "status", "mailbox", "scheduled_at", "sent_at", "source_system"]
    list_filter = ["status", "source_system"]
    search_fields = ["to_address", "subject", "message_id", "idempotency_key"]
    date_hierarchy = "created_at"


@admin.register(InboundMessage)
class InboundMessageAdmin(ViewOnlyAdmin):
    list_display = ["from_address", "subject", "category", "mailbox", "received_at"]
    list_filter = ["category", "source_system"]
    search_fields = ["from_address", "subject", "message_id"]
    date_hierarchy = "received_at"


class SuppressionForm(forms.ModelForm):
    class Meta:
        model = Suppression
        fields = ["email", "domain", "reason", "detail"]

    def clean_email(self):
        raw = self.cleaned_data.get("email", "").strip()
        value = normalize_email(raw) if raw else ""
        if raw and not value:
            raise forms.ValidationError("邮箱格式不正确。")
        if value and Suppression.objects.filter(email=value).exists():
            raise forms.ValidationError("该邮箱已在禁止发送名单中。")
        return value

    def clean_domain(self):
        value = self.cleaned_data.get("domain", "").strip().lower().lstrip("@")
        if value and Suppression.objects.filter(domain=value).exists():
            raise forms.ValidationError("该域名已在禁止发送名单中。")
        return value

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get("email")) == bool(cleaned.get("domain")):
            raise forms.ValidationError("邮箱和域名必须且只能填写一项。")
        return cleaned


@admin.register(Suppression)
class SuppressionAdmin(admin.ModelAdmin):
    """可以人工新增退订；已有记录不可修改或删除。"""

    form = SuppressionForm
    list_display = ["email", "domain", "reason", "detail", "source_system", "created_at"]
    list_filter = ["reason", "source_system"]
    search_fields = ["email", "domain", "detail"]
    fields = ["email", "domain", "reason", "detail", "source_system", "external_id", "created_at"]
    readonly_fields = ["source_system", "external_id", "created_at"]

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False
