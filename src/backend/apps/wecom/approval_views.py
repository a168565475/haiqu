from datetime import date, timedelta

from django.http import HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import HasActiveEmployee
from .approval_services import approval_page, print_approvals, require_approval_access
from .client import WeComError
from .directory_serializers import StrictSerializer
from .middleware import WeComExceptionReporterFilter
from .selectors import get_config

MAX_DAYS = 31
MAX_PRINT = 100
ERRORS = {400: OpenApiResponse(description="日期、游标或单号无效"),
          403: OpenApiResponse(description="未登录或没有打印审批单的权限"),
          502: OpenApiResponse(description="企业微信拒绝、不可用或审批数据不完整"),
          503: OpenApiResponse(description="企业微信应用尚未启用或配置不完整")}


class ApprovalQuery(StrictSerializer):
    start = serializers.DateField()
    end = serializers.DateField()
    cursor = serializers.CharField(max_length=512, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not date(2016, 1, 1) <= attrs["start"] <= attrs["end"] <= timezone.localdate():
            raise serializers.ValidationError({"start": "请选择有效的提交日期，不能晚于今天。"})
        if attrs["end"] - attrs["start"] >= timedelta(days=MAX_DAYS):
            raise serializers.ValidationError({"end": f"一次最多查 {MAX_DAYS} 天。"})
        return attrs


class ApprovalPrintInput(StrictSerializer):
    numbers = serializers.ListField(child=serializers.RegexField(r"\A[0-9A-Za-z_-]{1,64}\Z"),
                                    min_length=1, max_length=MAX_PRINT)

    def validate_numbers(self, value):
        return list(dict.fromkeys(value))


class ApprovalRow(serializers.Serializer):
    id = serializers.CharField(help_text="审批编号")
    type = serializers.CharField()
    applicant = serializers.CharField()
    department = serializers.CharField()
    reason = serializers.CharField(allow_blank=True)
    amount = serializers.DecimalField(max_digits=20, decimal_places=2, allow_null=True)
    submitted_at = serializers.IntegerField()
    passed_at = serializers.IntegerField(allow_null=True)
    printed_at = serializers.DateTimeField(allow_null=True)
    printed_by = serializers.CharField(allow_blank=True)


class ApprovalPage(serializers.Serializer):
    data = ApprovalRow(many=True)
    next_cursor = serializers.CharField(allow_blank=True, help_text="空表示读完了")


class ApprovalUnavailable(APIException):
    status_code = 503
    api_error_code = "APPROVAL_UNAVAILABLE"
    default_detail = "当前环境没有启用企业微信应用，请联系管理员检查企业微信配置。"


class ApprovalReadFailure(APIException):
    status_code = 502
    api_error_code = "APPROVAL_READ_FAILED"


@method_decorator(never_cache, name="dispatch")
class ApprovalEndpoint(APIView):
    permission_classes = [IsAuthenticated, HasActiveEmployee]

    @sensitive_variables()
    def parameters(self, request, input_type, data):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        require_approval_access(request)
        values = input_type(data=data)
        values.is_valid(raise_exception=True)
        config = get_config()
        if not config.enabled or not config.secret_ciphertext:
            raise ApprovalUnavailable()
        return config, values.validated_data

    def handle_exception(self, exc):
        if isinstance(exc, WeComError):
            exc = ApprovalReadFailure(exc.message)
        return super().handle_exception(exc)


class ApprovalView(ApprovalEndpoint):
    @extend_schema(parameters=[ApprovalQuery], responses={200: ApprovalPage, **ERRORS},
                   description="按提交日期列出已通过的报销、付款审批。一页可能一张都没有，next_cursor 为空才算读完。")
    def get(self, request):
        config, params = self.parameters(request, ApprovalQuery, request.query_params)
        return Response(ApprovalPage(approval_page(config, **params)).data)


class ApprovalPrintView(ApprovalEndpoint):
    @extend_schema(request=ApprovalPrintInput, responses={(200, "application/pdf"): OpenApiTypes.BINARY, **ERRORS},
                   description="重新读取这些审批单，合成一个 PDF，并记下谁打印了哪几张。")
    def post(self, request):
        config, params = self.parameters(request, ApprovalPrintInput, request.data)
        content = print_approvals(request, config, params["numbers"])
        return HttpResponse(content, content_type="application/pdf",
                            headers={"Content-Disposition": 'inline; filename="approvals.pdf"'})
