"""后台只提供生成和吊销，禁止用 Django 通用表单编辑候选人、凭证或授权状态。"""
import secrets

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import path
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import APIException

from apps.core.api.concurrency import etag_for_instance
from apps.core.auth import active_employee_for
from apps.wecom.middleware import WeComExceptionReporterFilter

from .journal_binding import bindings, is_preauthorized, manage_binding
from .models import MuseJournalBinding
from .oauth_serializers import BindingAction


def _operator(request):
    if (not request.user.is_staff or not request.user.is_superuser or request.session.get("_account_switch")
            or getattr(request, "_identity_context", None)):
        return None
    employee = active_employee_for(request.user)
    if employee and MuseJournalBinding.objects.filter(test_employee=employee, test_user=request.user).exists():
        return employee
    return None


def _status(binding):
    if binding.revoked_at:
        return "已吊销"
    if binding.grant_id and binding.grant.consumed_at:
        return "已连接"
    if binding.invite_digest:
        if binding.expires_at <= timezone.now():
            return "链接已过期"
        if binding.grant_id:
            return "等待连接" if binding.grant.expires_at > timezone.now() else "可重试"
        return "已预授权" if is_preauthorized(binding) else "待授权"
    if binding.grant_id:
        return "需重新生成"
    return "未生成"


@admin.register(MuseJournalBinding)
class JournalBindingAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return bool(_operator(request))

    def has_view_permission(self, request, obj=None):
        return bool(_operator(request))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [path("", self.admin_site.admin_view(self.changelist_view),
                     name="assistant_api_musejournalbinding_changelist")]

    @method_decorator(require_http_methods(["GET", "POST"]))
    @sensitive_variables()
    def changelist_view(self, request, extra_context=None):
        request.exception_reporter_filter = WeComExceptionReporterFilter()
        actor = _operator(request)
        if not actor or request.GET:
            raise PermissionDenied
        if request.method == "POST":
            if request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
                raise PermissionDenied
            params = BindingAction(data=request.POST)
            if not params.is_valid():
                return JsonResponse({"error": "请核对操作和绑定员工。"}, status=400)
            try:
                result = manage_binding(actor, request.headers.get("If-Match"), params.validated_data)
            except APIException as exc:
                return JsonResponse({"error": str(exc.detail)}, status=exc.status_code)
            response = JsonResponse(result)
            response["Cross-Origin-Resource-Policy"] = "same-origin"
        else:
            nonce = secrets.token_urlsafe(24)
            entries = [
                {"binding": binding, "status": _status(binding), "version": etag_for_instance(binding),
                 "target": "test" if binding.testing else "manager"}
                for binding in bindings().filter(test_employee=actor, test_user=request.user).order_by("testing")
            ]
            response = render(request, "assistant_api/journal_binding.html", {
                "entries": entries, "nonce": nonce,
            })
            response["Content-Security-Policy"] = (
                f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
                "connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
            )
        response["Referrer-Policy"] = "no-referrer"
        response["Cross-Origin-Opener-Policy"] = "same-origin"
        return response
