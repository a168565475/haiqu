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
from .approval_services import export_approvals, print_approvals, require_approval_access, saved_approvals, sync
from .client import WeComError
from .credentials import CredentialError
from .directory_serializers import StrictSerializer
from .middleware import WeComExceptionReporterFilter
from .selectors import get_config

MAX_DAYS = 31
MAX_PRINT = 100
MAX_PRINT_WITH_FILES = 30
NUMBER = r"\A[0-9A-Za-z_-]{1,64}\Z"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ERRORS = {400: OpenApiResponse(description="日期或单号无效"),
          403: OpenApiResponse(description="未登录或没有打印审批单的权限"),
          502: OpenApiResponse(description="企业微信拒绝、不可用或审批数据不完整"),
          503: OpenApiResponse(description="企业微信应用尚未启用或配置不完整")}


class ApprovalQuery(StrictSerializer):
    start = serializers.DateField()
    end = serializers.DateField()

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not date(2016, 1, 1) <= attrs["start"] <= attrs["end"] <= timezone.localdate():
            raise serializers.ValidationError({"start": "请选择有效的提交日期，不能晚于今天。"})
        if attrs["end"] - attrs["start"] >= timedelta(days=MAX_DAYS):
            raise serializers.ValidationError({"end": f"一次最多查 {MAX_DAYS} 天。"})
        return attrs


class ApprovalPrintInput(StrictSerializer):
    numbers = serializers.ListField(child=serializers.RegexField(NUMBER),
                                    min_length=1, max_length=MAX_PRINT)

    attachments = serializers.BooleanField(default=False, help_text="附件跟在每张单后面一起打")

    def validate_numbers(self, value):
        return list(dict.fromkeys(value))

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs["attachments"] and len(attrs["numbers"]) > MAX_PRINT_WITH_FILES:
            raise serializers.ValidationError({"numbers": f"带附件时一次最多打 {MAX_PRINT_WITH_FILES} 张。"})
        return attrs


class ApprovalExportInput(ApprovalQuery):
    numbers = serializers.ListField(child=serializers.RegexField(NUMBER), min_length=1, max_length=2000)

    def validate_numbers(self, value):
        return list(dict.fromkeys(value))


class ApprovalRow(serializers.Serializer):
    id = serializers.CharField(help_text="审批编号")
    type = serializers.CharField()
    applicant = serializers.CharField()
    department = serializers.CharField()
    reason = serializers.CharField(allow_blank=True)
    attachments = serializers.IntegerField(help_text="附件个数，含审批意见和备注里的")
    amount = serializers.DecimalField(max_digits=20, decimal_places=2, allow_null=True)
    submitted_at = serializers.IntegerField()
    status = serializers.CharField(help_text="审批状态：审批中、已通过、已驳回等")
    printable = serializers.BooleanField(help_text="已通过的才能打印")
    passed_at = serializers.IntegerField(allow_null=True)
    printed_at = serializers.DateTimeField(allow_null=True)
    printed_by = serializers.CharField(allow_blank=True)


class ApprovalPage(serializers.Serializer):
    data = ApprovalRow(many=True)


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
        return get_config(), values.validated_data

    def handle_exception(self, exc):
        if isinstance(exc, (WeComError, CredentialError)):
            exc = ApprovalReadFailure(exc.message)
        return super().handle_exception(exc)


class ApprovalView(ApprovalEndpoint):
    @staticmethod
    def rows(config, params):
        return Response(ApprovalPage({"data": saved_approvals(config, **params)}).data)

    @extend_schema(parameters=[ApprovalQuery], responses={200: ApprovalPage, **ERRORS},
                   description="ERP 里存着的审批单，按提交日期查，不向企业微信读取。")
    def get(self, request):
        return self.rows(*self.parameters(request, ApprovalQuery, request.query_params))

    @extend_schema(request=ApprovalQuery, responses={200: ApprovalPage, **ERRORS},
                   description="从企业微信补上没读过的、更新还没批完的，存下来后返回这段日期的全部。")
    def post(self, request):
        config, params = self.parameters(request, ApprovalQuery, request.data)
        if not config.enabled or not config.secret_ciphertext:
            raise ApprovalUnavailable()
        sync(config, **params)
        return self.rows(config, params)


class ApprovalPrintView(ApprovalEndpoint):
    @extend_schema(request=ApprovalPrintInput, responses={(200, "application/pdf"): OpenApiTypes.BINARY, **ERRORS},
                   description="把存着的这些审批单合成一个 PDF，并记下谁打印了哪几张。")
    def post(self, request):
        config, params = self.parameters(request, ApprovalPrintInput, request.data)
        content = print_approvals(request, config, **params)
        return HttpResponse(content, content_type="application/pdf",
                            headers={"Content-Disposition": 'inline; filename="approvals.pdf"'})


class ApprovalExportView(ApprovalEndpoint):
    @extend_schema(request=ApprovalExportInput, responses={(200, XLSX): OpenApiTypes.BINARY, **ERRORS},
                   description="把列表里的这些审批单导出成 Excel：明细、按部门、按人。")
    def post(self, request):
        config, params = self.parameters(request, ApprovalExportInput, request.data)
        return HttpResponse(export_approvals(request, config, **params), content_type=XLSX,
                            headers={"Content-Disposition": 'attachment; filename="approvals.xlsx"'})
