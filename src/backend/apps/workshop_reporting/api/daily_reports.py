from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import GenericAPIView

from apps.access_control.module_policy import has_permission
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import HasActiveEmployee
from apps.core.api.task_products import TaskProductDetailSerializer

from ..daily_reports import (
    METAL_PERMISSION, PLAN_PERMISSION, REPORT_PERMISSION, assembly_rows, metal_rows, reported_metal_rows,
    sewing_detail_rows, sewing_order_rows, task_daily_rows,
)


REPORTS = {
    "metal": (METAL_PERMISSION, metal_rows),
    "sewing-detail": (REPORT_PERMISSION, sewing_detail_rows),
    "sewing-orders": (REPORT_PERMISSION, sewing_order_rows),
    "assembly": (REPORT_PERMISSION, assembly_rows),
}


class DailyReportQuery(serializers.Serializer):
    by_task = serializers.BooleanField(default=False, help_text="按任务汇总。金工整单按排产和报工核算，原明细沿用历史金工完工记录。")
    report = serializers.ChoiceField(choices=tuple(REPORTS), default="metal")
    date = serializers.DateField(default=timezone.localdate)
    task_number = serializers.CharField(max_length=50, allow_blank=True, default="")
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=20)


class DailyReportRow(serializers.Serializer):
    id = serializers.CharField()
    task_number = serializers.CharField()
    product_name = serializers.CharField()
    products = TaskProductDetailSerializer(many=True, required=False)
    part_name = serializers.CharField(required=False)
    specification = serializers.CharField(required=False)
    color = serializers.CharField(required=False)
    employee = serializers.CharField(required=False)
    operation = serializers.CharField(required=False)
    unit = serializers.CharField(required=False)
    order_unit = serializers.CharField(required=False)
    order_quantity = serializers.CharField(required=False, allow_null=True)
    today = serializers.DecimalField(max_digits=28, decimal_places=4, normalize_output=True, required=False)
    cumulative = serializers.CharField(required=False)
    remaining = serializers.CharField(required=False, allow_null=True)


class DailyReportPage(serializers.Serializer):
    data = DailyReportRow(many=True)
    meta = serializers.DictField(child=serializers.IntegerField())


class DailyReportView(GenericAPIView):
    permission_classes = [HasActiveEmployee]
    pagination_class = StandardPageNumberPagination
    serializer_class = DailyReportRow

    @extend_schema(parameters=[DailyReportQuery], responses=DailyReportPage)
    def get(self, request):
        query = DailyReportQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        permission, read_rows = REPORTS[filters["report"]]
        task_metal = filters["report"] == "metal" and filters["by_task"]
        if task_metal:
            permission, read_rows = REPORT_PERMISSION, reported_metal_rows
        if not has_permission(request, permission) or (task_metal and not has_permission(request, PLAN_PERMISSION)):
            raise PermissionDenied("当前岗位没有这张日报的查看权限。")
        if filters["report"] == "sewing-detail":
            rows = sewing_detail_rows(request, filters["date"], filters["task_number"], by_task=filters["by_task"])
        else:
            rows = read_rows(request, filters["date"], filters["task_number"])
            if filters["by_task"]:
                rows = list(task_daily_rows(rows))
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)
