"""员工本人从 ERP 会话领取或撤销令牌，并给大工作簿生成限时编号。"""
import secrets

from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.access_control.selectors import current_assignments
from apps.core.auth import active_employee_for
from apps.core.identity_switch_services import MARKER
from apps.wecom.middleware import WeComExceptionReporterFilter
from .identity import manage_token, require_access, token_state
from .workbooks import UPLOAD_LIMITS_MIB, load_book


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
@csrf_protect
@sensitive_variables()
def setup(request):
    request.exception_reporter_filter = WeComExceptionReporterFilter()
    employee = active_employee_for(request.user)
    user_switched = getattr(request, "_identity_context", None) or request.session.get(MARKER)
    ctx = {"nonce": secrets.token_urlsafe(18), "url": request.build_absolute_uri(reverse("bom-import-mcp")),
           "upload_limits": UPLOAD_LIMITS_MIB}
    status = 200
    if not employee or user_switched:
        ctx.update(error="请用本人账号登录 ERP 后返回本页，切换身份期间不能领取令牌。", anonymous=not employee)
        status = 403
    else:
        request.employee = employee
        ctx["employee"] = employee
        ctx["roles"] = [a.role_profile for a in current_assignments(employee).select_related("role_profile")]
        try:
            action = request.POST.get("action") if request.method == "POST" else None
            if action == "revoke":
                manage_token(request, revoke=True)
                ctx["message"] = "已撤销本人的 BOM 令牌。"
            else:
                require_access(request)
                ctx["allowed"] = True
                if action == "issue":
                    ctx["secret"] = manage_token(request, role_id=request.POST.get("role"))
                elif action == "upload":
                    files = request.FILES.getlist("workbook")
                    if len(files) != 1:
                        raise ValidationError("请一次选择一份 Excel 原表。")
                    ctx["book"] = load_book(employee, files[0].name, files[0].chunks())
                elif request.method == "POST":
                    raise ValidationError("请选择领取、撤销或读取工作簿。")
        except APIException as exc:
            ctx["error"] = exc.detail[0] if isinstance(exc.detail, list) else str(exc.detail)
            status = exc.status_code
            if isinstance(exc, PermissionDenied):
                ctx["allowed"] = False
        ctx.update(token_state(employee))
    response = render(request, "boms/import_mcp.html", ctx, status=status)
    # 同站表单需要有效 Origin 供 Django CSRF 校验，对外部站点不发送来源。
    response["Referrer-Policy"] = "same-origin"
    response["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{ctx['nonce']}'; script-src 'nonce-{ctx['nonce']}'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response
