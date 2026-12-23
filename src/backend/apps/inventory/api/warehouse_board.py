from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.outsourcing.quality_services import quality_receipts_for_read
from apps.production_tasks.board import can_read_quality
from apps.production_tasks.dashboard import forbidden, section, source_context

from .. import warehouse_workbench_internal as internal
from ..purchase_receipt_records import RECEIPT_PERMISSIONS, receipt_record_permissions
from ..selectors import can_read_inventory_overview
from ..warehouse_board import material_movements, movement_data, semi_movements, stock_data
from .internal_receipts import InternalReceiptViewSet
from .views import MaterialInventoryViewSet
from .warehouse_workbench import WarehouseWorkbenchAccess


def can_read_stock(request):
    with source_context(request, MaterialInventoryViewSet) as view:
        return BusinessActionPermission().has_permission(request, view) and can_read_inventory_overview(
            request, "inventory.view_materialinbound")


def can_read_semi(request):
    with source_context(request, InternalReceiptViewSet) as view:
        return BusinessActionPermission().has_permission(request, view)


def movements(request, direction, allowed, semi, today):
    """原材料和半成品各按自己的记录页授权；两边都不能看时返回 None。"""
    start, sources = today.replace(day=1), []
    if allowed if direction == "IN" else RECEIPT_PERMISSIONS[2] in allowed:
        sources.append(material_movements(request, direction, allowed, start, today))
    if semi:
        with source_context(request, InternalReceiptViewSet) as view:
            sources.append(semi_movements(view.records(request, direction), direction, start, today))
    return movement_data(direction, sources, today) if sources else None


def readable_receipt_permissions(request):
    try:
        return receipt_record_permissions(request)
    except PermissionDenied:
        return set()


def queue_counts(request, today):
    """待办数与仓库工作台一致；没有对应岗位或权限时为空，不能显示成 0。"""
    allowed = WarehouseWorkbenchAccess().has_permission(request, None)
    counts = {key: internal.overview(request, key, today)["count"] if allowed else None for key in ("purchase", "issue")}
    counts["quality"] = (quality_receipts_for_read(request).filter(status="PENDING").order_by().values("pk").distinct().count()
                         if can_read_quality(request) else None)
    return counts


class WarehouseBoardView(APIView):
    """仓库看板。只读，库存、入库、出库分别沿用原页面的权限。"""
    permission_classes = [HasActiveEmployee]
    http_method_names = ["get", "head", "options"]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        today = timezone.localdate()
        stock, allowed, semi = can_read_stock(request), readable_receipt_permissions(request), can_read_semi(request)
        if not (stock or allowed or semi):
            raise PermissionDenied("当前账号没有仓库看板所需的数据读取权限。")
        sections = {"stock": forbidden()}
        if stock:
            data = stock_data(today)
            sections["stock"] = section(data, empty=not data["items"])
        for name, direction in (("inbound", "IN"), ("outbound", "OUT")):
            data = movements(request, direction, allowed, semi, today)
            sections[name] = forbidden() if data is None else section(data, empty=not data["recent"])
        return Response({"data": {"today": today, "queues": queue_counts(request, today), **sections}})
