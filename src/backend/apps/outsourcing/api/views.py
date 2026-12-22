from uuid import UUID

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.workshop_config.models import Craft, CraftType, OutsourcingCode, RecordStatus

from ..models import FactoryStatus, OutsourcingFactory
from ..selectors import factories_with_context
from ..services import create_factory, disable_factory, update_factory
from .serializers import FactoryReadSerializer, FactoryWriteSerializer


def _uuid(value, field):
    if not value:
        return None
    try:
        return UUID(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError({field: f"{field} 参数不是有效 UUID。"}) from exc


class OutsourcingFactoryViewSet(viewsets.GenericViewSet):
    serializer_class = FactoryReadSerializer
    permission_classes = [HasActiveEmployee, BusinessActionPermission]
    action_permission_map = {
        "list": "outsourcing.view_outsourcingfactory",
        "retrieve": "outsourcing.view_outsourcingfactory",
        "create": "outsourcing.add_outsourcingfactory",
        "partial_update": "outsourcing.change_outsourcingfactory",
        "disable": "outsourcing.disable_outsourcingfactory",
        "options": "outsourcing.view_outsourcingfactory",
    }

    def get_queryset(self):
        return factories_with_context()

    def list(self, request):
        queryset = self.get_queryset()
        keyword = request.query_params.get("search", "").strip()
        if len(keyword) > 200:
            raise ValidationError({"search": "搜索内容不能超过 200 个字符。"})
        if keyword:
            queryset = queryset.filter(
                Q(name__icontains=keyword) | Q(contact_name__icontains=keyword) | Q(contact_phone__icontains=keyword)
            )
        craft_id = _uuid(request.query_params.get("craft_id", "").strip(), "craft_id")
        if craft_id:
            queryset = queryset.filter(craft_links__craft_id=craft_id)
        processing_type = request.query_params.get("processing_type", "").strip()
        if processing_type:
            queryset = queryset.filter(processing_type=processing_type)
        status_value = request.query_params.get("status", "").strip().upper()
        if status_value:
            if status_value not in FactoryStatus.values:
                raise ValidationError({"status": "加工厂状态参数不正确。"})
            queryset = queryset.filter(status=status_value)
        queryset = queryset.distinct().order_by("-updated_at", "-id")
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(FactoryReadSerializer(page, many=True).data)

    def retrieve(self, request, pk=None):
        factory = get_object_or_404(self.get_queryset(), pk=pk)
        data = FactoryReadSerializer(factory).data
        response = Response({"data": data})
        response["ETag"] = etag_for_instance(factory)
        return response

    def create(self, request):
        serializer = FactoryWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        factory = create_factory(
            validated_data=dict(serializer.validated_data), actor_employee=request.employee, request=request
        )
        factory = self.get_queryset().get(pk=factory.pk)
        response = Response({"data": FactoryReadSerializer(factory).data}, status=201)
        response["ETag"] = etag_for_instance(factory)
        return response

    def partial_update(self, request, pk=None):
        get_object_or_404(self.get_queryset(), pk=pk)
        serializer = FactoryWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        factory = update_factory(
            factory_id=pk, validated_data=dict(serializer.validated_data),
            actor_employee=request.employee, request=request,
        )
        factory = self.get_queryset().get(pk=factory.pk)
        response = Response({"data": FactoryReadSerializer(factory).data})
        response["ETag"] = etag_for_instance(factory)
        return response

    @action(detail=True, methods=["post"])
    def disable(self, request, pk=None):
        get_object_or_404(self.get_queryset(), pk=pk)
        factory = disable_factory(factory_id=pk, actor_employee=request.employee, request=request)
        factory = self.get_queryset().get(pk=factory.pk)
        response = Response({"data": FactoryReadSerializer(factory).data})
        response["ETag"] = etag_for_instance(factory)
        return response

    @action(detail=False, methods=["get"])
    def options(self, request):
        crafts = Craft.objects.filter(
            craft_type=CraftType.EXTERNAL,
            status=RecordStatus.ACTIVE,
            outsourcing_code__in=OutsourcingCode.values,
        ).order_by("name", "id")
        processing_types = list(
            OutsourcingFactory.objects.exclude(processing_type="")
            .order_by("processing_type").values_list("processing_type", flat=True).distinct()
        )
        return Response({"data": {
            "crafts": [
                {"id": str(item.pk), "name": item.name, "outsourcing_code": item.outsourcing_code}
                for item in crafts
            ],
            "processing_types": processing_types,
        }})
