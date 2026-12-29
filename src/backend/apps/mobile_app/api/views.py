from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_control.module_policy import has_permission
from apps.core.api.permissions import HasActiveEmployee
from apps.core.auth import active_employee_for

from .. import services, workbench
from ..access import role_titles
from ..todo import todo_for
from .serializers import (
    AppConfigResponseSerializer, DeviceRegistrationSerializer, PasswordChangeSerializer,
    RegisteredDeviceResponseSerializer, TodoResponseSerializer,
)


class MobileAppView(APIView):
    """手机 App 的接口都继承它：开关关着时一律 404。"""

    permission_classes = [IsAuthenticated, HasActiveEmployee]

    def initial(self, request, *args, **kwargs):
        if not settings.MOBILE_APP_ENABLED:
            raise NotFound()
        super().initial(request, *args, **kwargs)


class AppConfigView(MobileAppView):
    """版本信息；登录后再加上这个人能用什么。"""

    permission_classes = [AllowAny]

    @extend_schema(responses=AppConfigResponseSerializer)
    def get(self, request):
        data = {
            "min_version": settings.MOBILE_APP_MIN_VERSION,
            "latest_version": settings.MOBILE_APP_LATEST_VERSION,
            "download_url": settings.MOBILE_APP_DOWNLOAD_URL,
        }
        employee = active_employee_for(request.user)
        if employee is not None:
            request.employee = employee
            data.update({
                "assistant": has_permission(request, "assistant.use_assistant"),
                "workbench": workbench.entries_for(request),
                "profile": {"display_name": employee.display_name, "role_titles": role_titles(request)},
            })
        return Response({"data": data})


class DeviceListView(MobileAppView):
    """登录后和每次打开 App 时调用。"""

    @extend_schema(request=DeviceRegistrationSerializer, responses=RegisteredDeviceResponseSerializer)
    def post(self, request):
        serializer = DeviceRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device = services.register_device(request, serializer.validated_data)
        return Response({"data": {
            "device_id": device.device_id, "session_expires_at": request.session.get_expiry_date()}})


class DeviceDetailView(MobileAppView):
    """退出登录时作废这台手机。"""

    @extend_schema(responses={204: None})
    def delete(self, request, device_id):
        services.revoke_device(request, device_id)
        return Response(status=204)


class TodoView(MobileAppView):
    """待办页的看板和分段，加上工作台入口上的数字。"""

    @extend_schema(responses=TodoResponseSerializer)
    def get(self, request):
        return Response({"data": todo_for(request)})


class PasswordView(MobileAppView):
    """本人改密码。"""

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_password(request, **serializer.validated_data)
        return Response(status=204)
