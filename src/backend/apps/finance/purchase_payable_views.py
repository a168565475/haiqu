from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access_control.sales_policy import has_permission
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from .manual_payable_matching import ReconciliationResponseSerializer, reconciliation_rows
from .purchase_payable_models import PurchasePayable
from .purchase_payable_packages import confirmed_package_sources, legacy_package_line, purchase_package_receipts_for_orders
from .purchase_payable_quantities import quantity_reviews
from .purchase_payable_selectors import (
    package_component_purchase_lines, purchase_payables, purchase_payable_lines,
    purchase_payable_status_counts, purchase_payable_suppliers,
)
from .purchase_payable_serializers import (
    PURCHASE_PAYABLE_SECTIONS,
    PurchasePayableLineQuerySerializer,
    PurchasePayablePageSerializer,
    PurchasePayablePricingSerializer,
    PurchasePayableQuerySerializer,
    PurchasePayableResponseSerializer,
    PurchasePayableSerializer,
    PurchasePayableVoidSerializer,
    PurchasePayableListLineSerializer,
    PurchasePayableLinePageSerializer,
    PurchasePayableFilterOptionsResponseSerializer,
)
from .services import carry_etag
from . import purchase_payable_services


class PurchasePayableViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    serializer_class = PurchasePayableSerializer
    http_method_names = ["get", "patch", "post", "head", "options"]
    action_permission_map = {
        "list": "finance.view_purchasepayable",
        "retrieve": "finance.view_purchasepayable",
        "reconciliation": "finance.view_purchasepayable",
        "lines": "finance.view_purchasepayable",
        "filter_options": "finance.view_purchasepayable",
        "pricing": "finance.change_purchasepayable",
        "confirm": "finance.confirm_purchasepayable",
        "void": "finance.void_purchasepayable",
    }

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PurchasePayable.objects.none()
        query = PurchasePayableQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return purchase_payables(query.validated_data, detail=self.action == "retrieve")

    def payable_response(self, payable, *, status=200):
        current = purchase_payables(detail=True).get(pk=payable.pk)
        context = {"quantity_reviews": quantity_reviews(current.lines.all()), "include_receipt_sources": True}
        return Response(
            {"data": PurchasePayableSerializer(current, context=context).data},
            status=status,
            headers={"ETag": etag_for_instance(current)},
        )

    @extend_schema(parameters=[PurchasePayableQuerySerializer], responses=PurchasePayablePageSerializer)
    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        context = {"quantity_reviews": quantity_reviews([line for payable in page for line in payable.lines.all()])}
        return self.get_paginated_response(PurchasePayableSerializer(page, many=True, context=context).data)

    @extend_schema(parameters=[PurchasePayableLineQuerySerializer], responses=PurchasePayableLinePageSerializer)
    @action(detail=False, methods=["get"])
    def lines(self, request):
        query = PurchasePayableLineQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page = self.paginate_queryset(purchase_payable_lines(query.validated_data))
        section = query.validated_data.get("material_section")
        orders = {line.payable.material_inbound.purchase_order_id: line.payable.material_inbound.purchase_order
                  for line in page if legacy_package_line(line) and line.payable.material_inbound.purchase_order_id}
        packages = purchase_package_receipts_for_orders(list(orders.values()))
        members = {member_id for package in packages for member_id in package.member_ids}
        package_snapshots = [line.payable.set_snapshot for line in page if line.payable.set_anchor_line_id]
        package_snapshots.extend(package.data for package in packages)
        context = {
            "quantity_reviews": quantity_reviews(page),
            "legacy_packages": {member_id: package for package in packages for member_id in package.member_ids},
            "confirmed_package_members": set(confirmed_package_sources(members).values_list("purchase_order_line_id", flat=True)),
            "package_component_materials": package_component_purchase_lines(package_snapshots),
            "section_component_ids": set(package_component_purchase_lines(package_snapshots, section)) if section else None,
        }
        response = self.get_paginated_response(PurchasePayableListLineSerializer(page, many=True, context=context).data)
        response.data["status_counts"] = purchase_payable_status_counts(query.validated_data)
        return response

    @extend_schema(responses=PurchasePayableFilterOptionsResponseSerializer)
    @action(detail=False, methods=["get"], url_path="filter-options")
    def filter_options(self, request):
        return Response({"data": {
            "suppliers": purchase_payable_suppliers(),
            "material_sections": [{"key": key, "label": label} for key, label in PURCHASE_PAYABLE_SECTIONS.items()],
        }})

    @extend_schema(responses=PurchasePayableResponseSerializer)
    def retrieve(self, request, *args, **kwargs):
        return self.payable_response(self.get_object())

    @extend_schema(responses=ReconciliationResponseSerializer)
    @action(detail=True, methods=["get"])
    def reconciliation(self, request, pk=None):
        payable = self.get_object()
        return Response({"data": reconciliation_rows(warehouse_id=payable.pk)}, headers={"ETag": etag_for_instance(payable)})

    @extend_schema(
        request=PurchasePayablePricingSerializer,
        responses=PurchasePayableResponseSerializer,
        parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
    )
    @action(detail=True, methods=["patch"])
    @transaction.atomic
    def pricing(self, request, pk=None):
        serializer = PurchasePayablePricingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        should_confirm = data.pop("confirm", False)
        if should_confirm and not has_permission(request, "finance.confirm_purchasepayable"):
            raise PermissionDenied("没有确认采购应付权限。")
        if data.get("package_anchor_id"):
            payable, source_etag = purchase_payable_services.price_legacy_package(request, pk, data)
            if should_confirm:
                carry_etag(request, payable)
                payable = purchase_payable_services.confirm_payable(request, payable.pk)
            response = self.payable_response(payable)
            response.data["source_etag"] = source_etag
            return response
        payable = purchase_payable_services.update_payable_pricing(request, pk, data)
        if should_confirm:
            carry_etag(request, payable)
            payable = purchase_payable_services.confirm_payable(request, payable.pk)
        return self.payable_response(payable)

    @extend_schema(
        request=None,
        responses=PurchasePayableResponseSerializer,
        parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
    )
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        payable = purchase_payable_services.confirm_payable(request, pk)
        return self.payable_response(payable)

    @extend_schema(
        request=PurchasePayableVoidSerializer,
        responses=PurchasePayableResponseSerializer,
        parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
    )
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        serializer = PurchasePayableVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payable = purchase_payable_services.void_payable(request, pk, serializer.validated_data["reason"])
        return self.payable_response(payable)
