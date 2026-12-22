from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee

from ..processing_selectors import processing_lines, readable_processing_lines, source_data
from ..processing_services import record_processing
from .processing_serializers import (
    ProcessingClosureWriteSerializer, ProcessingCompletionWriteSerializer,
    ProcessingSourceFilterSerializer, ProcessingSourceReadSerializer, ProcessingSourceResponseSerializer,
    ProcessingErrorResponseSerializer, ProcessingSourceListResponseSerializer,
)


ETAG_PARAMETER = OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True,
                                  description="来源详情返回的 ETag；同请求重试携带原值。")
WRITE_RESPONSES = {200: ProcessingSourceResponseSerializer, **{
    code: ProcessingErrorResponseSerializer for code in (400, 401, 403, 404, 409, 412, 428)
}}


class MetalProcessingSourceViewSet(viewsets.GenericViewSet):
    permission_classes = [HasActiveEmployee, BusinessActionPermission]
    serializer_class = ProcessingSourceReadSerializer
    lookup_value_regex = "[0-9a-fA-F-]{36}"
    action_permission_map = {
        "list": "material_issues.view_metalprocessingsource",
        "retrieve": "material_issues.view_metalprocessingsource",
        "closure_preview": "material_issues.view_metalprocessingsource",
        "completions": "material_issues.register_metalprocessingcompletion",
        "close": "material_issues.close_metalprocessingsource",
    }

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            from ..models import MaterialIssueLine
            return MaterialIssueLine.objects.none()
        if self.action in {'list', 'retrieve', 'closure_preview'}:
            return readable_processing_lines(self.request)
        return processing_lines(self.request, scoped=self.action not in {'completions', 'close'},
            permission=self.action_permission_map.get(self.action))

    def get_line(self, pk):
        from rest_framework import serializers
        line_id = serializers.UUIDField().run_validation(pk)
        return get_object_or_404(self.get_queryset(), pk=line_id)

    @extend_schema(parameters=[ProcessingSourceFilterSerializer], responses=ProcessingSourceListResponseSerializer)
    def list(self, request):
        filters = ProcessingSourceFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        queryset = self.get_queryset()
        for key, value in filters.validated_data.items():
            if key == "status":
                queryset = queryset.filter(processing_source__status="CLOSED") if value == "CLOSED" else queryset.filter(
                    Q(processing_source__isnull=True) | Q(processing_source__status="OPEN"))
            elif key == "component_identity":
                queryset = queryset.filter(conversion_snapshot__component_identity=str(value))
            elif key == "source_id":
                queryset = queryset.filter(processing_source__id=value)
            else:
                queryset = queryset.filter(**{f"issue__{key}" if key != "issue_id" else key: value})
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response([source_data(line) for line in page])

    @staticmethod
    def response(data):
        response = Response({"data": data})
        if data.get("etag"):
            response["ETag"] = data["etag"]
        return response

    @extend_schema(responses=ProcessingSourceResponseSerializer)
    def retrieve(self, request, pk=None):
        return self.response(source_data(self.get_line(pk), detail=True))

    @extend_schema(request=ProcessingCompletionWriteSerializer, responses=WRITE_RESPONSES,
                   parameters=[ETAG_PARAMETER])
    @action(detail=True, methods=["post"])
    def completions(self, request, pk=None):
        return self.write(request, pk, ProcessingCompletionWriteSerializer, "completion")

    @extend_schema(responses=ProcessingSourceResponseSerializer)
    @action(detail=True, methods=["get"], url_path="closure-preview")
    def closure_preview(self, request, pk=None):
        return self.response(source_data(self.get_line(pk), detail=True))

    @extend_schema(request=ProcessingClosureWriteSerializer, responses=WRITE_RESPONSES,
                   parameters=[ETAG_PARAMETER])
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        return self.write(request, pk, ProcessingClosureWriteSerializer, "close")

    def write(self, request, pk, serializer_class, operation):
        line = self.get_line(pk)
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.response(record_processing(request=request, issue_line_id=line.pk,
                                                data=serializer.validated_data, operation=operation))
