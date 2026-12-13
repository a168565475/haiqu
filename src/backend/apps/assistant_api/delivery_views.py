import secrets

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import APIException, PermissionDenied

from apps.wecom.client import CACHE_ERRORS
from apps.wecom.credentials import CredentialError
from apps.wecom.middleware import WeComExceptionReporterFilter

from .journal_delivery import receive_journal_token


@never_cache
@xframe_options_deny
@require_http_methods(["GET", "POST"])
@csrf_protect
@sensitive_variables()
def journal_token_page(request):
    request.exception_reporter_filter = WeComExceptionReporterFilter()
    nonce = secrets.token_urlsafe(24)
    context = {"nonce": nonce, "anonymous": not request.user.is_authenticated}
    status = 200
    try:
        if request.method == "POST" and request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            raise PermissionDenied("请从 ERP 本人领取页操作。")
        result = receive_journal_token(request)
        if request.method == "POST":
            return JsonResponse({"token": result}, headers={"Cross-Origin-Resource-Policy": "same-origin"})
        context["version"], context["expires"] = result
    except APIException as exc:
        context["error"], status = str(exc.detail), exc.status_code
    except (*CACHE_ERRORS, CredentialError):
        context["error"], status = "安全交付服务暂时不可用，请稍后再试。", 503
    if request.method == "POST":
        return JsonResponse({"error": context["error"]}, status=status)
    response = render(request, "assistant_api/journal_token.html", context, status=status)
    if "version" in context:
        response["ETag"] = context["version"]
    response["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )
    response["Referrer-Policy"] = "no-referrer"
    response["Cross-Origin-Opener-Policy"] = "same-origin"
    return response
