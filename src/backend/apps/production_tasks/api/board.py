from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import HasActiveEmployee

from ..board import can_read_quality, orders_section, quality_section, reports_section
from ..dashboard import forbidden, source_context, source_permissions


class ProductionBoardView(APIView):
    """生产中控、产线、生产进度三个看板共用。只读，每块数据按原页面的权限分别判断。"""
    permission_classes = [HasActiveEmployee]
    http_method_names = ["get", "head", "options"]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        permissions, sources = source_permissions(request)
        quality = can_read_quality(request)
        if not (permissions["tasks"] or permissions["reports"] or quality):
            raise PermissionDenied("当前账号没有生产看板所需的数据读取权限。")
        today = timezone.localdate()
        orders = forbidden()
        if permissions["tasks"]:
            with source_context(request, sources["tasks"]):
                orders = orders_section(request, today, permissions)
        return Response({"data": {
            "today": today, "orders": orders,
            "reports": reports_section(request, today) if permissions["reports"] else forbidden(),
            "quality": quality_section(request, today) if quality else forbidden(),
        }})
