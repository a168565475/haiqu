from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance
from apps.material_catalog import selectors as material_selectors
from apps.material_catalog.api.serializers import (
    CatalogDetailResponseSerializer, CatalogOptionsResponseSerializer, CatalogSummarySerializer,
)
from apps.material_catalog.definitions import CATEGORIES

from apps.boms.models import Bom, BomStatus

from ..models import PurchaseScope, SupplierCategory
from ..packaging_requirements import change_packaging_requirement
from ..packaging_purchase import (
    get_packaging_page, packaging_page_etag, prepare_packaging_groups, prepare_packaging_page, process_packaging_page,
)
from ..purchase_scope import PACKAGING_PERMISSION
from ..selectors import production_tasks_with_purchase_sources
from ..services import PURCHASABLE_TASK_STATUSES, evaluate_purchase_source
from .group_serializers import PurchaseGroupSerializer
from .group_views import PurchaseGroupRecordViewSet
from .packaging_serializers import (
    PackagingPageConfirmSerializer, PackagingPageReadSerializer, PackagingPageSaveSerializer,
    PackagingPrepareSerializer, PackagingRequirementSerializer, PackagingSourceSerializer,
)
from .views import purchase_form_options


PACKAGING_ACTIONS = dict.fromkeys((
    "list", "retrieve", "filter_options", "complete", "destroy",
    "materials", "material_options", "material_detail",
    "sources", "options", "prepare", "batch_page", "save_page", "confirm_page", "requirements",
), PACKAGING_PERMISSION)

group_response = inline_serializer(
    name="PackagingPurchaseGroupsResponse", fields={"data": PurchaseGroupSerializer(many=True)},
)
if_match = OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)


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
            "categories": [category for category in CATEGORIES if category["key"] == "PACKAGING"],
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

    @extend_schema(responses=inline_serializer(
        name="PackagingPurchaseSourcesResponse", fields={"data": PackagingSourceSerializer(many=True)},
    ))
    @action(detail=False, methods=["get"])
    def sources(self, request):
        candidates = Bom.objects.filter(archived_at__isnull=True, status=BomStatus.VERIFIED).order_by().values("production_task_id")
        tasks = production_tasks_with_purchase_sources(
            self._tasks().filter(status__in=PURCHASABLE_TASK_STATUSES, pk__in=candidates).order_by("-updated_at", "pk"),
        )
        rows = []
        for task in tasks:
            for option in evaluate_purchase_source(task, purchase_scope=PurchaseScope.PACKAGING)["bom_options"]:
                if any(item["code"] in {"BOM_NOT_VERIFIED", "BOM_QUANTITY_STALE"} for item in option["blockers"]):
                    continue
                revision = option.get("combine_source_revision") or option.get("source_revision")
                if revision or option.get("existing_purchase_group_id"):
                    if not revision:
                        from ..models import PurchaseGroupBomSource
                        revision = PurchaseGroupBomSource.objects.filter(
                            purchase_group_id=option["existing_purchase_group_id"], product_line_id_snapshot=option["product_line_id"],
                        ).values_list("source_revision", flat=True).first()
                    if option["bom_id"] and revision:
                        rows.append({**option, "source_revision": revision,
                                     "production_task_id": task.pk, "task_number": task.task_number})
        return Response({"data": PackagingSourceSerializer(rows, many=True).data})

    @action(detail=False, methods=["get"])
    def options(self, request):
        options = purchase_form_options()
        options["suppliers"] = [
            supplier for supplier in options["suppliers"] if SupplierCategory.PACKAGING in supplier["supplier_categories"]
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

    @extend_schema(parameters=[PackagingPageReadSerializer], responses=group_response)
    @action(detail=False, methods=["get"], url_path="batch-page")
    def batch_page(self, request):
        serializer = PackagingPageReadSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return self._page_response(
            get_packaging_page(self._accessible_groups(), **serializer.validated_data),
            serializer.validated_data,
        )

    @extend_schema(request=PackagingPageSaveSerializer, parameters=[if_match], responses=group_response)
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

    @extend_schema(request=PackagingPageConfirmSerializer, parameters=[if_match], responses=group_response)
    @action(detail=False, methods=["post"], url_path="confirm-page")
    def confirm_page(self, request):
        return self._write_page(PackagingPageConfirmSerializer, confirm=True)

    def _write_page(self, serializer_class, *, confirm):
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        groups = process_packaging_page(
            allowed_groups=self._accessible_groups(), allowed_task_ids=self._task_ids(),
            data=serializer.validated_data, request=self.request, confirm=confirm,
        )
        return self._page_response(groups, serializer.validated_data)

    @staticmethod
    def _page_response(groups, data):
        response = Response({
            "data": PurchaseGroupSerializer(groups, many=True, context={"batch_session_id": data["batch_session_id"]}).data,
        })
        response["ETag"] = packaging_page_etag(groups)
        return response
