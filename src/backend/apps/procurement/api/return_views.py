from uuid import UUID

from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access_control import module_policy, sales_policy
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.inventory.models import MaterialInbound, PurchaseInboundSection
from apps.inventory.pipe_receipt_basis import is_root_receipt
from apps.production_tasks.selectors import accessible_production_tasks

from ..completion_services import advance_purchase_return
from ..purchase_scope import PACKAGING_PERMISSION, packaging_order_filter
from ..source_access import current_operations, packaging_purchase_tasks, purchase_order_access
from ..selectors import active_purchase_orders, direct_return_lines_for_order, purchase_return_amount
from ..models import PurchaseOrderStatus, PurchaseReturn, PurchaseReturnLine, PurchaseReturnStatus, PurchaseScope


PACKAGING_SECTIONS = (PurchaseInboundSection.PACKAGING, PurchaseInboundSection.D)


def _return_scope(record):
    order = record.purchase_order
    if order.status == PurchaseOrderStatus.RECEIPT_ONLY:
        return PurchaseScope.PACKAGING if record.inbound.material_section in PACKAGING_SECTIONS else PurchaseScope.STANDARD
    return order.purchase_group.purchase_scope if order.purchase_group_id else PurchaseScope.STANDARD


class PurchaseReturnLineSerializer(serializers.ModelSerializer):
    material_catalog_id = serializers.UUIDField(source="inbound_line.material_catalog_id", read_only=True, allow_null=True)
    material_selection_snapshot = serializers.JSONField(source="inbound_line.material_selection_snapshot", read_only=True)
    return_bar_count = serializers.IntegerField(source='inbound_line.return_bar_count', read_only=True, allow_null=True)
    raw_bar_length_m = serializers.DecimalField(source='inbound_line.raw_bar_length_m', max_digits=19, decimal_places=3, read_only=True, allow_null=True)
    purchase_order_line_id = serializers.UUIDField(source="inbound_line.purchase_order_line_id", read_only=True)
    product_name = serializers.CharField(source="inbound_line.product_name_snapshot", read_only=True)
    material = serializers.CharField(source="inbound_line.material_snapshot", read_only=True)
    part_name = serializers.CharField(source="inbound_line.part_name_snapshot", read_only=True)
    specification = serializers.CharField(source="inbound_line.specification_snapshot", read_only=True)
    material_attributes_snapshot = serializers.JSONField(source="inbound_line.material_attributes_snapshot", read_only=True)
    color = serializers.SerializerMethodField()
    unit = serializers.SerializerMethodField()
    quality_remark = serializers.CharField(source="inbound_line.quality_remark", read_only=True)

    class Meta:
        model = PurchaseReturnLine
        fields = ["id", "inbound_line_id", "purchase_order_line_id", "product_name", "material", "part_name", "specification", "material_attributes_snapshot", "material_catalog_id", "material_selection_snapshot", "color", "unit", "quantity", "quality_remark", "return_bar_count", "raw_bar_length_m"]
        read_only_fields = fields

    def get_color(self, obj):
        purchase_order_line = obj.inbound_line.purchase_order_line
        return purchase_order_line.color_snapshot if purchase_order_line else ""

    def get_unit(self, obj) -> str:
        return '根' if is_root_receipt(obj.inbound_line) else obj.inbound_line.source_unit_text_snapshot


