from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.production_tasks.selectors import accessible_production_tasks

from ..task_order_selectors import present_task_rows, task_order_page, task_order_rows, task_order_states, todo_task_ids
from ..task_ordering import (
    flag_task_order_line, mark_bom_changes_seen, open_task_order, place_task_order, save_task_order, set_task_ordered_offline, skip_task_order_line,
)
from .group_views import PurchaseGroupViewSet
from .task_order_serializers import (
    TaskOrderBomChangesSeenSerializer, TaskOrderFlagSerializer, TaskOrderOfflineSerializer, TaskOrderPageSerializer, TaskOrderPlaceSerializer, TaskOrderQuerySerializer,
    TaskOrderRowSerializer, TaskOrderSaveSerializer, TaskOrderSkipSerializer,
)


page_response = inline_serializer(name="TaskOrderPageResponse", fields={"data": TaskOrderPageSerializer()})
if_match = OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)


class TaskOrderViewSet(viewsets.GenericViewSet):
    """采购单：一行是一张生产任务单。编号一律用生产任务单的，不要求先建单。"""
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    pagination_class = StandardPageNumberPagination
    serializer_class = TaskOrderPageSerializer
    lookup_value_regex = "[0-9a-f-]{36}"
    action_permission_map = {
        "list": "procurement.view_purchaseorder", "retrieve": "procurement.view_purchaseorder",
        "open": "procurement.add_purchaseorder", "save": "procurement.add_purchaseorder",
        "skip": "procurement.add_purchaseorder", "flag": "procurement.add_purchaseorder", "offline": "procurement.submit_purchaseorder",
        "bom_changes_seen": "procurement.add_purchaseorder",
        "place": "procurement.submit_purchaseorder",
    }

    def _task_ids(self):
        return accessible_production_tasks(self.request).filter(archived_at__isnull=True).order_by().values_list("pk", flat=True)

    def _page(self, task_id, **extra):
        group, data = task_order_page(task_id, self._task_ids())
        response = Response({"data": TaskOrderPageSerializer({**data, **extra}).data})
        if group is not None:
            response["ETag"] = etag_for_instance(group)
        return response

    def _input(self, serializer_class):
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def _actor(self):
        return {"allowed_task_ids": self._task_ids(), "actor_employee": self.request.employee, "request": self.request}

    @extend_schema(parameters=[TaskOrderQuerySerializer], responses=inline_serializer(name="TaskOrderListResponse", fields={
        "data": TaskOrderRowSerializer(many=True),
        "meta": inline_serializer(name="TaskOrderListMeta", fields={
            "page": serializers.IntegerField(), "page_size": serializers.IntegerField(), "total": serializers.IntegerField(),
            "open_count": serializers.IntegerField(),
        }),
    }))
    def list(self, request):
        query = TaskOrderQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        query = query.validated_data
        states = task_order_states(self._task_ids())
        tasks = task_order_rows(states, query["status"], query["search"].strip())
        page = self.paginate_queryset(tasks)
        response = self.get_paginated_response(TaskOrderRowSerializer(present_task_rows(states, page), many=True).data)
        response.data["meta"]["open_count"] = len(todo_task_ids(states))
        return response

    @extend_schema(responses=page_response)
    def retrieve(self, request, pk=None):
        if not self._task_ids().filter(pk=pk).exists():
            raise NotFound("生产任务单不存在或不在当前账号的数据范围内。")
        return self._page(pk)

    @extend_schema(request=None, responses={200: page_response, 409: OpenApiResponse(description="还没有确认过的 BOM，或任务状态不能采购。")})
    @action(detail=True, methods=["post"])
    def open(self, request, pk=None):
        open_task_order(task_id=pk, **self._actor())
        return self._page(pk)

    @extend_schema(request=TaskOrderSaveSerializer, parameters=[if_match], responses=page_response)
    @action(detail=True, methods=["post"])
    def save(self, request, pk=None):
        save_task_order(task_id=pk, inputs=self._input(TaskOrderSaveSerializer)["lines"], **self._actor())
        return self._page(pk)

    @extend_schema(request=TaskOrderPlaceSerializer, parameters=[if_match], responses=page_response)
    @action(detail=True, methods=["post"])
    def place(self, request, pk=None):
        PurchaseGroupViewSet._require_supplier_submit_permissions(request)
        _, order_id = place_task_order(task_id=pk, data=self._input(TaskOrderPlaceSerializer), **self._actor())
        return self._page(pk, placed_order_id=order_id)

    @extend_schema(request=TaskOrderSkipSerializer, parameters=[if_match], responses=page_response)
    @action(detail=True, methods=["post"])
    def skip(self, request, pk=None):
        data = self._input(TaskOrderSkipSerializer)
        skip_task_order_line(task_id=pk, line_id=data["line_id"], reason=data["reason"], **self._actor())
        return self._page(pk)

    @extend_schema(request=TaskOrderFlagSerializer, parameters=[if_match], responses=page_response)
    @action(detail=True, methods=["post"])
    def flag(self, request, pk=None):
        flag_task_order_line(task_id=pk, **self._input(TaskOrderFlagSerializer), **self._actor())
        return self._page(pk)

    @extend_schema(request=TaskOrderOfflineSerializer, responses=page_response)
    @action(detail=True, methods=["post"])
    def offline(self, request, pk=None):
        set_task_ordered_offline(task_id=pk, offline=self._input(TaskOrderOfflineSerializer)["offline"], **self._actor())
        return self._page(pk)

    @extend_schema(request=TaskOrderBomChangesSeenSerializer, responses=page_response)
    @action(detail=True, methods=["post"], url_path="bom-changes-seen")
    def bom_changes_seen(self, request, pk=None):
        mark_bom_changes_seen(task_id=pk, until=self._input(TaskOrderBomChangesSeenSerializer)["until"], **self._actor())
        return self._page(pk)
