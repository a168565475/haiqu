from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import HasActiveEmployee
from .client import WeComError
from .journal_client import WorkJournalClient
from .journal_selectors import day_etag, journal_page, journal_statistics, saved_day
from .journal_serializers import (
    JournalDateQuery, JournalDayResponse, JournalPage, JournalQuery, JournalStatisticsQuery, JournalStatisticsResponse,
)
from .journal_services import refresh_day, require_journal_access
from .middleware import WeComExceptionReporterFilter
from .selectors import get_config
from .views import IF_MATCH


ERRORS = {400: OpenApiResponse(description="日期、游标或模板无效"),
          403: OpenApiResponse(description="未登录或没有查看工作日志权限"),
          502: OpenApiResponse(description="企业微信拒绝、不可用或汇报数据不完整"),
          503: OpenApiResponse(description="企业微信应用尚未启用或配置不完整")}
DAY_ETAG = OpenApiParameter("ETag", str, OpenApiParameter.HEADER, response=[200],
                            description="该日记录版本，首次没有记录时也返回")


class JournalUnavailable(APIException):
    status_code = 503
    api_error_code = "JOURNAL_UNAVAILABLE"
    default_detail = "当前环境尚未启用企业微信应用，请联系管理员检查企业微信配置。"


class JournalReadFailure(APIException):
    status_code = 502
    api_error_code = "JOURNAL_READ_FAILED"


@method_decorator(never_cache, name="dispatch")
class JournalEndpoint(APIView):
    permission_classes = [IsAuthenticated, HasActiveEmployee]

    @sensitive_variables()
    def parameters(self, request, query_type):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        require_journal_access(request)
        query = query_type(data=request.data if request.method == "POST" else request.query_params)
        query.is_valid(raise_exception=True)
        config = get_config()
        if not config.enabled or not config.secret_ciphertext:
            raise JournalUnavailable()
        return config, query.validated_data

    def handle_exception(self, exc):
        if isinstance(exc, WeComError):
            exc = JournalReadFailure(exc.message)
        return super().handle_exception(exc)


class JournalView(JournalEndpoint):
    @sensitive_variables()
    def read(self, request, query_type, selector, output):
        config, params = self.parameters(request, query_type)
        result = selector(WorkJournalClient(config), **params)
        return Response(output(result).data)

    @extend_schema(parameters=[JournalQuery], responses={200: JournalPage, **ERRORS})
    def get(self, request):
        return self.read(request, JournalQuery, journal_page, JournalPage)


class JournalStatisticsView(JournalView):
    @extend_schema(parameters=[JournalStatisticsQuery], responses={200: JournalStatisticsResponse, **ERRORS})
    def get(self, request):
        return self.read(request, JournalStatisticsQuery, journal_statistics, JournalStatisticsResponse)


class JournalDayView(JournalEndpoint):
    @sensitive_variables()
    def day_response(self, config, date, day):
        result = {"data": day.records if day else [], "saved_at": day.updated_at if day else None}
        return Response(JournalDayResponse(result).data, headers={"ETag": day_etag(config, date, day)})

    @extend_schema(parameters=[JournalDateQuery, DAY_ETAG], responses={200: JournalDayResponse, **ERRORS},
                   description="只读 ERP 中已保存的完整提交日。saved_at 为空表示尚未读取过。")
    def get(self, request):
        config, params = self.parameters(request, JournalDateQuery)
        date = params["date"]
        return self.day_response(config, date, saved_day(config, date))

    @extend_schema(request=JournalDateQuery, parameters=[IF_MATCH, DAY_ETAG], responses={
        200: JournalDayResponse, **ERRORS,
        412: OpenApiResponse(description="配置或日志版本已变化，未覆盖已有数据"),
        428: OpenApiResponse(description="缺少 If-Match"),
    }, description="从企业微信读取整天的汇报，全部成功后替换该日内容。")
    def post(self, request):
        config, params = self.parameters(request, JournalDateQuery)
        date = params["date"]
        return self.day_response(config, date, refresh_day(request, config, date))
