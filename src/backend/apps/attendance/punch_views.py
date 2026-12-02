from math import isfinite

from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.wecom.client import CACHE_ERRORS, WeComError
from apps.wecom.middleware import WeComExceptionReporterFilter
from apps.workshop_reporting.api.punch_reports import PunchReportInput
from . import punch_services
from .serializers import EmptySerializer, StrictSerializer
from .views import IF_MATCH


class PunchCoordinatesSerializer(StrictSerializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if any(isinstance(self.initial_data[field], bool) or not isfinite(attrs[field]) for field in ("latitude", "longitude")):
            raise serializers.ValidationError("经纬度必须是有效数值。")
        return attrs


class PunchLocationSerializer(PunchCoordinatesSerializer):
    name = serializers.CharField()
    detail = serializers.CharField(allow_blank=True)
    radius_m = serializers.IntegerField()


class PunchSubmission(PunchCoordinatesSerializer):
    shift = serializers.ChoiceField(choices=["morning", "evening"], required=False)
    report_lines = PunchReportInput(many=True, required=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get("report_lines") and attrs.get("shift") != "evening":
            raise serializers.ValidationError({"report_lines": "只有下班打卡可以填写报工数量。"})
        return attrs


class PunchRecordSerializer(serializers.Serializer):
    kind = serializers.CharField()
    erp_shift = serializers.ChoiceField(choices=["morning", "evening"], required=False)
    time = serializers.DateTimeField()
    location = serializers.CharField(allow_blank=True)
    exception = serializers.CharField(allow_blank=True)


class PunchStateSerializer(serializers.Serializer):
    employee_name = serializers.CharField()
    can_repeat = serializers.BooleanField()
    date = serializers.DateField()
    rule_name = serializers.CharField(allow_blank=True)
    locations = PunchLocationSerializer(many=True)
    records = PunchRecordSerializer(many=True)
    blocked_reason = serializers.CharField(allow_blank=True)
    etag = serializers.CharField()


class PunchStateResponse(serializers.Serializer):
    data = PunchStateSerializer()


class PunchReceiptSerializer(serializers.Serializer):
    time = serializers.DateTimeField()
    location = serializers.CharField()


class PunchReceiptResponse(serializers.Serializer):
    data = PunchReceiptSerializer()


PUNCH_ERRORS = {code: OpenApiResponse(description=message) for code, message in (
    (400, "参数无效或超出打卡范围"), (401, "未登录"), (403, "员工身份或 CSRF 校验未通过"),
    (409, "打卡规则、绑定或提交状态冲突"), (502, "企微请求失败或回执待核对"), (503, "打卡状态服务不可用"),
)}


@method_decorator(never_cache, name="dispatch")
class PersonalPunchView(APIView):
    def initial(self, request, *args, **kwargs):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        if isinstance(exc, WeComError):
            error = APIException(exc.message)
            error.status_code, error.api_error_code = exc.status, exc.code
            exc = error
        elif isinstance(exc, CACHE_ERRORS):
            exc = APIException("打卡状态服务暂时不可用，请稍后刷新企业微信打卡记录。")
            exc.status_code = 503
        return super().handle_exception(exc)

    @extend_schema(responses={200: PunchStateResponse, **PUNCH_ERRORS})
    def get(self, request):
        query = EmptySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = punch_services.punch_status(request)
        return Response({"data": data}, headers={"ETag": data["etag"]})

    @extend_schema(request=PunchSubmission, parameters=[IF_MATCH], responses={
        200: PunchReceiptResponse, 412: OpenApiResponse(description="打卡规则或记录已变化"),
        428: OpenApiResponse(description="缺少 If-Match"), **PUNCH_ERRORS})
    def post(self, request):
        coords = PunchSubmission(data=request.data)
        coords.is_valid(raise_exception=True)
        return Response({"data": punch_services.submit_punch(request, **coords.validated_data)})
