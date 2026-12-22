from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance, require_matching_etag
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.core.audit import write_audit_log
from apps.core.daily_numbering import next_daily_business_number
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier

from .exceptions import FinanceConflict
from .supplier_invoice_models import SupplierInvoice


class SupplierInvoiceQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=200, allow_blank=True)
    party_type = serializers.ChoiceField(choices=("SUPPLIER", "FACTORY"), required=False)
    supplier_id = serializers.UUIDField(required=False)
    factory_id = serializers.UUIDField(required=False)
    record_kind = serializers.ChoiceField(choices=SupplierInvoice.RecordKind.values, required=False)
    month = serializers.RegexField(r"^(?!0000)[0-9]{4}-(0[1-9]|1[0-2])$", required=False)
    status = serializers.ChoiceField(choices=SupplierInvoice.Status.values, required=False)


class SupplierInvoiceCreateSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField(required=False, allow_null=True)
    factory_id = serializers.UUIDField(required=False, allow_null=True)
    record_kind = serializers.ChoiceField(
        choices=SupplierInvoice.RecordKind.values, default=SupplierInvoice.RecordKind.INVOICE,
    )
    invoice_date = serializers.DateField()
    invoice_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    amount = serializers.DecimalField(max_digits=22, decimal_places=2, min_value=Decimal("0.01"))
    tax_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100"),
        required=False, allow_null=True,
    )
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if bool(attrs.get("supplier_id")) == bool(attrs.get("factory_id")):
            raise serializers.ValidationError("请选择一家材料供应商或一家加工厂。")
        return attrs


class SupplierInvoiceVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class SupplierInvoiceOutputSerializer(serializers.ModelSerializer):
    party_type = serializers.CharField(read_only=True)
    record_kind_display = serializers.CharField(source="get_record_kind_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    etag = serializers.SerializerMethodField()

    def get_etag(self, obj) -> str:
        return etag_for_instance(obj)

    class Meta:
        model = SupplierInvoice
        fields = [
            "id", "number", "party_type", "supplier_id", "factory_id", "party_name",
            "record_kind", "record_kind_display", "invoice_date", "invoice_number",
            "amount", "tax_rate", "note", "status", "status_display",
            "recorded_by_name", "created_at", "voided_at", "void_reason", "etag",
        ]


class SupplierInvoiceViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    serializer_class = SupplierInvoiceOutputSerializer
    pagination_class = StandardPageNumberPagination
    action_permission_map = {
        "list": "finance.view_supplierledger",
        "retrieve": "finance.view_supplierledger",
        "create": "finance.add_purchasepayable",
        "void": "finance.confirm_purchasepayable",
    }

    def get_queryset(self):
        qs = SupplierInvoice.objects.all()
        if self.action != "list" or getattr(self, "swagger_fake_view", False):
            return qs
        query = SupplierInvoiceQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        f = query.validated_data
        if f.get("party_type") == "SUPPLIER":
            qs = qs.filter(supplier_id__isnull=False)
        elif f.get("party_type") == "FACTORY":
            qs = qs.filter(factory_id__isnull=False)
        for field in ("supplier_id", "factory_id", "record_kind", "status"):
            if f.get(field):
                qs = qs.filter(**{field: f[field]})
        if month := f.get("month"):
            qs = qs.filter(invoice_date__year=int(month[:4]), invoice_date__month=int(month[5:7]))
        if term := f.get("q"):
            qs = qs.filter(Q(party_name__icontains=term) | Q(number__icontains=term) | Q(invoice_number__icontains=term))
        return qs

    @extend_schema(parameters=[SupplierInvoiceQuerySerializer], responses=SupplierInvoiceOutputSerializer(many=True))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, pk=None):
        obj = self.get_object()
        return Response({"data": self.get_serializer(obj).data}, headers={"ETag": etag_for_instance(obj)})

    @transaction.atomic
    @extend_schema(request=SupplierInvoiceCreateSerializer, responses={201: SupplierInvoiceOutputSerializer})
    def create(self, request):
        serializer = SupplierInvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("supplier_id"):
            supplier = get_object_or_404(Supplier, pk=data["supplier_id"])
            factory, party_name = None, supplier.supplier_name
        else:
            factory = get_object_or_404(OutsourcingFactory, pk=data["factory_id"])
            supplier, party_name = None, factory.name
        obj = SupplierInvoice.objects.create(
            number=next_daily_business_number("SUPPLIER_INVOICE", data["invoice_date"]),
            supplier=supplier,
            factory=factory,
            party_name=party_name,
            record_kind=data["record_kind"],
            invoice_date=data["invoice_date"],
            invoice_number=data.get("invoice_number", "").strip(),
            amount=data["amount"],
            tax_rate=data.get("tax_rate"),
            note=data.get("note", "").strip(),
            recorded_by=request.employee,
            recorded_by_name=request.employee.display_name,
        )
        write_audit_log(
            object_type="SUPPLIER_INVOICE", object_id=obj.pk, action="CREATE",
            actor_employee=request.employee, request=request,
            context_type=obj.party_type, context_id=obj.factory_id or obj.supplier_id,
            after_data={"number": obj.number, "record_kind": obj.record_kind, "amount": str(obj.amount)},
        )
        return Response({"data": self.get_serializer(obj).data}, status=201, headers={"ETag": etag_for_instance(obj)})

    @transaction.atomic
    @extend_schema(
        request=SupplierInvoiceVoidSerializer,
        responses=SupplierInvoiceOutputSerializer,
        parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
    )
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        obj = get_object_or_404(SupplierInvoice.objects.select_for_update(), pk=pk)
        require_matching_etag(request, obj)
        if obj.status == SupplierInvoice.Status.VOID:
            raise FinanceConflict("INVOICE_VOID", "发票记录已作废。")
        serializer = SupplierInvoiceVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj.status = SupplierInvoice.Status.VOID
        obj.voided_at = timezone.now()
        obj.voided_by = request.employee
        obj.void_reason = serializer.validated_data["reason"]
        obj.save(update_fields=["status", "voided_at", "voided_by", "void_reason", "updated_at"])
        write_audit_log(
            object_type="SUPPLIER_INVOICE", object_id=obj.pk, action="VOID",
            actor_employee=request.employee, request=request,
            context_type=obj.party_type, context_id=obj.factory_id or obj.supplier_id,
            after_data={"number": obj.number, "void_reason": obj.void_reason},
        )
        return Response({"data": self.get_serializer(obj).data}, headers={"ETag": etag_for_instance(obj)})
