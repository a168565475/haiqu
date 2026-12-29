from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.attendance.punch_services import punch_identity
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import HasActiveEmployee
from .. import punch_reports as services


class PunchReportInput(serializers.Serializer):
    assignment_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=0, max_value=99999999999999)

    def to_internal_value(self, data):
        attrs = super().to_internal_value(data)
        if set(data) != set(self.fields):
            raise serializers.ValidationError("填报只接受派工编号和本次数量。")
        if type(data["quantity"]) is not int:
            raise serializers.ValidationError({"quantity": "请输入非负整数。"})
        return attrs


class PendingQuantity(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=0, max_value=99999999999999)

    def validate(self, attrs):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("核实前只能改数量。")
        return attrs


class PendingDateQuery(serializers.Serializer):
    date = serializers.DateField(required=False, default=timezone.localdate)
    status = serializers.ChoiceField(choices=("PENDING", "CONFIRMED"), default="PENDING")


class PendingConfirmation(serializers.Serializer):
    confirm_plan_completion = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("核实原填数量时不能更改填报内容。")
        return attrs


class PendingGroupConfirmation(PendingConfirmation):
    date = serializers.DateField()
    row_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)

    def validate_row_ids(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("待核明细编号不可重复。")
        return value


@method_decorator(never_cache, name="dispatch")
class MyPunchAssignmentsView(GenericAPIView):
    permission_classes = [HasActiveEmployee]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        punch_identity(request)
        services.require_punch_reporting_schema()
        rows = services.personal_assignments(request.employee, timezone.localdate())
        display_fields = ("assignment_id", "production_line", "task_number", "product_name", "product_base_name", "operation_name",
                          "display_name", "unit", "required_quantity", "completed_quantity")
        return Response({"data": {"assignments": [{key: row[key] for key in display_fields} for row in rows]}})


class PendingWorkReportsView(GenericAPIView):
    permission_classes = [HasActiveEmployee]
    pagination_class = StandardPageNumberPagination
    count_only = False

    @extend_schema(parameters=[PendingDateQuery], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        query = PendingDateQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = services.visible_pending(request).filter(work_date=query.validated_data["date"])
        if self.count_only:
            return Response({"data": {"count": rows.filter(confirmed_at__isnull=True).count()}})
        rows = rows.filter(confirmed_at__isnull=query.validated_data["status"] == "PENDING")
        allowed = services.confirmable_workshops(request)
        page = self.paginate_queryset(services.pending_details(rows).order_by(services.TASK_NUMBER, "-created_at", "pk"))
        return self.get_paginated_response([services.pending_payload(row, allowed) for row in page])


class PendingWorkReportQuantityView(GenericAPIView):
    permission_classes = [HasActiveEmployee]
    serializer_class = PendingQuantity

    @extend_schema(parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
                   responses=OpenApiTypes.OBJECT)
    def patch(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response({"data": services.adjust_punch_quantity(request, pk, **data.validated_data)})


class PendingWorkReportConfirmView(GenericAPIView):
    permission_classes = [HasActiveEmployee]
    serializer_class = PendingConfirmation

    @extend_schema(parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
                   responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response({"data": services.confirm_punch_row(request, pk, **data.validated_data)})


class PendingWorkReportGroupsView(GenericAPIView):
    permission_classes = [HasActiveEmployee]
    pagination_class = StandardPageNumberPagination

    @extend_schema(parameters=[PendingDateQuery], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        query = PendingDateQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        rows = services.visible_pending(request).filter(work_date=filters["date"],
                                                        confirmed_at__isnull=filters["status"] == "PENDING")
        fields = (services.TASK_NUMBER, services.TASK_ID)
        page = self.paginate_queryset(rows.values_list(*fields).order_by(*fields).distinct())
        return self.get_paginated_response(services.group_page_payload(rows, page, services.confirmable_workshops(request)))


class PendingWorkReportGroupConfirmView(GenericAPIView):
    permission_classes = [HasActiveEmployee]
    serializer_class = PendingGroupConfirmation

    @extend_schema(parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
                   responses=OpenApiTypes.OBJECT)
    def post(self, request, task_id):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response({"data": services.confirm_punch_group(request, task_id, **data.validated_data)})
