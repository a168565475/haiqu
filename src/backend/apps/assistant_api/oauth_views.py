import logging
import re
import secrets
import time
from urllib.parse import urlencode
from uuid import uuid4

from django.core.cache import caches
from django.core.exceptions import RequestDataTooBig
from django.http import HttpResponseRedirect, JsonResponse, QueryDict
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions
from rest_framework.parsers import FormParser, JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.wecom.client import CACHE_ERRORS
from apps.wecom.middleware import WeComExceptionReporterFilter

from .oauth_serializers import (
    AUTH_CODE, ISSUER, SCOPE, Authorization, Exchange, ExchangeResponse, OAuthError, Registration, RegistrationResponse,
)
from .journal_binding import binding_role, invite_digest, is_preauthorized, open_invitation
from .oauth_services import bound_client, exchange_code, issue_code, register_client
from .views import AssistantThrottle


FLOW_KEY = "muse_journal_consent"
TEST_FLOW_KEY = "muse_journal_test_consent"
FLOW_SECONDS = 900
logger = logging.getLogger("assistant_api.access")
INVALID = "请在 Muse 中使用完整的一次性授权地址重新发起连接。"
EXPIRED = "授权链接已失效，请管理员重新生成。"
RETRY = "这次确认已提交或已被替换。如未连接，请返回 Muse 用原链接重新发起连接。"
DENIED = "绑定账号或权限已变化，请联系管理员核对。"


@require_GET
def metadata(request):
    return JsonResponse({
        "issuer": ISSUER, "authorization_endpoint": ISSUER + "/oauth/authorize",
        "token_endpoint": ISSUER + "/oauth/token", "registration_endpoint": ISSUER + "/oauth/register",
        "token_endpoint_auth_methods_supported": ["none"], "code_challenge_methods_supported": ["S256"],
        "scopes_supported": [SCOPE], "response_types_supported": ["code"], "grant_types_supported": [AUTH_CODE],
    })


class OAuthThrottle(AssistantThrottle):
    def get_cache_key(self, request, view):
        return f"muse:oauth:{request.path}:{request.META.get('REMOTE_ADDR', 'unknown')}"


