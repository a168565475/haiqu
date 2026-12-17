"""BOM 导入只提供一页设置，不能通过通用管理表单增删配置。"""
from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import path
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import APIException

from apps.core.identity_switch_services import MARKER
from apps.organizations.models import Employee, EmployeeStatus

from .import_policy import current_policy, save_policy
from .models import BomImportPolicy


class ImportPolicyForm(forms.Form):
    allowed_employees = forms.ModelMultipleChoiceField(
        label="允许导入的员工", required=False, widget=forms.CheckboxSelectMultiple,
        queryset=Employee.objects.filter(
            status=EmployeeStatus.ACTIVE, archived_at=None, user__is_active=True,
        ).only("employee_code", "display_name"),
        error_messages={"invalid_choice": "名单里有不可选的员工，请刷新后重新核对。"},
    )
    draft_only = forms.BooleanField(label="暂停确认导入单", required=False)
    ai_create_enabled = forms.BooleanField(label="允许 AI 新建品名和属性选项", required=False)
    revision = forms.CharField(widget=forms.HiddenInput, strip=False)

    def clean(self):
        data = super().clean()
        # CheckboxInput 默认会把任意非空字符串都视为勾选，不能据此开放建档。
        for key in ("draft_only", "ai_create_enabled"):
            values = self.data.getlist(key)
            if len(values) > 1 or (values and values[0].lower() not in {"on", "true", "false"}):
                raise forms.ValidationError("开关值无效，请重新核对。")
        return data


@admin.register(BomImportPolicy)
class BomImportPolicyAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        user = request.user
        return (user.is_active and user.is_staff and user.is_superuser
                and MARKER not in request.session and not getattr(request, "_identity_context", None))

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [path("", self.admin_site.admin_view(self.changelist_view),
                     name="boms_bomimportpolicy_changelist")]

    @method_decorator(require_http_methods(["GET", "POST"]))
    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        status = 200
        if request.method == "POST":
            form = ImportPolicyForm(request.POST)
            status = 400
            if form.is_valid():
                data = form.cleaned_data
                try:
                    save_policy(
                        request, employee_ids={employee.pk for employee in data["allowed_employees"]},
                        draft_only=data["draft_only"], ai_create_enabled=data["ai_create_enabled"],
                        revision=data["revision"],
                    )
                except APIException as exc:
                    status = exc.status_code
                    form.add_error(None, exc.detail if isinstance(exc.detail, str) else "名单或设置无效，请重新核对。")
                else:
                    self.message_user(request, "已保存 BOM 导入设置。")
                    return redirect("admin:boms_bomimportpolicy_changelist")
        else:
            policy = current_policy()
            form = ImportPolicyForm(initial={
                "revision": policy.revision,
                "draft_only": policy.draft_only,
                "ai_create_enabled": policy.ai_create_enabled,
                "allowed_employees": list(policy.allowed_employees.values_list("pk", flat=True)) if policy.pk else [],
            })
        return render(request, "admin/boms/import_policy.html", {
            **self.admin_site.each_context(request), "title": "BOM 导入设置", "form": form,
        }, status=status)
