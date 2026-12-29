from django.db import transaction
from django.db.models import Exists, OuterRef
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance
from apps.material_catalog import selectors as material_selectors, services as material_services
from apps.material_catalog.api.serializers import (
    CatalogDetailResponseSerializer, CatalogOptionsResponseSerializer, CatalogSummarySerializer,
)
from apps.material_catalog.definitions import CATEGORY_TEMPLATES, RETIRED_PACKAGING_FIELDS

from apps.boms.models import Bom, BomStatus

from ..group_selectors import purchase_group_progress, purchase_groups_with_context, unstarted_purchase_groups
from ..packaging_print_files import bind_print_files, packaging_payload, print_file_response
from ..models import PackagingPrintAttachment, PurchaseGroup, PurchaseOrder, PurchaseScope, SupplierCategory
from ..packaging_kinds import packaging_kind_status, save_packaging_kinds, skip_packaging_kind
from ..packaging_requirements import change_packaging_requirement
from ..packaging_purchase import (
    get_packaging_page, packaging_page_etag, prepare_packaging_groups, prepare_packaging_page, process_packaging_page,
)
from ..purchase_scope import PACKAGING_PERMISSION
from ..selectors import production_tasks_with_purchase_sources
from ..services import evaluate_purchase_source, purchasable_task_statuses
from .group_serializers import PurchaseGroupSerializer
from .group_views import PurchaseGroupRecordViewSet
from .packaging_serializers import (
    PackagingKindQuerySerializer, PackagingKindSkipSerializer, PackagingKindsSerializer,
    PackagingMaterialOptionSerializer, PackagingPageConfirmSerializer, PackagingPageReadSerializer, PackagingPageSaveSerializer,
    PackagingPrepareSerializer, PackagingRequirementSerializer, PackagingSourceSerializer, UnavailablePackagingProductSerializer,
)
from .views import purchase_form_options


PACKAGING_ACTIONS = dict.fromkeys((
    "list", "retrieve", "filter_options", "complete", "destroy",
    "materials", "material_options", "material_detail", "add_material_option",
    "print_file", "sources", "options", "prepare", "batch_page", "save_page", "confirm_page", "requirements",
    "kinds", "save_kinds", "skip_kind",
), PACKAGING_PERMISSION)

group_response = inline_serializer(
    name="PackagingPurchaseGroupsResponse", fields={"data": PurchaseGroupSerializer(many=True)},
)
if_match = OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)


def packaging_write_request(serializer):
    return {
        "application/json": serializer,
        "multipart/form-data": {
            "type": "object", "required": ["payload"],
            "properties": {"payload": {"type": "string", "description": "本次采购的完整 JSON 请求。"}},
            "additionalProperties": {"type": "array", "items": {"type": "string", "format": "binary"}},
            "description": "按 print_<purchase_group_line_id> 提交该行的附件，同一字段可重复。",
        },
    }


