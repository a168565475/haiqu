from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.attendance.punch_services import punch_identity
from apps.core.api.permissions import HasActiveEmployee
from .client import WeComClient, WeComError
from .views import WeComUpstreamFailure


class LocationPageSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=2048, trim_whitespace=False)

    def validate_url(self, value):
        page = self.context["erp_origin"] + "/m/attendance/punch"
        if (value.partition("?")[0] != page or "#" in value or "\\" in value
                or any(ord(char) <= 32 or ord(char) == 127 for char in value)):
            raise serializers.ValidationError("请从 ERP 企微应用的打卡页进入，并检查该站点是否已配置为可信域名。")
        return value


class LocationSignatureSerializer(serializers.Serializer):
    corpId = serializers.CharField()
    agentId = serializers.CharField()
    timestamp = serializers.IntegerField()
    nonceStr = serializers.CharField()
    signature = serializers.CharField()


class LocationSignatureResponseSerializer(serializers.Serializer):
    data = LocationSignatureSerializer()


class AttendanceLocationSignatureView(APIView):
    permission_classes = [IsAuthenticated, HasActiveEmployee]

    @extend_schema(request=LocationPageSerializer, responses={
        200: LocationSignatureResponseSerializer, 400: OpenApiResponse(description="打卡页地址无效"),
        401: OpenApiResponse(description="请先登录"),
        403: OpenApiResponse(description="员工身份、企业绑定或 CSRF 无效"),
        409: OpenApiResponse(description="企业微信应用配置不完整"),
        502: OpenApiResponse(description="企微票据获取失败"),
    })
    def post(self, request):
        config, _ = punch_identity(request)
        query = LocationPageSerializer(data=request.data, context={"erp_origin": config.erp_origin})
        query.is_valid(raise_exception=True)
        try:
            signed = WeComClient(config).location_signature(query.validated_data["url"])
        except WeComError as exc:
            raise WeComUpstreamFailure(exc.message) from None
        return Response({"data": signed})
