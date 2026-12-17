from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.api.exceptions import DatabaseMigrationRequired
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.production_tasks.models import ProductionTask

from ..models import MaterialReturn
from ..return_schema import return_schema_ready
from ..return_selectors import RETURN_PERMISSION, material_return_records, returnable_issues, visible_return_lines
from ..return_services import confirm_material_return, return_candidates, return_candidates_etag
from .return_serializers import (
    MaterialReturnListResponse, MaterialReturnReadSerializer, MaterialReturnWriteSerializer, ReturnCandidateSerializer,
    ReturnSearchSerializer, ReturnTaskOptionSerializer, ReturnTaskQuerySerializer,
)


class MaterialReturnViewSet(viewsets.GenericViewSet):
    queryset = MaterialReturn.objects.none()
    serializer_class = MaterialReturnReadSerializer
    permission_classes = [HasActiveEmployee, BusinessActionPermission]
    action_permission_map = dict.fromkeys(("list", "tasks", "candidates", "create"), RETURN_PERMISSION)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not return_schema_ready():
            raise DatabaseMigrationRequired("登记退料尚未启用，请先应用退料数据库迁移。")

    @extend_schema(parameters=[ReturnSearchSerializer, OpenApiParameter("page", int), OpenApiParameter("page_size", int)],
                   responses=MaterialReturnListResponse)
    def list(self, request):
        query = ReturnSearchSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        records = material_return_records(request)
        if search := query.validated_data["search"]:
            records = records.filter(production_task__task_number__icontains=search)
        page = self.paginate_queryset(records.order_by("-created_at", "-pk"))
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @extend_schema(parameters=[ReturnSearchSerializer], responses=inline_serializer(
        "MaterialReturnTasksResponse", fields={"data": ReturnTaskOptionSerializer(many=True)},
    ))
    @action(detail=False, methods=["get"])
    def tasks(self, request):
        query = ReturnSearchSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        tasks = ProductionTask.objects.filter(pk__in=returnable_issues(request).order_by().values("production_task_id"))
        if search := query.validated_data["search"]:
            tasks = tasks.filter(task_number__icontains=search)
        return Response({"data": ReturnTaskOptionSerializer(tasks.order_by("-created_at", "-pk")[:100], many=True).data})

    @extend_schema(parameters=[ReturnTaskQuerySerializer, OpenApiParameter("ETag", str, "header", response=[200])], responses=inline_serializer(
        "MaterialReturnCandidatesResponse", fields={"data": ReturnCandidateSerializer(many=True)},
    ))
    @action(detail=False, methods=["get"])
    def candidates(self, request):
        query = ReturnTaskQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        task_id = query.validated_data["task_id"]
        issues = returnable_issues(request)
        get_object_or_404(ProductionTask.objects.filter(pk__in=issues.order_by().values("production_task_id")), pk=task_id)
        rows = return_candidates(issues=issues, **query.validated_data)
        return Response({"data": ReturnCandidateSerializer(rows, many=True).data},
                        headers={"ETag": return_candidates_etag(task_id, rows)})

    @extend_schema(parameters=[OpenApiParameter("If-Match", str, "header", required=True)],
                   request=MaterialReturnWriteSerializer, responses={201: inline_serializer(
        "MaterialReturnCreatedResponse", fields={"data": MaterialReturnReadSerializer()},
    )})
    def create(self, request):
        serializer = MaterialReturnWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issues = returnable_issues(request)
        document = confirm_material_return(
            **serializer.validated_data, issues=issues, actor_employee=request.employee,
            etag=request.headers.get("If-Match"), visible_lines=visible_return_lines(request),
        )
        record = get_object_or_404(material_return_records(request), pk=document.pk)
        return Response({"data": self.get_serializer(record).data}, status=status.HTTP_201_CREATED)
