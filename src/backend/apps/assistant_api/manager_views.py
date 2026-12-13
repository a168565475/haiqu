import re

from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import OpenApiResponse, extend_schema

from apps.core.audit import write_audit_log
from apps.wecom.journal_services import require_journal_access
from apps.wecom.middleware import WeComExceptionReporterFilter

from .manager_serializers import ManagerJournalQuery, ManagerJournalResponse
from .manager_services import manager_journals
from .models import JOURNAL_READ
from .views import FactoryView


class ManagerJournalsView(FactoryView):
    required_scope = JOURNAL_READ
    http_method_names = ["get", "options"]

    def check_permissions(self, request):
        super().check_permissions(request)
        require_journal_access(request)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        token = getattr(request, "_auth", None)
        if token is not None and request.method == "GET":
            values = request.query_params.getlist("date")
            date = values[0] if len(values) == 1 and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", values[0]) else None
            write_audit_log(actor_employee=token.employee, object_type="MUSE_WORK_JOURNALS",
                            object_id=token.employee_id, action="READ",
                            after_data={"date": date, "status": response.status_code,
                                        "stale": getattr(self, "stale", None)})
        return response

    @extend_schema(
        parameters=[ManagerJournalQuery], responses={
            200: ManagerJournalResponse,
            400: OpenApiResponse(description="仅接受一个 YYYY-MM-DD 格式的日报所属日期"),
            401: OpenApiResponse(description="凭据、员工或绑定岗位失效"),
            403: OpenApiResponse(description="缺少工作日报专属范围或查看工作日志权限"),
            429: OpenApiResponse(description="请求过于频繁"),
            502: OpenApiResponse(description="企微读取失败且没有完整快照"),
            503: OpenApiResponse(description="企微应用或日报模板未配置或已变更"),
        },
        description="北京时间日报所属日，按服务端模板分组，一次返回全部记录。统计未知时人数及名单均为 null。",
    )
    @sensitive_variables()
    def get(self, request):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        params = ManagerJournalQuery(data=request.query_params)
        params.is_valid(raise_exception=True)
        data, warnings = manager_journals(request, **params.validated_data)
        self.stale = data["stale"]
        return self.envelope(data, warnings=warnings)