class PurchaseReturnSerializer(serializers.ModelSerializer):
    return_amount = serializers.SerializerMethodField()
    currency_code = serializers.CharField(source="purchase_order.currency_code_snapshot", read_only=True)
    order_number = serializers.CharField(source="purchase_order.order_number", read_only=True)
    production_task_number = serializers.CharField(source="purchase_order.production_task_number_snapshot", read_only=True)
    sample_number = serializers.CharField(source="purchase_order.sample_number_snapshot", read_only=True, allow_blank=True)
    purchase_scope = serializers.SerializerMethodField()
    inbound_number = serializers.CharField(source="inbound.inbound_number", read_only=True)
    supplier_number = serializers.CharField(source="supplier_number_snapshot", read_only=True)
    supplier_name = serializers.CharField(source="supplier_name_snapshot", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    generated_by_name = serializers.CharField(source="generated_by_employee.display_name", read_only=True)
    confirmed_by_name = serializers.CharField(source="confirmed_by_employee.display_name", read_only=True, default="")
    completed_by_name = serializers.CharField(source="completed_by_employee.display_name", read_only=True, default="")
    lines = PurchaseReturnLineSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseReturn
        fields = ["id", "return_number", "purchase_order_id", "order_number", "production_task_number", "sample_number", "purchase_scope", "inbound_id", "inbound_number", "supplier_id", "supplier_number", "supplier_name", "return_amount", "currency_code", "status", "status_display", "generated_by_name", "confirmed_by_name", "completed_by_name", "created_at", "confirmed_at", "completed_at", "updated_at", "lines"]
        read_only_fields = fields

    def get_return_amount(self, instance) -> str | None:
        return purchase_return_amount(instance)

    @extend_schema_field(serializers.ChoiceField(choices=PurchaseScope.choices))
    def get_purchase_scope(self, instance):
        return _return_scope(instance)


class PurchaseReturnViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    return_read_permissions = (
        "procurement.view_purchaseorder",
        "inventory.receive_material",
        "inventory.quality_confirm_material",
        PACKAGING_PERMISSION,
    )
    action_permission_map = {
        "list": return_read_permissions, "retrieve": return_read_permissions,
        "stats": return_read_permissions, "filter_options": return_read_permissions,
        "confirm": ("procurement.submit_purchaseorder", PACKAGING_PERMISSION),
        "complete": ("procurement.submit_purchaseorder", PACKAGING_PERMISSION),
    }
    serializer_class = PurchaseReturnSerializer

    def _operations(self):
        if module_policy.enabled():
            return current_operations(self.request, "procurement.view_purchaseorder")
        codes = self.action_permission_map.get(self.action, ())
        return tuple(code for code in codes if sales_policy.has_permission(self.request, code))

    def get_queryset(self):
        operations = self._operations()
        warehouse = {"inventory.receive_material", "inventory.quality_confirm_material"}
        # 仓库直收没有采购组，退货按原入库分区办理，不随补单或供应商分类变动。
        packaging = packaging_order_filter("purchase_order__") | Q(
            purchase_order__status=PurchaseOrderStatus.RECEIPT_ONLY,
            inbound_id__in=MaterialInbound.objects.filter(material_section__in=PACKAGING_SECTIONS).values("pk"),
        )
        packaging_access = packaging & Q(purchase_order__production_task_id__in=packaging_purchase_tasks(self.request).values("pk"))
        access = Q(pk__in=[])
        for code in set(operations) - {PACKAGING_PERMISSION}:
            tasks = accessible_production_tasks(self.request, permission=code).values("id")
            scope = purchase_order_access(tasks, self.request, "purchase_order__", permission=code)
            access |= scope if code in warehouse else scope & ~packaging
        if PACKAGING_PERMISSION in operations:
            access |= packaging_access
        queryset = PurchaseReturn.objects.filter(
            access, purchase_order__archived_at__isnull=True,
        )
        scope = self.request.query_params.get("purchase_scope")
        if scope == PurchaseScope.PACKAGING:
            queryset = queryset.filter(packaging)
        elif scope == PurchaseScope.STANDARD:
            queryset = queryset.exclude(packaging)
        elif scope:
            raise ValidationError({"purchase_scope": "采购范围参数不正确。"})
        lines = PurchaseReturnLine.objects.select_related("inbound_line", "inbound_line__purchase_order_line")
        if self.action in {"list", "retrieve", "stats", "filter_options"}:
            from apps.inventory.models import MaterialInboundLine
            from apps.inventory.purchase_receiving_sections import assigned_receiving_sections, receiving_lines_in_scope

            sections = assigned_receiving_sections(self.request)
            if sections is not None:
                inbound_lines = receiving_lines_in_scope(
                    MaterialInboundLine.objects.all(), sections, order_field="inbound__purchase_order",
                )
                other_scope = packaging_access if PACKAGING_PERMISSION in operations else Q(pk__in=[])
                for code in ("procurement.view_purchaseorder", "inventory.quality_confirm_material"):
                    if code in operations:
                        tasks = accessible_production_tasks(self.request, permission=code).values("id")
                        scope = purchase_order_access(tasks, self.request, "purchase_order__", permission=code)
                        other_scope |= (scope & ~packaging) if code == "procurement.view_purchaseorder" else scope
                full_records = PurchaseReturn.objects.filter(other_scope).order_by().values("pk")
                lines = lines.filter(Q(inbound_line__in=inbound_lines) | Q(return_order_id__in=full_records))
                queryset = queryset.filter(Exists(lines.filter(return_order_id=OuterRef("pk"))))
        if self.action in {"list", "stats"}:
            for field in ("purchase_order_id", "supplier_id"):
                value = self.request.query_params.get(field, "").strip()
                if not value:
                    continue
                try:
                    value = UUID(value)
                except ValueError as exc:
                    raise ValidationError({field: "编号格式不正确。"}) from exc
                if field == "purchase_order_id":
                    queryset, lines = self._for_order(queryset, lines, value)
                else:
                    queryset = queryset.filter(supplier_id=value)
        if self.action in {"list", "retrieve"}:
            queryset = queryset.select_related("purchase_order__purchase_group", "inbound", "generated_by_employee", "confirmed_by_employee", "completed_by_employee").prefetch_related(
                Prefetch("lines", queryset=lines),
            )
        elif self.action not in {"stats", "filter_options"}:
            queryset = queryset.select_related("purchase_order__purchase_group", "inbound", "generated_by_employee", "confirmed_by_employee", "completed_by_employee").prefetch_related("lines__inbound_line")
        if self.action not in {"list", "stats"}:
            return queryset
        status = self.request.query_params.get("status", "").strip()
        if status:
            if status not in PurchaseReturnStatus.values:
                raise ValidationError({"status": "退货状态不正确。"})
            if self.action == "list":
                queryset = queryset.filter(status=status)
        keyword = self.request.query_params.get("q", "").strip()
        if keyword:
            queryset = queryset.filter(
                Q(purchase_order__production_task_number_snapshot__icontains=keyword)
                | Q(return_number__icontains=keyword)
                | Q(purchase_order__order_number__icontains=keyword)
                | Q(supplier_name_snapshot__icontains=keyword)
            )
        ordering = self.request.query_params.get("ordering", "-updated_at")
        if ordering not in {"updated_at", "-updated_at"}:
            raise ValidationError({"ordering": "仅支持按更新时间排序。"})
        return queryset.order_by(ordering, "id")

    @staticmethod
    def _for_order(queryset, lines, order_id):
        # 补单没有直收退货的外键。先限于当前岗位和分区可见的任务，再按实际抵扣关联。
        direct_tasks = queryset.filter(purchase_order__status=PurchaseOrderStatus.RECEIPT_ONLY).order_by().values(
            "purchase_order__production_task_id",
        )
        order = active_purchase_orders().filter(pk=order_id, production_task_id__in=direct_tasks).first()
        linked = direct_return_lines_for_order(order) if order else []
        if not linked:
            return queryset.filter(purchase_order_id=order_id), lines
        visible = lines.filter(pk__in=[line.pk for line in linked])
        queryset = queryset.filter(Q(purchase_order_id=order_id) | Q(pk__in=visible.order_by().values("return_order_id")))
        lines = lines.filter(Q(return_order__purchase_order_id=order_id) | Q(pk__in=[line.pk for line in linked]))
        return queryset, lines

    @action(detail=False, methods=["get"])
    def stats(self, request):
        # 页签统计不受当前页码和状态限制，仍应用关键词、供应商和数据权限。
        counts = self.get_queryset().aggregate(
            total=Count("id"),
            QUALITY_GENERATED=Count("id", filter=Q(status=PurchaseReturnStatus.QUALITY_GENERATED)),
            PROCUREMENT_CONFIRMED=Count("id", filter=Q(status=PurchaseReturnStatus.PROCUREMENT_CONFIRMED)),
            COMPLETED=Count("id", filter=Q(status=PurchaseReturnStatus.COMPLETED)),
        )
        return Response({"data": counts})

    @action(detail=False, methods=["get"], url_path="filter-options")
    def filter_options(self, request):
        # 每家供应商只取可见退货单中最新的名称快照，避免泄露其他业务范围的供应商。
        records = self.get_queryset().order_by("supplier_id", "-updated_at", "id").distinct("supplier_id").values(
            "supplier_id", "supplier_number_snapshot", "supplier_name_snapshot",
        )
        suppliers = [{"id": row["supplier_id"], "supplier_number": row["supplier_number_snapshot"],
                      "supplier_name": row["supplier_name_snapshot"]} for row in records]
        return Response({"data": {"suppliers": suppliers}})

    def retrieve(self, request, *args, **kwargs):
        record = self.get_object()
        response = Response({"data": self.get_serializer(record).data})
        response["ETag"] = etag_for_instance(record)
        return response

    def _advance(self, request, target_status):
        operations = self._operations()
        if operations == (PACKAGING_PERMISSION,) and not packaging_purchase_tasks(request).exists():
            self.permission_denied(request, message="当前账号没有可办理包材退货的跟进任务。")
        record = self.get_object()
        if _return_scope(record) == PurchaseScope.PACKAGING:
            tasks = packaging_purchase_tasks(request)
        else:
            standard_permission = next(code for code in operations if code != PACKAGING_PERMISSION)
            tasks = accessible_production_tasks(request, permission=standard_permission)
        advance_purchase_return(
            return_id=record.pk, target_status=target_status,
            allowed_task_ids=tasks.filter(archived_at__isnull=True).order_by().values_list("pk", flat=True),
            actor_employee=request.employee, request=request,
        )
        return self.retrieve(request)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        return self._advance(request, PurchaseReturnStatus.PROCUREMENT_CONFIRMED)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self._advance(request, PurchaseReturnStatus.COMPLETED)
