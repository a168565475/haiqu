"""考勤模块公共 API 基类与异常定义。"""
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.core.api.permissions import HasActiveEmployee
from apps.wecom.middleware import WeComExceptionReporterFilter
from . import selectors, services


IF_MATCH = OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)
ERROR_RESPONSES = {
    400: OpenApiResponse(description="参数不符合契约"),
    403: OpenApiResponse(description="登录、有效员工、考勤权限或CSRF校验未通过"),
    409: OpenApiResponse(description="任务或配置冲突"),
    503: OpenApiResponse(description="尚未执行考勤数据库迁移"),
}


class AttendanceUnavailable(APIException):
    status_code = 503
    api_error_code = "ATTENDANCE_UNAVAILABLE"
    default_detail = "考勤模块尚未执行已审阅的数据库迁移。"


@method_decorator(never_cache, name="dispatch")
class AttendanceView(APIView):
    permission_classes = [IsAuthenticated, HasActiveEmployee]
    sync_access = False

    def initial(self, request, *args, **kwargs):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        super().initial(request, *args, **kwargs)
        services.require_access(request, sync=self.sync_access)
        if not selectors.schema_is_ready():
            raise AttendanceUnavailable()
