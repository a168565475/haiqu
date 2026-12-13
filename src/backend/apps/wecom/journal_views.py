from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_control.module_policy import has_permission
from apps.core.api.permissions import HasActiveEmployee
from .client import WeComError
from .journal_client import WorkJournalClient
from .journal_selectors import journal_page, journal_statistics
from .journal_serializers import JournalPage, JournalQuery, JournalStatisticsQuery, JournalStatisticsResponse
from .middleware import WeComExceptionReporterFilter
from .selectors import get_config


ERRORS = {400: OpenApiResponse(description="日期、游标或模板无效"),
          403: OpenApiResponse(description="未登录或没有查看工作日志权限"),
          502: OpenApiResponse(description="企业微信拒绝、不可用或汇报数据不完整"),
          503: OpenApiResponse(description="企业微信应用尚未启用或配置不完整")}


class JournalUnavailable(APIException):
    status_code = 503
    api_error_code = "JOURNAL_UNAVAILABLE"
    default_detail = "当前环境尚未启用企业微信应用，请联系管理员检查企业微信配置。"


class JournalReadFailure(APIException):
    status_code = 502
    api_error_code = "JOURNAL_READ_FAILED"


@method_decorator(never_cache, name="dispatch")
class JournalView(APIView):
    permission_classes = [IsAuthenticated, HasActiveEmployee]

    @sensitive_variables()
    def read(self, request, query_type, selector, output):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        if not has_permission(request, "wecom.view_workjournal"):
            raise PermissionDenied("当前账号没有查看工作日志的权限。")
        query = query_type(data=request.query_params)
        query.is_valid(raise_exception=True)
        config = get_config()
        if not config.enabled or not config.secret_ciphertext:
            raise JournalUnavailable()
        try:
            result = selector(WorkJournalClient(config), **query.validated_data)
        except WeComError as error:
            raise JournalReadFailure(error.message) from None
        return Response(output(result).data)

    @extend_schema(parameters=[JournalQuery], responses={200: JournalPage, **ERRORS})
    def get(self, request):
        return self.read(request, JournalQuery, journal_page, JournalPage)


class JournalStatisticsView(JournalView):
    @extend_schema(parameters=[JournalStatisticsQuery], responses={200: JournalStatisticsResponse, **ERRORS})
    def get(self, request):
        return self.read(request, JournalStatisticsQuery, journal_statistics, JournalStatisticsResponse)
