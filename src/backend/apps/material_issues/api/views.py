from decimal import Decimal
from uuid import UUID
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.files.models import BusinessFile, USABLE_FILE_SCAN_STATUSES
from apps.boms.material_attributes import bom_attribute_fields, merge_bom_attribute_fields
from apps.boms.models import BomLine
from apps.inventory.models import MaterialStockBalance, MaterialStockQuality
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct, ProductionTaskStatus
from apps.production_tasks.selectors import accessible_production_tasks, production_task_source_image_ids
from apps.workshop_config.models import RecordStatus, Workshop
from apps.workshop_config.selectors import roster_employees

from .. import assembly_tubes, metal_task, warehouse_direct
from ..material_flow import legacy_semi_rows, pipe_requirement_rows, ordinary_pending_stock_quantities, ordinary_available_stock
from ..models import MaterialIssue, MaterialIssueStatus, OrderMaterialRequirement
from ..requirements import build_requirement_specs, issue_set_usage, product_material_usage
from ..scopes import (
    DIRECT_ISSUE_PERMISSION,
    MIXED_TASK_SCOPES,
    WORKSHOP_MATERIAL_SECTION_CODES,
    filter_blockers_for_scope,
    material_section_codes_for_issue,
    material_section_codes_for_workshop,
)
from ..selectors import (
    accessible_material_issues, issue_list_products, material_issue_products_with_context, material_issues_with_context,
    search_material_issues, selectable_task_materials,
)
from ..services import (
    confirm_issue,
    create_issue,
    pending_issue_quantities,
    return_issue,
    submit_issue,
    update_issue,
)
from .serializers import (
    AssemblyTubeSerializer,
    MaterialIssueConfirmSerializer,
    MaterialIssueReadSerializer,
    MaterialIssueReturnSerializer,
    MaterialIssueCreateSerializer, MaterialIssueWriteSerializer,
    WarehouseDirectIssueSerializer,
    WarehouseIssueOptionsSerializer,
    WarehouseIssueResultSerializer,
    WarehouseIssueSearchSerializer,
    material_issue_product_data,
)


def _uuid(value, field):
    if not value:
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise ValidationError({field: "参数不是有效 UUID。"}) from exc


ISSUE_SCOPE_PARAMETER = OpenApiParameter("issue_scope", str, enum=["PRODUCT", "TASK_PACKAGING", *metal_task.TASK_CATEGORIES])


def _requested_issue_scope(request):
    scope = request.query_params.get("issue_scope")
    if scope is not None and scope not in {"PRODUCT", "TASK_PACKAGING", *metal_task.TASK_CATEGORIES}:
        raise ValidationError({"issue_scope": "领料方式无效。"})
    return scope