class PublicEndpoint(APIView):
    # 公开客户端只使用请求体，不能用 ERP 会话、Basic 或客户端密钥换证。
    authentication_classes = ()
    permission_classes = (AllowAny,)
    renderer_classes = (JSONRenderer,)
    throttle_classes = (OAuthThrottle,)
    http_method_names = ("post",)

    @sensitive_variables()
    def initial(self, request, *args, **kwargs):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        request._request.sensitive_post_parameters = "__ALL__"
        super().initial(request, *args, **kwargs)
        if request.query_params:
            self.rejected_fields = "query:forbidden"
        elif "Authorization" in request.headers:
            self.rejected_fields = "authorization:forbidden"
        elif len(request.body) > 16384:
            self.rejected_fields = "body:too_large"
        elif not isinstance(request.data, dict):
            self.rejected_fields = "body:expected_object"
        else:
            forbidden = {"client_secret", "client_assertion", "access_token", "refresh_token"} & set(request.data)
            if not forbidden:
                return
            self.rejected_fields = ",".join(f"{name}:forbidden" for name in sorted(forbidden))
        raise exceptions.ParseError()

    def handle_exception(self, exc):
        if isinstance(exc, exceptions.Throttled):
            return Response({"error": "temporarily_unavailable"}, status=429)
        if isinstance(exc, CACHE_ERRORS):
            return Response({"error": "temporarily_unavailable"}, status=503)
        if isinstance(exc, exceptions.APIException):
            return Response({"error": "invalid_request"}, status=exc.status_code)
        return super().handle_exception(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        response["Pragma"] = "no-cache"
        response["Referrer-Policy"] = "no-referrer"
        return response


class RegisterView(PublicEndpoint):
    parser_classes = (JSONParser,)

    def handle_exception(self, exc):
        if isinstance(exc, RequestDataTooBig):
            self.rejected_fields = "body:too_large"
            return Response({"error": "invalid_request"}, status=400)
        return super().handle_exception(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if request.method == "POST" and response.status_code >= 400:
            fallback = {400: "body:invalid_json", 406: "accept:not_supported", 415: "content_type:not_supported",
                        429: "request:rate_limited", 503: "service:unavailable"}
            # 只使用服务端定义的字段和原因码。禁止写入原始请求、校验消息、响应体或请求头。
            reasons = getattr(self, "rejected_fields", fallback.get(response.status_code, "request:invalid"))
            error = response.data.get("error")
            if error not in {"invalid_redirect_uri", "invalid_client_metadata", "temporarily_unavailable"}:
                error = "invalid_request"
            logger.warning("event=muse_dcr_rejected endpoint=/oauth/register status=%d error=%s fields=%s",
                           response.status_code, error, reasons)
        return response

    @extend_schema(request=Registration, responses={201: RegistrationResponse, 400: OAuthError, 429: OAuthError,
                                                     503: OAuthError}, auth=[])
    @sensitive_variables()
    def post(self, request):
        serializer = Registration(data=request.data)
        if not serializer.is_valid():
            issues = []
            for name in serializer.fields:
                if name in serializer.errors:
                    details = serializer.errors[name]
                    reason = details[0].code if isinstance(details, list) else "invalid_item"
                    issues.append(f"{name}:{reason}")
            self.rejected_fields = ",".join(issues)
            error = "invalid_redirect_uri" if "redirect_uris" in serializer.errors else "invalid_client_metadata"
            return Response({"error": error}, status=400)
        params = serializer.validated_data
        client = register_client(params["redirect_uris"])
        if not client:
            self.rejected_fields = "redirect_uris:callback_not_enabled"
            return Response({"error": "invalid_redirect_uri"}, status=400)
        return Response({**params, "client_id": str(client.pk),
                         "client_id_issued_at": int(client.registered_at.timestamp())}, status=201)


class TokenView(PublicEndpoint):
    parser_classes = (FormParser,)

    @extend_schema(request=Exchange, responses={200: ExchangeResponse, 400: OAuthError, 429: OAuthError,
                                                 503: OAuthError}, auth=[])
    @sensitive_variables()
    def post(self, request):
        serializer = Exchange(data=request.data)
        if not serializer.is_valid():
            error = "unsupported_grant_type" if "grant_type" in serializer.errors else "invalid_request"
            return Response({"error": error}, status=400)
        secret = exchange_code(serializer.validated_data)
        if not secret:
            return Response({"error": "invalid_grant"}, status=400)
        return Response({"access_token": secret, "token_type": "Bearer", "scope": SCOPE})


@sensitive_variables()
def protect_authorization_request(request):
    request.exception_reporter_filter = WeComExceptionReporterFilter()
    raw = request.META.get("QUERY_STRING", "")
    # 正式站外层代理从请求行移除整个查询串，避免下游代理在异常时写入原文。
    # 转交的内容与普通查询串一样不可信。两种来源不能混用，校验规则完全相同。
    forwarded = request.META.pop("HTTP_X_HAIQU_MUSE_SECRET_QUERY", "")
    request.GET = QueryDict("")
    for name in ("QUERY_STRING", "RAW_URI", "REQUEST_URI"):
        if name in request.META:
            request.META[name] = "" if name == "QUERY_STRING" else request.path
    request.muse_has_query = bool(raw or forwarded)
    if raw and forwarded:
        return
    params = QueryDict(raw or forwarded, mutable=True, encoding=request.encoding)
    values = params.pop("t", [])
    if request.method == "GET" and len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{43}", values[0]):
        request.muse_invite_digest = invite_digest(values[0])
    # POST 只接受会话中的确认流程，不接受任何查询参数。
    request.GET = params


def consent_page(request, *, error=None, status=200, binding=None, flow=None):
    nonce = secrets.token_urlsafe(24)
    response = render(request, "assistant_api/journal_consent.html", {
        "nonce": nonce, "error": error, "binding": binding, "flow_id": flow["id"] if flow else "",
    }, status=status)
    callback = flow["params"]["redirect_uri"] if flow else ""
    response["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; form-action 'self' {callback}; "
        "frame-ancestors 'none'; base-uri 'none'"
    )
    return response


@sensitive_variables()
def authorization_response(request, flow, *, cancel=False):
    params = flow["params"]
    result = {"state": params["state"]} if "state" in params else {}
    if cancel:
        result["error"] = "access_denied"
    else:
        result["code"] = issue_code(flow)
        if not result["code"]:
            return consent_page(request, error=RETRY if open_invitation(flow["invite_digest"]) else EXPIRED, status=400)
    return HttpResponseRedirect(params["redirect_uri"] + "?" + urlencode(result))


@sensitive_variables()
def consent(request):
    if request.method == "GET":
        digest = getattr(request, "muse_invite_digest", None)
        binding = open_invitation(digest)
        if not binding:
            return consent_page(request, error=EXPIRED, status=400)
        serializer = Authorization(data=request.GET)
        if not serializer.is_valid() or not bound_client(serializer.validated_data):
            return consent_page(request, error=INVALID, status=400)
        if not binding_role(binding):
            return consent_page(request, error=DENIED, status=403)
        flow = {"params": serializer.validated_data, "invite_digest": digest,
                "previous_grant": str(binding.grant_id or ""),
                "id": uuid4().hex, "expires": time.time() + FLOW_SECONDS}
        # 预批来自指定管理员签发的正式邀请。仅完整的 Muse 请求可回跳，无需 ERP 会话。
        if is_preauthorized(binding):
            purpose = (request.headers.get("Sec-Purpose", "") + " " + request.headers.get("Purpose", "")).lower()
            if "prefetch" in purpose or "prerender" in purpose:
                return consent_page(request, error=INVALID, status=400)
            return authorization_response(request, flow)
        request.session[TEST_FLOW_KEY if binding.testing else FLOW_KEY] = flow
        return consent_page(request, binding=binding, flow=flow)

    # 两个标签页可分别确认正式和测试授权。用途由服务端已验证的链接确定。
    key = next((name for name in (FLOW_KEY, TEST_FLOW_KEY)
                if name in request.session and request.POST.getlist("flow") == [request.session[name]["id"]]), None)
    flow = request.session[key] if key else None
    if (not flow or flow["expires"] <= time.time() or getattr(request, "muse_has_query", True)
            or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or request.POST.getlist("decision") not in (["allow"], ["cancel"])):
        return consent_page(request, error=INVALID, status=400)
    binding = open_invitation(flow.get("invite_digest"))
    if not binding:
        return consent_page(request, error=EXPIRED, status=400)
    params = flow["params"]
    if not bound_client(params):
        return consent_page(request, error=INVALID, status=400)
    if not binding_role(binding):
        return consent_page(request, error=DENIED, status=403)
    # 同意与取消竞争时只准第一个决定生效，授权码兑换另有数据库行锁。
    if not caches["configuration"].add("muse:journal:decision:" + flow["id"], 1, timeout=FLOW_SECONDS):
        return consent_page(request, error=INVALID, status=400)
    request.session.pop(key)
    return authorization_response(request, flow, cancel=request.POST["decision"] == "cancel")


@never_cache
@xframe_options_deny
@require_http_methods(["GET", "POST"])
@csrf_protect
@sensitive_post_parameters()
@sensitive_variables()
def authorize(request):
    request.exception_reporter_filter = WeComExceptionReporterFilter()
    try:
        response = consent(request)
    except CACHE_ERRORS:
        response = consent_page(request, error="授权服务暂时不可用，请稍后从 Muse 重试。", status=503)
    if request.method == "GET":
        logger.info("event=muse_authorize_get status=%d invite_supplied=%s",
                    response.status_code, bool(getattr(request, "muse_invite_digest", None)))
    # 表单需要保留本站 Origin 供 Django 校验。仅传站点来源，回跳不携带授权页参数。
    response["Referrer-Policy"] = "strict-origin" if response.status_code == 200 else "no-referrer"
    return response
