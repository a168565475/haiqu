from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.api.permissions import HasActiveEmployee
from apps.workshop_config.models import PlanCategory
from ..employee_assignment_services import adjust_employee_assignments, require_assignment_access


class AssignmentQuery(serializers.Serializer):
    by_task = serializers.BooleanField(required=False, default=False)
    category = serializers.ChoiceField(choices=PlanCategory.choices)
    search = serializers.CharField(required=False, allow_blank=True, max_length=200)
    schedule_product_id = serializers.UUIDField(required=False)


class AssignmentItem(serializers.Serializer):
    schedule_product_id = serializers.UUIDField()
    work_item_id = serializers.UUIDField()


class AssignmentPlacement(AssignmentItem):
    production_line = serializers.IntegerField(min_value=1, max_value=3, required=False, allow_null=True)


class EmployeeAssignmentChange(serializers.Serializer):
    employee_id = serializers.UUIDField()
    etag = serializers.CharField(max_length=66)
    add = AssignmentPlacement(many=True)
    remove = AssignmentItem(many=True)

    def validate(self, attrs):
        items = [*attrs["add"], *attrs["remove"]]
        if not items:
            raise serializers.ValidationError("请至少选择一项派工调整。")
        keys = {(item["schedule_product_id"], item["work_item_id"]) for item in items}
        if len(keys) != len(items):
            raise serializers.ValidationError("同一员工的一项工序不能重复调整。")
        return attrs


class AssignmentWrite(serializers.Serializer):
    category = serializers.ChoiceField(choices=PlanCategory.choices)
    changes = EmployeeAssignmentChange(many=True, allow_empty=False)

    def validate(self, attrs):
        changes = attrs["changes"]
        if len({change["employee_id"] for change in changes}) != len(changes):
            raise serializers.ValidationError({"changes": "同一员工的调整应放在一起。"})
        assembly = attrs["category"] == PlanCategory.ASSEMBLY
        for change in changes:
            if any((item.get("production_line") is not None) != assembly for item in change["add"]):
                raise serializers.ValidationError({"changes": "装配须选择生产线，其他车间不能填写生产线。"})
        return attrs


class EmployeeAssignmentView(GenericAPIView):
    permission_classes = [HasActiveEmployee]
    serializer_class = AssignmentWrite

    @extend_schema(operation_id="workshop_employee_assignment_overview", parameters=[AssignmentQuery],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from ..employee_assignment_selectors import employee_assignment_overview

        query = AssignmentQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        require_assignment_access(request, query.validated_data["category"])
        return Response({"data": employee_assignment_overview(request, **query.validated_data)})

    @extend_schema(operation_id="workshop_employee_assignment_adjust", request=AssignmentWrite, responses={204: None},
                   parameters=[OpenApiParameter("If-Match", str, location="header", required=True,
                                                description="本次调整的员工派工 ETag，多个以逗号分隔。")])
    def put(self, request):
        changes = self.get_serializer(data=request.data)
        changes.is_valid(raise_exception=True)
        require_assignment_access(request, changes.validated_data["category"], manage=True)
        adjust_employee_assignments(request, **changes.validated_data)
        return Response(status=204)