class MaterialIssueViewSet(viewsets.GenericViewSet):
    permission_classes = [HasActiveEmployee, BusinessActionPermission]
    queryset = MaterialIssue.objects.none()
    serializer_class = MaterialIssueReadSerializer
    action_permission_map = {
        "list": "material_issues.view_materialissue",
        "retrieve": "material_issues.view_materialissue",
        "options": "material_issues.view_materialissue",
        "assembly_options": "material_issues.view_materialissue",
        "assembly_create": "material_issues.add_materialissue",
        "eligible_products": "material_issues.view_materialissue",
        "product_image": "material_issues.view_materialissue",
        "requirements": "material_issues.view_materialissue",
        "direct_options": DIRECT_ISSUE_PERMISSION,
        "direct_issue": DIRECT_ISSUE_PERMISSION,
        "create": "material_issues.add_materialissue",
        "partial_update": "material_issues.change_materialissue",
        "submit": "material_issues.submit_materialissue",
        "return_issue": "material_issues.review_materialissue",
        "preview_issue": "material_issues.review_materialissue",
        "confirm_issue": "material_issues.review_materialissue",
    }

    def get_queryset(self):
        return material_issues_with_context(accessible_material_issues(self.request))

    @extend_schema(parameters=[ISSUE_SCOPE_PARAMETER])
    def list(self, request):
        queryset = self.get_queryset()
        keyword = request.query_params.get("search", "").strip()
        if len(keyword) > 200:
            raise ValidationError({"search": "搜索内容不能超过 200 个字符。"})
        queryset = search_material_issues(queryset, keyword)
        scope = _requested_issue_scope(request)
        if scope in metal_task.TASK_CATEGORIES:
            queryset = queryset.filter(assembly_batch__kind=scope)
        elif scope:
            queryset = queryset.filter(issue_scope=scope)
            if scope == "PRODUCT":
                for kind in metal_task.TASK_CATEGORIES:
                    queryset = queryset.exclude(assembly_batch__contains={"kind": kind})
        status_value = request.query_params.get("status", "").strip().upper()
        if status_value:
            if status_value not in MaterialIssueStatus.values:
                raise ValidationError({"status": "领料状态参数不正确。"})
            queryset = queryset.filter(status=status_value)
        workshop_id = _uuid(request.query_params.get("workshop_id"), "workshop_id")
        if workshop_id:
            queryset = queryset.filter(workshop_id=workshop_id)
        recipient_id = _uuid(request.query_params.get("recipient_id"), "recipient_id")
        if recipient_id:
            queryset = queryset.filter(recipient_workshop_employee_id=recipient_id)
        production_task_id = _uuid(request.query_params.get("production_task_id"), "production_task_id")
        if production_task_id:
            queryset = queryset.filter(production_task_id=production_task_id)
        product_line_id = _uuid(request.query_params.get("product_line_id"), "product_line_id")
        if product_line_id:
            queryset = queryset.filter(product_line_id=product_line_id)
        if product_line_id or keyword:
            matching = queryset.order_by()
            queryset = self.get_queryset().filter(Q(pk__in=matching.values("pk"))
                | Q(pk__in=matching.filter(assembly_root__isnull=False).values("assembly_root_id")))
        queryset = queryset.filter(assembly_root__isnull=True)
        ordering = request.query_params.get("ordering", "-created_at")
        allowed_ordering = {"created_at", "-created_at", "issue_at", "-issue_at", "issue_number", "-issue_number"}
        if ordering not in allowed_ordering:
            raise ValidationError({"ordering": "排序参数不正确。"})
        page = self.paginate_queryset(queryset.order_by(ordering, "-id"))
        return self.get_paginated_response(
            MaterialIssueReadSerializer(page, many=True, context={
                "include_detail": False, "issue_products": issue_list_products(page, request),
            }).data
        )

    def retrieve(self, request, pk=None):
        issue = get_object_or_404(self.get_queryset(), pk=pk)
        result = MaterialIssueReadSerializer(issue).data
        if issue.status == MaterialIssueStatus.ISSUED and not issue.assembly_batch:
            from ..return_limits import with_returned_quantity
            quantities = with_returned_quantity(issue.lines.all()).values_list("pk", "returned_issue_quantity")
            returned = {str(line_id): quantity for line_id, quantity in quantities if quantity}
            for row in result["lines"]:
                if row["id"] in returned:
                    amount = returned[row["id"]]
                    row.update(returned_quantity=str(amount), net_issued_quantity=str(Decimal(row["issued_quantity"]) - amount))
        response = Response({"data": result})
        response["ETag"] = etag_for_instance(issue)
        return response

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get"], url_path="assembly-tube-options")
    def assembly_options(self, request):
        from apps.access_control.workshop_scopes import require_task_workshop
        task = get_object_or_404(accessible_production_tasks(request), pk=_uuid(request.query_params.get("production_task_id"), "production_task_id"))
        workshop_id = _uuid(request.query_params.get("workshop_id"), "workshop_id")
        require_task_workshop(request, "material_issues.view_materialissue", task.pk, workshop_id,
                              legacy_global="material_issues.view_all_materialissue")
        plans = assembly_tubes.assembly_plans(task.pk, workshop_id)
        return Response({"data": [assembly_tubes.product_tubes(plan) for plan in plans]})

    @extend_schema(request=AssemblyTubeSerializer, responses={201: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["post"], url_path="assembly-tubes")
    def assembly_create(self, request):
        serializer = AssemblyTubeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        get_object_or_404(accessible_production_tasks(request), pk=data["production_task_id"])
        issue = assembly_tubes.create_batch(data, request)
        response = Response({"data": {"id": str(issue.pk), "issue_number": issue.issue_number, "status": issue.status}}, status=201)
        response["ETag"] = etag_for_instance(issue)
        return response

    @extend_schema(
        parameters=[WarehouseIssueSearchSerializer],
        responses={200: WarehouseIssueOptionsSerializer, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["get"], url_path="direct-options")
    def direct_options(self, request):
        serializer = WarehouseIssueSearchSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response({"data": warehouse_direct.direct_options(request, serializer.validated_data["search"])})

    @extend_schema(
        request=WarehouseDirectIssueSerializer,
        parameters=[OpenApiParameter("ETag", str, OpenApiParameter.HEADER, response=[201])],
        responses={201: WarehouseIssueResultSerializer, 400: OpenApiTypes.OBJECT,
                   403: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["post"], url_path="direct-issue")
    def direct_issue(self, request):
        serializer = WarehouseDirectIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issue = warehouse_direct.issue_directly(request, serializer.validated_data)
        issue = material_issues_with_context().get(pk=issue.pk)
        response = Response({"data": MaterialIssueReadSerializer(issue).data}, status=status.HTTP_201_CREATED)
        response["ETag"] = etag_for_instance(issue)
        return response

    @extend_schema(request=MaterialIssueCreateSerializer)
    def create(self, request):
        serializer = MaterialIssueCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task_id = serializer.validated_data.get("production_task_id")
        if task_id and not accessible_production_tasks(request).filter(pk=task_id).exists():
            raise ValidationError({"production_task_id": "生产订单不存在或不可访问。"})
        data = dict(serializer.validated_data)
        issue = (metal_task.save(data, request) if data.get("issue_scope") in metal_task.TASK_CATEGORIES
                 else create_issue(validated_data=data, actor_employee=request.employee, request=request))
        issue = self.get_queryset().get(pk=issue.pk)
        response = Response({"data": MaterialIssueReadSerializer(issue).data}, status=status.HTTP_201_CREATED)
        response["ETag"] = etag_for_instance(issue)
        return response

    @extend_schema(request=MaterialIssueWriteSerializer)
    def partial_update(self, request, pk=None):
        current = get_object_or_404(accessible_material_issues(request), pk=pk)
        assembly_tubes.check_root(current)
        if current.assembly_batch and not metal_task.is_raw_task(current):
            raise ValidationError("合并申请按实际款和套数计算。需要更改时，请从装配计划重新选择款和套数提交。")
        serializer = MaterialIssueWriteSerializer(instance=current, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        task_id = serializer.validated_data.get("production_task_id", current.production_task_id)
        if task_id and not accessible_production_tasks(request).filter(pk=task_id).exists():
            raise ValidationError({"production_task_id": "生产订单不存在或不可访问。"})
        issue = metal_task.save(dict(serializer.validated_data), request, current=current) if metal_task.is_raw_task(current) else update_issue(
            issue_id=current.pk,
            validated_data=dict(serializer.validated_data),
            actor_employee=request.employee,
            request=request,
        )
        issue = self.get_queryset().get(pk=issue.pk)
        response = Response({"data": MaterialIssueReadSerializer(issue).data})
        response["ETag"] = etag_for_instance(issue)
        return response

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        current = get_object_or_404(accessible_material_issues(request), pk=pk)
        issue = assembly_tubes.apply_action(current, submit_issue, request=request)
        issue = self.get_queryset().get(pk=issue.pk)
        response = Response({"data": MaterialIssueReadSerializer(issue).data})
        response["ETag"] = etag_for_instance(issue)
        return response

    @action(detail=True, methods=["post"], url_path="return")
    def return_issue(self, request, pk=None):
        current = get_object_or_404(accessible_material_issues(request), pk=pk)
        serializer = MaterialIssueReturnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issue = assembly_tubes.apply_action(current, return_issue,
            reason=serializer.validated_data["reason"],
            request=request,
        )
        issue = self.get_queryset().get(pk=issue.pk)
        response = Response({"data": MaterialIssueReadSerializer(issue).data})
        response["ETag"] = etag_for_instance(issue)
        return response

    @action(detail=True, methods=["post"], url_path="preview-issue")
    def preview_issue(self, request, pk=None):
        issue = get_object_or_404(self.get_queryset(), pk=pk)
        return Response({"data": assembly_tubes.batch_preview(issue)})

    @action(detail=True, methods=["post"], url_path="confirm-issue")
    def confirm_issue(self, request, pk=None):
        current = get_object_or_404(accessible_material_issues(request), pk=pk)
        serializer = MaterialIssueConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issue = assembly_tubes.apply_action(current, confirm_issue,
            request_id=serializer.validated_data["request_id"],
            request=request,
        )
        issue = self.get_queryset().get(pk=issue.pk)
        response = Response({"data": MaterialIssueReadSerializer(issue).data})
        response["ETag"] = etag_for_instance(issue)
        return response

    @extend_schema(parameters=[ISSUE_SCOPE_PARAMETER])
    @action(detail=False, methods=["get"])
    def options(self, request):
        from apps.access_control.resource_scopes import current_permission, resource_ids, has_legacy_permission
        from apps.production_tasks.selectors import legacy_accessible_production_tasks
        code = current_permission(request, 'material_issues.view_materialissue')
        ids = resource_ids(request, code, 'WORKSHOP', include_legacy=False)
        if request.user.has_perm('material_issues.view_all_materialissue') or (
            has_legacy_permission(request, code) and legacy_accessible_production_tasks(request).exists()
        ):
            ids = None
        task_query = accessible_production_tasks(request).filter(
            archived_at__isnull=True,
            status__in=[ProductionTaskStatus.READY, ProductionTaskStatus.IN_PRODUCTION],
        ).select_related("customer_account").order_by("-created_at", "-id")
        tasks = list(task_query[:100])
        include_task_id = _uuid(request.query_params.get("include_task_id"), "include_task_id")
        if include_task_id and all(item.pk != include_task_id for item in tasks):
            included_task = task_query.filter(pk=include_task_id).first()
            if included_task:
                tasks.insert(0, included_task)
        workshops = list(
            Workshop.objects.filter(
                status=RecordStatus.ACTIVE,
                name__in=WORKSHOP_MATERIAL_SECTION_CODES,
            ).order_by("name", "id").values("id", "name")
        )
        employees = roster_employees(Employee.objects.filter(
            workshop__status=RecordStatus.ACTIVE,
            workshop__name__in=WORKSHOP_MATERIAL_SECTION_CODES,
        )).select_related("workshop").order_by("workshop__name", "display_name", "id")
        if _requested_issue_scope(request) == "TASK_PACKAGING":
            workshops = [row for row in workshops if "PACKAGING" in WORKSHOP_MATERIAL_SECTION_CODES[row["name"]]]
            employees = employees.filter(workshop_id__in=[row["id"] for row in workshops])
        if ids is not None:
            workshops = [row for row in workshops if str(row['id']) in ids]
            employees = employees.filter(workshop_id__in=ids)
        return Response(
            {
                "data": {
                    "production_tasks": [
                        {
                            "id": str(item.pk),
                            "task_number": item.task_number,
                            "order_number": item.order_number,
                            "customer_name": item.customer_account.account_name if item.customer_account_id else "",
                            "status": item.status,
                        }
                        for item in tasks
                    ],
                    "workshops": [{"id": str(item["id"]), "name": item["name"]} for item in workshops],
                    "recipients": [
                        {"id": str(item.pk), "name": item.display_name, "workshop_id": str(item.workshop_id)}
                        for item in employees
                    ],
                }
            }
        )

    @action(detail=False, methods=["get"], url_path="eligible-products")
    def eligible_products(self, request):
        task_id = _uuid(request.query_params.get("production_task_id"), "production_task_id")
        if not task_id:
            raise ValidationError({"production_task_id": "必须选择生产订单。"})
        task = get_object_or_404(accessible_production_tasks(request), pk=task_id)
        products = material_issue_products_with_context(task)
        from apps.access_control.workshop_scopes import filter_task_products
        products = filter_task_products(products, request, 'material_issues.view_materialissue')
        return Response(
            {
                "data": [
                    {
                        **material_issue_product_data(item),
                        "line_number": item.line_number,
                        "quantity": item.quantity,
                    }
                    for item in products
                ]
            }
        )

    @extend_schema(
        parameters=[
            OpenApiParameter("task_id", OpenApiTypes.UUID, OpenApiParameter.PATH),
            OpenApiParameter("file_id", OpenApiTypes.UUID, OpenApiParameter.PATH),
        ],
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    @action(
        detail=False,
        methods=["get"],
        url_path=r"product-images/(?P<task_id>[^/.]+)/(?P<file_id>[^/.]+)",
    )
    def product_image(self, request, task_id=None, file_id=None):
        task_id = _uuid(task_id, "production_task_id")
        products = ProductionTaskProduct.objects.filter(production_task_id=task_id)
        from apps.access_control.workshop_scopes import filter_task_products
        if not accessible_production_tasks(request).filter(pk=task_id).exists():
            # 可查看领料单不一定可查看整张生产任务，只放行该领料单明确关联的产品图片。
            products = products.filter(material_issues__in=accessible_material_issues(request).filter(
                production_task_id=task_id,
            ))
        else:
            products = filter_task_products(products, request, 'material_issues.view_materialissue')
        task = get_object_or_404(
            ProductionTask.objects.filter(products__in=products).distinct(), pk=task_id,
        )
        image = get_object_or_404(BusinessFile.objects.filter(
            Q(production_task_product_images__product_line__in=products)
            | Q(production_task_products__in=products)
            | Q(pk__in=production_task_source_image_ids(task, product_ids=products.values("id"))),
            pk=_uuid(file_id, "file_id"), archived_at__isnull=True,
        ).distinct())
        if image.scan_status not in USABLE_FILE_SCAN_STATUSES:
            raise ValidationError({"file": "图片尚未通过安全扫描，暂不能查看。"})
        media_root = Path(settings.MEDIA_ROOT).resolve()
        storage_path = (media_root / image.storage_key).resolve()
        try:
            storage_path.relative_to(media_root)
        except ValueError as exc:
            raise Http404("文件路径无效。") from exc
        if not storage_path.is_file():
            raise Http404("文件不存在。")
        return FileResponse(storage_path.open("rb"), content_type=image.content_type, filename=image.original_name)

    @extend_schema(
        parameters=[ISSUE_SCOPE_PARAMETER, OpenApiParameter("production_task_id", OpenApiTypes.UUID, required=True),
                    OpenApiParameter("workshop_id", OpenApiTypes.UUID, required=True), OpenApiParameter("product_line_id", OpenApiTypes.UUID),
                    OpenApiParameter("issue_id", OpenApiTypes.UUID), OpenApiParameter("plan_category", str)],
        description="查询领料候选。车缝和装配整单按 data.items 中的 product_color_option 筛选半成品。"
                    "车缝及装配的原材料和分色半成品另有 product_color_options 数组，列出适用的产品行 id、款色 label 和该款 quantity_per_set 单耗。"
                    "同一辅料可适用于多款。装配管材按实物、加工状态和喷塑色合计，公共库存只计一次，不按产品色筛选。申请仍按 requirement_id 提交。",
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["get"])
    def requirements(self, request):
        task_id = _uuid(request.query_params.get("production_task_id"), "production_task_id")
        product_line_id = _uuid(request.query_params.get("product_line_id"), "product_line_id")
        workshop_id = _uuid(request.query_params.get("workshop_id"), "workshop_id")
        scope = _requested_issue_scope(request)
        if scope in metal_task.TASK_CATEGORIES:
            if not task_id or not workshop_id or product_line_id:
                raise ValidationError({"detail": "整单领料请从作业计划选择生产任务和车间，无需指定产品。"})
            task = get_object_or_404(accessible_production_tasks(request), pk=task_id)
            issue_id = _uuid(request.query_params.get("issue_id"), "issue_id")
            original = None
            if issue_id:
                original = get_object_or_404(accessible_material_issues(request), pk=issue_id, production_task=task,
                                             workshop_id=workshop_id, assembly_batch__kind=scope)
            from apps.access_control.resource_scopes import current_permission
            data, _, product_ids = metal_task.candidates(task, workshop_id, request,
                current_permission(request, "material_issues.view_materialissue"), scope=scope)
            if scope in MIXED_TASK_SCOPES:
                data["items"] = selectable_task_materials(task, product_ids, data["items"], original)
            products = material_issue_products_with_context(task).filter(pk__in=product_ids)
            data["products"] = [material_issue_product_data(product) for product in products]
            return Response({"data": data})
        task_packaging = scope == "TASK_PACKAGING"
        if task_packaging and product_line_id:
            raise ValidationError({"product_line_id": "整单包材不指定产品。"})
        if not task_id or (not product_line_id and not task_packaging) or not workshop_id:
            raise ValidationError({"detail": "必须同时选择生产订单、产品和领料车间。"})
        from apps.access_control.resource_scopes import current_permission
        from apps.access_control.workshop_scopes import require_task_workshop, filter_task_products
        code = current_permission(request, 'material_issues.view_materialissue')
        require_task_workshop(request, code, task_id, workshop_id)
        task = get_object_or_404(accessible_production_tasks(request), pk=task_id)
        if task_packaging:
            from ..task_packaging import packaging_rows
            workshop = get_object_or_404(Workshop.objects.filter(status=RecordStatus.ACTIVE), pk=workshop_id)
            if "PACKAGING" not in (material_section_codes_for_workshop(workshop.name) or ()):
                raise ValidationError({"workshop_id": "所选车间不可领取包材。"})
            issue_id = _uuid(request.query_params.get("issue_id"), "issue_id")
            current = get_object_or_404(accessible_material_issues(request), pk=issue_id, issue_scope="TASK_PACKAGING",
                                        production_task=task, workshop=workshop) if issue_id else None
            return Response({"data": packaging_rows(task, workshop, current)})
        if not task.products.filter(pk=product_line_id).exists():
            raise ValidationError({"product_line_id": "所选产品不属于该生产订单。"})
        product = get_object_or_404(filter_task_products(task.products.all(), request, code), pk=product_line_id)
        workshop = get_object_or_404(Workshop.objects.filter(status=RecordStatus.ACTIVE), pk=workshop_id)
        from apps.inventory.public_stock_mode import public_issues_enabled
        public_stock = public_issues_enabled()
        exclude_issue_id = None
        saved_raw_requirements = {}
        issue_id = _uuid(request.query_params.get("issue_id"), "issue_id")
        if issue_id:
            current_issue = get_object_or_404(accessible_material_issues(request), pk=issue_id)
            if (
                current_issue.production_task_id != task.pk
                or current_issue.product_line_id != product_line_id
                or current_issue.workshop_id != workshop.pk
            ):
                raise ValidationError({"issue_id": "领料单与所选订单、产品或车间不一致。"})
            public_stock = current_issue.stock_mode == "PUBLIC_V2"
            exclude_issue_id = current_issue.pk
            saved_raw_requirements = {str(pk): section for pk, section in current_issue.lines.filter(
                line_type="RAW", requirement_id__isnull=False,
            ).values_list("requirement_id", "section_code_snapshot")}
            allowed_section_codes = material_section_codes_for_issue(current_issue)
            from ..scopes import issue_plan_category
            plan_category = issue_plan_category(current_issue)
        else:
            plan_category = request.query_params.get("plan_category")
            allowed_section_codes = material_section_codes_for_workshop(workshop.name, plan_category)
        if allowed_section_codes is None:
            raise ValidationError({"plan_category": "作业计划类型与领料车间不一致或暂未开放生产领料。"})
        if "PACKAGING" not in saved_raw_requirements.values():
            allowed_section_codes = allowed_section_codes - {"PACKAGING"}
        if not issue_id and plan_category == 'SEWING':
            from apps.outsourcing.sewing_assignments import sewing_part_scope
            if sewing_part_scope(product_line_id=product_line_id) == {}:
                raise ValidationError({"plan_category": "当前产品没有已分给本厂的车缝部位，可在车间委外加工中核对分工。"})
        from ..scopes import cutting_source_line_ids, raw_line_allowed_for_plan, semi_plan_category, visible_new_issue_requirements
        cutting_sources = cutting_source_line_ids(product_line_id)
        source_plan_category = semi_plan_category(workshop.name, plan_category)
        use_set_count = source_plan_category in {"SEWING", "ASSEMBLY"}
        external_supply_ids = {str(pk) for pk in BomLine.objects.filter(
            section__bom__product_line_id=product_line_id, section__bom__archived_at__isnull=True,
            raw_values__purchase_required=False,
        ).values_list("pk", flat=True)}

        def is_visible_bom_source(row):
            return (row["requirement_id"] in saved_raw_requirements
                    or row["conversion_snapshot"]["bom_line_id"] not in external_supply_ids)

        _, specs, blockers, revision_hash = build_requirement_specs(task.pk)
        blockers = filter_blockers_for_scope(
            blockers,
            product_line_id=product_line_id,
            section_codes=allowed_section_codes,
        )
        blockers = [b for b in blockers if b["code"] != "PIPE_SERVICE_REQUIRED"]
        existing = {
            item.pk: item
            for item in OrderMaterialRequirement.objects.filter(id__in=[item["id"] for item in specs])
        }
        stock_zones = {}
        stock_material_ids = {item["raw_material"].pk for item in specs}
        for balance in MaterialStockBalance.objects.filter(
            measurement_kind="OTHER",
            raw_material_id__in=stock_material_ids,
            quality=MaterialStockQuality.AVAILABLE,
            quantity__gt=0,
            zone__status="ACTIVE",
            zone__warehouse__status="ACTIVE",
            zone__warehouse__warehouse_type="MATERIAL",
        ).select_related("zone").order_by("zone__zone_name", "id"):
            key = (balance.raw_material_id, balance.unit_id)
            zones = stock_zones.setdefault(key, [])
            if balance.zone.zone_name not in zones:
                zones.append(balance.zone.zone_name)
        pending_raw, _ = pending_issue_quantities(requirement_ids=[item["id"] for item in specs], exclude_issue_id=exclude_issue_id)
        used_by_product = product_material_usage(product_line_id, existing.keys(), exclude_issue_id=exclude_issue_id)
        public_pending = ordinary_pending_stock_quantities(stock_material_ids, exclude_issue_id=exclude_issue_id)
        rows = []
        for spec in specs:
            if spec["section_code"] == "PACKAGING" and str(spec["id"]) not in saved_raw_requirements:
                continue
            if spec["section_code"] not in allowed_section_codes:
                continue
            order_contributions = spec["contributions"]
            if str(spec["id"]) not in saved_raw_requirements:
                order_contributions = [item for item in order_contributions if item["bom_line"].purchase_required]
            contributions = [item for item in order_contributions if item["product_line"].pk == product_line_id]
            plan_lines = [item["bom_line"] for item in contributions if raw_line_allowed_for_plan(
                item["bom_line"].pk, spec["section_code"], source_plan_category, cutting_sources)]
            if not plan_lines:
                continue
            current = existing.get(spec["id"])
            internal = current.internal_issued_quantity if current else 0
            outsourcing = current.outsourcing_issued_quantity if current else 0
            pending = pending_raw.get(spec["id"], 0)
            required = sum(item["quantity"] for item in order_contributions)
            remaining = required - internal - outsourcing - pending
            product_remaining = sum(item["quantity"] for item in contributions) - used_by_product[spec["id"]]
            stock = ordinary_available_stock(spec["raw_material"].pk, spec["unit"].pk)
            stock_pending = public_pending.get((spec["raw_material"].pk, spec["unit"].pk), 0)
            material = spec["raw_material"]
            part_names = list(dict.fromkeys(
                (item["bom_line"].part_name or item["bom_line"].material or "").strip()
                for item in contributions if (item["bom_line"].part_name or item["bom_line"].material or "").strip()
            ))
            bom_attributes = merge_bom_attribute_fields(
                bom_attribute_fields(item["bom_line"])
                for item in contributions
            )
            rows.append(
                {
                    "requirement_id": str(spec["id"]),
                    "stock_item_id": str(material.pk),
                    "line_type": spec["line_type"],
                    "section_code": spec["section_code"],
                    "material_number": "",
                    "material_name": material.material_name,
                    "part_names": part_names,
                    "bom_attributes": bom_attributes,
                    "specification": material.specification,
                    "color": material.color.color_name if material.color_id else material.color_snapshot,
                    "unit": spec["unit"].unit_name,
                    "required_quantity": str(required),
                    **(issue_set_usage(plan_lines, spec["unit"]) if use_set_count else {}),
                    "internal_issued_quantity": str(internal),
                    "outsourcing_issued_quantity": str(outsourcing),
                    "pending_issue_quantity": str(pending),
                    "order_remaining": str(max(remaining, 0)),
                    "product_order_remaining": str(max(product_remaining, 0)),
                    "available_stock": str(stock),
                    "max_issue_quantity": str(max(stock - stock_pending, 0)),
                    "warehouse_zones": stock_zones.get((material.pk, spec["unit"].pk), []),
                    "bom_version": max(item["bom"].version_number for item in spec["contributions"]),
                    "validation_errors": [],
                }
            )
            if public_stock:
                rows[-1]["public_pending_quantity"] = str(stock_pending)
        if "PROFILE" in allowed_section_codes:
            pipe_rows, pipe_blockers = pipe_requirement_rows(task.pk, product_line_id,
                exclude_issue_id=exclude_issue_id, public_stock=public_stock)
            for row in pipe_rows:
                if is_visible_bom_source(row):
                    if use_set_count:
                        row["quantity_per_set"] = str(row["conversion_snapshot"]["pieces_per_product"])
                    rows.append(row)
            blockers.extend(pipe_blockers)
        from ..catalog_requirements import catalog_requirement_rows
        catalog_rows, catalog_blockers = catalog_requirement_rows(task.pk, product_line_id,
            exclude_issue_id=exclude_issue_id, use_set_count=use_set_count)
        blockers.extend(item for item in catalog_blockers if item["section_code"] in allowed_section_codes)
        catalog_rows = [row for row in catalog_rows if row["section_code"] in allowed_section_codes and is_visible_bom_source(row)
            and (row["section_code"] != "PACKAGING" or row["requirement_id"] in saved_raw_requirements)
            and raw_line_allowed_for_plan(_uuid(row['conversion_snapshot']['bom_line_id'], 'bom_line_id'),
                row['section_code'], source_plan_category, cutting_sources)]
        if public_stock:
            rows.extend(catalog_rows)
        elif catalog_rows:
            blockers.append({"code": "PUBLIC_STOCK_FLOW_DISABLED", "detail": "新材料领料须使用既有公共库存入口，不能回退到旧材料余额。"})
        if public_stock:
            if "SEMI" in allowed_section_codes:
                from ..public_semi_requirements import public_semi_requirement_rows
                from ..scopes import semi_plan_category
                semi_rows, semi_blockers = public_semi_requirement_rows(
                    task.pk, product_line_id, exclude_issue_id=exclude_issue_id,
                    plan_category=semi_plan_category(workshop.name, plan_category))
                rows.extend(semi_rows)
                blockers.extend(semi_blockers)
            for row in rows:
                row["stock_mode"] = "PUBLIC_V2"
            if not issue_id:
                rows = visible_new_issue_requirements(rows, source_plan_category)
            return Response({"data": {"stock_mode": "PUBLIC_V2", "source_revision_hash": revision_hash,
                                       "items": rows, "blockers": blockers}})
        if "SEMI" in allowed_section_codes:
            rows.extend(legacy_semi_rows(task, product, use_set_count=use_set_count, exclude_issue_id=exclude_issue_id))
        if not issue_id:
            rows = visible_new_issue_requirements(rows, source_plan_category)
        return Response({"data": {"source_revision_hash": revision_hash, "items": rows, "blockers": blockers}})