class PackagingPurchaseGroupViewSet(PurchaseGroupRecordViewSet):
    purchase_scope = PurchaseScope.PACKAGING
    action_permission_map = PACKAGING_ACTIONS

    def _tasks(self):
        from ..source_access import packaging_purchase_tasks
        return packaging_purchase_tasks(self.request)

    def _task_ids(self):
        return self._tasks().order_by().values_list("pk", flat=True)

    @extend_schema(operation_id="packaging_purchase_materials_list", responses=inline_serializer(
        name="PackagingMaterialsResponse", fields={"data": CatalogSummarySerializer(many=True)},
    ))
    @action(detail=False, methods=["get"])
    def materials(self, request):
        records = material_selectors.catalog_list(category="PACKAGING")
        return Response({"data": [material_selectors.catalog_summary(record) for record in records]})

    @extend_schema(responses=CatalogOptionsResponseSerializer)
    @action(detail=False, methods=["get"], url_path="material-options")
    def material_options(self, request):
        return Response({"data": {
            "categories": [{"key": "PACKAGING", "label": "包材", "templates": [
                {**template, "fields": [field for field in template["fields"] if field["key"] not in RETIRED_PACKAGING_FIELDS]}
                for template in CATEGORY_TEMPLATES["PACKAGING"].values()
            ]}],
            "spray_fields": [], "units": [], "warehouses": [],
        }})

    @extend_schema(responses=CatalogDetailResponseSerializer, parameters=[OpenApiParameter("material_id", type=str, location="path")])
    @action(detail=False, methods=["get"], url_path=r"materials/(?P<material_id>[^/.]+)")
    def material_detail(self, request, material_id):
        with transaction.atomic():
            catalog = get_object_or_404(material_selectors.catalog_list(category="PACKAGING").select_for_update(), pk=material_id)
            response = Response({"data": material_selectors.catalog_detail(catalog)})
            response["ETag"] = etag_for_instance(catalog)
            return response

    @extend_schema(request=PackagingMaterialOptionSerializer, responses=CatalogDetailResponseSerializer, parameters=[if_match])
    @action(detail=False, methods=["post"], url_path=r"materials/(?P<material_id>[0-9a-f-]{36})/options")
    @transaction.atomic
    def add_material_option(self, request, material_id):
        from rest_framework.exceptions import ValidationError

        catalog = get_object_or_404(material_selectors.catalog_list(category="PACKAGING").select_for_update(), pk=material_id)
        serializer = PackagingMaterialOptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key, value = serializer.validated_data["field_key"], serializer.validated_data["value"]
        if key in RETIRED_PACKAGING_FIELDS:
            raise ValidationError({"field_key": "该包材属性已停止选用。"})
        if key == "unit":
            data = {"scope": "BASE", "unit_name": value}
            detail, etag = material_services.add_unit(catalog_id=catalog.pk, data=data, request=request)
        else:
            data = {"scope": "BASE", "field_key": key, "value": value}
            detail, etag = material_services.add_value(catalog_id=catalog.pk, data=data, request=request)
        return Response({"data": detail}, headers={"ETag": etag})

    @extend_schema(responses=inline_serializer(
        name="PackagingPurchaseSourcesResponse", fields={
            "data": PackagingSourceSerializer(many=True), "unavailable_products": UnavailablePackagingProductSerializer(many=True),
        },
    ))
    @action(detail=False, methods=["get"])
    def sources(self, request):
        candidates = Bom.objects.filter(archived_at__isnull=True, status=BomStatus.VERIFIED).order_by().values("production_task_id")
        tasks = production_tasks_with_purchase_sources(
            self._tasks().filter(status__in=purchasable_task_statuses(), pk__in=candidates).order_by("-updated_at", "pk"),
        )
        rows = []
        unavailable = []
        for task in tasks:
            group_revisions = {
                (str(group.pk), str(source.product_line_id_snapshot)): source.source_revision
                for group in task.purchase_source_groups for source in group.bom_sources.all()
            }
            for option in evaluate_purchase_source(task, purchase_scope=PurchaseScope.PACKAGING, options_only=True)["bom_options"]:
                blockers = [item for item in option["blockers"] if item["code"] != "PURCHASE_GROUP_EXISTS"]
                if blockers:
                    unavailable.append({
                        "production_task_id": task.pk, "product_name": option["product_name"],
                        "product_line_number": option["product_line_number"], "reason": blockers[0]["message"],
                    })
                    continue
                revision = option.get("combine_source_revision") or option.get("source_revision")
                if revision or option.get("existing_purchase_group_id"):
                    if not revision:
                        revision = group_revisions.get((option["existing_purchase_group_id"], option["product_line_id"]))
                    if option["bom_id"] and revision:
                        rows.append({**option, "source_revision": revision,
                                     "production_task_id": task.pk, "task_number": task.task_number})
        return Response({"data": PackagingSourceSerializer(rows, many=True).data, "unavailable_products": unavailable})

    @action(detail=False, methods=["get"])
    def options(self, request):
        options = purchase_form_options()
        options["suppliers"] = [
            supplier for supplier in options["suppliers"] if SupplierCategory.PACKAGING in supplier["supplier_categories"]
        ]
        groups = unstarted_purchase_groups(self.purchase_scope).filter(
            production_task_id__in=self._task_ids(),
        ).values_list("id", "production_task_id", "production_task_number_snapshot")
        options["unstarted_purchase_groups"] = [
            {"id": str(group_id), "production_task_id": str(task_id), "task_number": task_number}
            for group_id, task_id, task_number in groups
        ]
        started = PurchaseGroup.objects.filter(
            Exists(PurchaseOrder.objects.filter(purchase_group_id=OuterRef("pk"), archived_at__isnull=True)),
            production_task_id__in=self._task_ids(), production_task__status__in=purchasable_task_statuses(),
            purchase_scope=self.purchase_scope, archived_at__isnull=True, manual_completed_at__isnull=True,
            combined_into_sources__isnull=True, compatibility_issues=[],
        )
        options["partially_filled_purchase_groups"] = [
            {"id": str(group.pk), "production_task_id": str(group.production_task_id),
             "task_number": group.production_task_number_snapshot}
            for group in purchase_groups_with_context(started)
            if any((row["remaining_purchase_quantity"] or 0) > 0 for row in purchase_group_progress(group)["lines"])
        ]
        return Response({"data": options})

    @extend_schema(request=PackagingPrepareSerializer, responses=group_response)
    @action(detail=False, methods=["post"])
    def prepare(self, request):
        serializer = PackagingPrepareSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "batch_session_id" in data:
            groups = prepare_packaging_page(
                allowed_groups=self._accessible_groups(), allowed_tasks=self._tasks(), data=data, request=request,
            )
            return self._page_response(groups, data)
        groups = prepare_packaging_groups(data["sources"], self._tasks(), request)
        return Response({"data": PurchaseGroupSerializer(groups, many=True).data})

    def _kind_status(self, task_ids):
        tasks = self._tasks().filter(pk__in=task_ids).order_by("task_number", "pk")
        return Response({"data": packaging_kind_status(tasks)})

    @extend_schema(parameters=[PackagingKindQuerySerializer], responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def kinds(self, request):
        """所选任务单的 BOM 里缺哪几类常用包材。"""
        serializer = PackagingKindQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return self._kind_status(serializer.validated_data["production_task_ids"])

    @extend_schema(request=PackagingKindsSerializer, responses=OpenApiTypes.OBJECT)
    @kinds.mapping.put
    def save_kinds(self, request):
        serializer = PackagingKindsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        save_packaging_kinds(kinds=[dict(kind) for kind in serializer.validated_data["kinds"]], request=request)
        return self._kind_status([])

    @extend_schema(request=PackagingKindSkipSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"], url_path="kinds/skip")
    def skip_kind(self, request):
        serializer = PackagingKindSkipSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        task = get_object_or_404(self._tasks(), pk=data["production_task_id"])
        skip_packaging_kind(task=task, name=data["name"], skipped=data["skipped"], request=request)
        return self._kind_status([task.pk])

    @extend_schema(parameters=[PackagingPageReadSerializer], responses=group_response)
    @action(detail=False, methods=["get"], url_path="batch-page")
    def batch_page(self, request):
        serializer = PackagingPageReadSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return self._page_response(
            get_packaging_page(self._accessible_groups(), **serializer.validated_data),
            serializer.validated_data,
        )

    @extend_schema(request=packaging_write_request(PackagingPageSaveSerializer), parameters=[if_match], responses=group_response)
    @action(detail=False, methods=["post"], url_path="save-page")
    def save_page(self, request):
        return self._write_page(PackagingPageSaveSerializer, confirm=False)

    @extend_schema(request=PackagingRequirementSerializer, parameters=[if_match], responses=group_response)
    @action(detail=False, methods=["post"])
    def requirements(self, request):
        serializer = PackagingRequirementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        groups = change_packaging_requirement(
            allowed_groups=self._accessible_groups(), data=serializer.validated_data, request=request,
        )
        return self._page_response(groups, serializer.validated_data)

    @extend_schema(request=packaging_write_request(PackagingPageConfirmSerializer), parameters=[if_match], responses=group_response)
    @action(detail=False, methods=["post"], url_path="confirm-page")
    def confirm_page(self, request):
        return self._write_page(PackagingPageConfirmSerializer, confirm=True)

    def _write_page(self, serializer_class, *, confirm):
        serializer = serializer_class(data=packaging_payload(self.request))
        serializer.is_valid(raise_exception=True)
        groups = process_packaging_page(
            allowed_groups=self._accessible_groups(), allowed_task_ids=self._task_ids(),
            data=serializer.validated_data, request=self.request, confirm=confirm,
            print_files=bind_print_files(self.request.FILES, serializer.validated_data),
        )
        return self._page_response(groups, serializer.validated_data)

    @extend_schema(parameters=[OpenApiParameter("file_id", OpenApiTypes.UUID, OpenApiParameter.PATH)],
                   responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=False, methods=["get"], url_path=r"print-files/(?P<file_id>[0-9a-f-]{36})")
    def print_file(self, request, file_id):
        item = get_object_or_404(
            PackagingPrintAttachment, pk=file_id,
            purchase_line__purchase_order__archived_at__isnull=True,
            purchase_line__purchase_order__purchase_group__in=self._accessible_groups(),
        )
        return print_file_response(item)

    @staticmethod
    def _page_response(groups, data):
        response = Response({
            "data": PurchaseGroupSerializer(groups, many=True, context={"batch_session_id": data["batch_session_id"]}).data,
        })
        response["ETag"] = packaging_page_etag(groups)
        return response
