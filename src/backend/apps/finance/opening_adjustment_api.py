from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Sum
from django.db.models.functions import Coalesce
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
from .opening_adjustment_models import OpeningBalancePayable, PayableAdjustment
from .payable_cut_off import assert_after_cut_off, assert_opening_not_counted
from .supplier_settlement_models import SupplierAllocation, SupplierSettlementDocument
from .supplier_settlement_selectors import application_line_balances, lock_party

ZERO = Decimal("0.00")
ACTIVE_SETTLEMENT = SupplierSettlementDocument.Status.ACTIVE


def _resolve_party(supplier_id, factory_id):
    if bool(supplier_id) == bool(factory_id):
        raise ValidationError("请选择一家材料供应商或一家加工厂。")
    if supplier_id:
        party = get_object_or_404(Supplier, pk=supplier_id)
        return party, None, party.supplier_name
    party = get_object_or_404(OutsourcingFactory, pk=factory_id)
    return None, party, party.name


class OpeningPayableQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=200, allow_blank=True)
    party_type = serializers.ChoiceField(choices=("SUPPLIER", "FACTORY"), required=False)
    supplier_id = serializers.UUIDField(required=False)
    factory_id = serializers.UUIDField(required=False)
    direction = serializers.ChoiceField(choices=OpeningBalancePayable.Direction.values, required=False)
    status = serializers.ChoiceField(choices=OpeningBalancePayable.Status.values, required=False)
    cut_off_date = serializers.DateField(required=False)


class OpeningPayableCreateSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField(required=False, allow_null=True)
    factory_id = serializers.UUIDField(required=False, allow_null=True)
    direction = serializers.ChoiceField(
        choices=OpeningBalancePayable.Direction.values, default=OpeningBalancePayable.Direction.PAYABLE,
    )
    cut_off_date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=22, decimal_places=2, min_value=Decimal("0.01"))
    source_code = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if bool(attrs.get("supplier_id")) == bool(attrs.get("factory_id")):
            raise serializers.ValidationError("请选择一家材料供应商或一家加工厂。")
        return attrs


class OpeningPayableVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class OpeningPayableOutputSerializer(serializers.ModelSerializer):
    party_type = serializers.CharField(read_only=True)
    direction_display = serializers.CharField(source="get_direction_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    paid_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=ZERO)
    remaining_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=ZERO)
    payment_status = serializers.SerializerMethodField()
    etag = serializers.SerializerMethodField()

    def get_etag(self, obj) -> str:
        return etag_for_instance(obj)

    def get_payment_status(self, obj) -> str:
        if obj.status == OpeningBalancePayable.Status.VOID:
            return "VOID"
        if obj.direction == OpeningBalancePayable.Direction.PREPAYMENT:
            return "PREPAYMENT"
        paid = getattr(obj, "paid_amount", ZERO) or ZERO
        if paid >= obj.amount:
            return "PAID"
        if paid > ZERO:
            return "PARTIALLY_PAID"
        return "WAITING_PAYMENT"

    class Meta:
        model = OpeningBalancePayable
        fields = [
            "id", "number", "party_type", "supplier_id", "factory_id", "party_name",
            "direction", "direction_display", "cut_off_date", "amount", "paid_amount",
            "remaining_amount", "payment_status", "source_code", "note",
            "status", "status_display", "recorded_by_name", "created_at",
            "voided_at", "void_reason", "etag",
        ]


class OpeningPayableViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    serializer_class = OpeningPayableOutputSerializer
    pagination_class = StandardPageNumberPagination
    action_permission_map = {
        "list": "finance.view_purchasepayable",
        "retrieve": "finance.view_purchasepayable",
        "create": "finance.add_purchasepayable",
        "void": "finance.confirm_purchasepayable",
    }

    def get_queryset(self):
        allocations = SupplierAllocation.objects.filter(
            opening_payable_id=OuterRef("pk"),
            offset__status=ACTIVE_SETTLEMENT,
            offset__payment__status=ACTIVE_SETTLEMENT,
        ).order_by().values("opening_payable_id").annotate(total=Sum("amount")).values("total")
        qs = OpeningBalancePayable.objects.annotate(
            paid_amount=Coalesce(allocations, ZERO),
        )
        if self.action != "list" or getattr(self, "swagger_fake_view", False):
            return qs
        query = OpeningPayableQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        f = query.validated_data
        if f.get("party_type") == "SUPPLIER":
            qs = qs.filter(supplier_id__isnull=False)
        elif f.get("party_type") == "FACTORY":
            qs = qs.filter(factory_id__isnull=False)
        for field in ("supplier_id", "factory_id", "direction", "status", "cut_off_date"):
            if f.get(field):
                qs = qs.filter(**{field: f[field]})
        if term := f.get("q"):
            qs = qs.filter(Q(party_name__icontains=term) | Q(number__icontains=term) | Q(source_code__icontains=term))
        return qs

    def _annotate_remaining(self, items):
        for item in items:
            paid = getattr(item, "paid_amount", ZERO) or ZERO
            item.remaining_amount = max(item.amount - paid, ZERO) if item.direction == OpeningBalancePayable.Direction.PAYABLE else ZERO
        return items

    @extend_schema(parameters=[OpeningPayableQuerySerializer], responses=OpeningPayableOutputSerializer(many=True))
    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        self._annotate_remaining(page)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def retrieve(self, request, pk=None):
        obj = self.get_object()
        self._annotate_remaining([obj])
        return Response({"data": self.get_serializer(obj).data}, headers={"ETag": etag_for_instance(obj)})

    @transaction.atomic
    @extend_schema(request=OpeningPayableCreateSerializer, responses={201: OpeningPayableOutputSerializer})
    def create(self, request):
        serializer = OpeningPayableCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        supplier, factory, party_name = _resolve_party(data.get("supplier_id"), data.get("factory_id"))
        agreed = settings.FINANCE_PAYABLE_CUT_OFF_DATE
        if agreed and data["cut_off_date"] != agreed:
            raise ValidationError({"cut_off_date": f"切账日须为 {agreed}。"})
        lock_party(data.get("supplier_id"), data.get("factory_id"))
        assert_opening_not_counted(data["cut_off_date"], **({"supplier": supplier} if supplier else {"factory": factory}))
        exists_filter = {"cut_off_date": data["cut_off_date"], "direction": data["direction"], "status": OpeningBalancePayable.Status.ACTIVE}
        if supplier:
            exists_filter["supplier"] = supplier
        else:
            exists_filter["factory"] = factory
        if OpeningBalancePayable.objects.filter(**exists_filter).exists():
            raise FinanceConflict("OPENING_ALREADY_EXISTS", "该往来单位在此切账日已有同方向有效期初记录。")
        obj = OpeningBalancePayable.objects.create(
            number=next_daily_business_number("OPENING_PAYABLE", data["cut_off_date"]),
            supplier=supplier,
            factory=factory,
            party_name=party_name,
            direction=data["direction"],
            cut_off_date=data["cut_off_date"],
            amount=data["amount"],
            source_code=data.get("source_code", ""),
            note=data.get("note", ""),
            recorded_by=request.employee,
            recorded_by_name=request.employee.display_name,
        )
        write_audit_log(
            object_type="OPENING_PAYABLE", object_id=obj.pk, action="CREATE",
            actor_employee=request.employee, request=request,
            context_type=obj.party_type, context_id=obj.factory_id or obj.supplier_id,
            after_data={"number": obj.number, "direction": obj.direction, "amount": str(obj.amount), "cut_off_date": obj.cut_off_date.isoformat()},
        )
        obj.paid_amount = ZERO
        self._annotate_remaining([obj])
        return Response({"data": self.get_serializer(obj).data}, status=201, headers={"ETag": etag_for_instance(obj)})

    @transaction.atomic
    @extend_schema(
        request=OpeningPayableVoidSerializer,
        responses=OpeningPayableOutputSerializer,
        parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
    )
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        obj = get_object_or_404(OpeningBalancePayable.objects.select_for_update(), pk=pk)
        require_matching_etag(request, obj)
        if obj.status == OpeningBalancePayable.Status.VOID:
            raise FinanceConflict("OPENING_VOID", "期初记录已作废。")
        if SupplierAllocation.objects.filter(
            opening_payable=obj, offset__status=ACTIVE_SETTLEMENT, offset__payment__status=ACTIVE_SETTLEMENT,
        ).exists():
            raise FinanceConflict("OPENING_HAS_ALLOCATIONS", "该期初记录已有有效抵账，请先更正对应抵账单。")
        if application_line_balances().filter(
            opening_payable=obj, occupied_amount__gt=0, application__withdrawn_at__isnull=True,
        ).exists():
            raise FinanceConflict("OPENING_HAS_APPLICATION", "该期初记录已在付款申请中，请先撤回对应申请。")
        serializer = OpeningPayableVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj.status = OpeningBalancePayable.Status.VOID
        obj.voided_at = timezone.now()
        obj.voided_by = request.employee
        obj.void_reason = serializer.validated_data["reason"]
        obj.save(update_fields=["status", "voided_at", "voided_by", "void_reason", "updated_at"])
        write_audit_log(
            object_type="OPENING_PAYABLE", object_id=obj.pk, action="VOID",
            actor_employee=request.employee, request=request,
            context_type=obj.party_type, context_id=obj.factory_id or obj.supplier_id,
            after_data={"number": obj.number, "void_reason": obj.void_reason},
        )
        obj.paid_amount = ZERO
        self._annotate_remaining([obj])
        return Response({"data": self.get_serializer(obj).data}, headers={"ETag": etag_for_instance(obj)})


class PayableAdjustmentQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=200, allow_blank=True)
    party_type = serializers.ChoiceField(choices=("SUPPLIER", "FACTORY"), required=False)
    supplier_id = serializers.UUIDField(required=False)
    factory_id = serializers.UUIDField(required=False)
    month = serializers.RegexField(r"^(?!0000)[0-9]{4}-(0[1-9]|1[0-2])$", required=False)
    status = serializers.ChoiceField(choices=PayableAdjustment.Status.values, required=False)


class PayableAdjustmentCreateSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField(required=False, allow_null=True)
    factory_id = serializers.UUIDField(required=False, allow_null=True)
    business_date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=22, decimal_places=2)
    reason_kind = serializers.ChoiceField(
        choices=PayableAdjustment.ReasonKind.values, default=PayableAdjustment.ReasonKind.DEDUCTION,
    )
    reason = serializers.CharField(max_length=500)

    def validate_amount(self, value):
        if value == 0:
            raise serializers.ValidationError("调账金额不能为零。")
        return value

    def validate(self, attrs):
        if bool(attrs.get("supplier_id")) == bool(attrs.get("factory_id")):
            raise serializers.ValidationError("请选择一家材料供应商或一家加工厂。")
        return attrs


class PayableAdjustmentOutputSerializer(serializers.ModelSerializer):
    party_type = serializers.CharField(read_only=True)
    reason_kind_display = serializers.CharField(source="get_reason_kind_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    etag = serializers.SerializerMethodField()

    def get_etag(self, obj) -> str:
        return etag_for_instance(obj)

    class Meta:
        model = PayableAdjustment
        fields = [
            "id", "number", "party_type", "supplier_id", "factory_id", "party_name",
            "business_date", "amount", "reason_kind", "reason_kind_display", "reason",
            "status", "status_display", "recorded_by_name", "created_at",
            "voided_at", "void_reason", "etag",
        ]


class PayableAdjustmentViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    serializer_class = PayableAdjustmentOutputSerializer
    pagination_class = StandardPageNumberPagination
    action_permission_map = {
        "list": "finance.view_purchasepayable",
        "retrieve": "finance.view_purchasepayable",
        "create": "finance.add_purchasepayable",
        "void": "finance.confirm_purchasepayable",
    }

    def get_queryset(self):
        qs = PayableAdjustment.objects.all()
        if self.action != "list" or getattr(self, "swagger_fake_view", False):
            return qs
        query = PayableAdjustmentQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        f = query.validated_data
        if f.get("party_type") == "SUPPLIER":
            qs = qs.filter(supplier_id__isnull=False)
        elif f.get("party_type") == "FACTORY":
            qs = qs.filter(factory_id__isnull=False)
        for field in ("supplier_id", "factory_id", "status"):
            if f.get(field):
                qs = qs.filter(**{field: f[field]})
        if month := f.get("month"):
            year, mon = int(month[:4]), int(month[5:7])
            qs = qs.filter(business_date__year=year, business_date__month=mon)
        if term := f.get("q"):
            qs = qs.filter(Q(party_name__icontains=term) | Q(number__icontains=term) | Q(reason__icontains=term))
        return qs

    @extend_schema(parameters=[PayableAdjustmentQuerySerializer], responses=PayableAdjustmentOutputSerializer(many=True))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, pk=None):
        obj = self.get_object()
        return Response({"data": self.get_serializer(obj).data}, headers={"ETag": etag_for_instance(obj)})

    @transaction.atomic
    @extend_schema(request=PayableAdjustmentCreateSerializer, responses={201: PayableAdjustmentOutputSerializer})
    def create(self, request):
        serializer = PayableAdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assert_after_cut_off(data["business_date"])
        supplier, factory, party_name = _resolve_party(data.get("supplier_id"), data.get("factory_id"))
        lock_party(data.get("supplier_id"), data.get("factory_id"))
        obj = PayableAdjustment.objects.create(
            number=next_daily_business_number("PAYABLE_ADJUSTMENT", data["business_date"]),
            supplier=supplier,
            factory=factory,
            party_name=party_name,
            business_date=data["business_date"],
            amount=data["amount"],
            reason_kind=data["reason_kind"],
            reason=data["reason"].strip(),
            recorded_by=request.employee,
            recorded_by_name=request.employee.display_name,
        )
        write_audit_log(
            object_type="PAYABLE_ADJUSTMENT", object_id=obj.pk, action="CREATE",
            actor_employee=request.employee, request=request,
            context_type=obj.party_type, context_id=obj.factory_id or obj.supplier_id,
            after_data={"number": obj.number, "amount": str(obj.amount), "reason_kind": obj.reason_kind, "reason": obj.reason},
        )
        return Response({"data": self.get_serializer(obj).data}, status=201, headers={"ETag": etag_for_instance(obj)})

    @transaction.atomic
    @extend_schema(
        request=OpeningPayableVoidSerializer,
        responses=PayableAdjustmentOutputSerializer,
        parameters=[OpenApiParameter("If-Match", str, OpenApiParameter.HEADER, required=True)],
    )
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        obj = get_object_or_404(PayableAdjustment.objects.select_for_update(), pk=pk)
        require_matching_etag(request, obj)
        if obj.status == PayableAdjustment.Status.VOID:
            raise FinanceConflict("ADJUSTMENT_VOID", "调账单已作废。")
        serializer = OpeningPayableVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj.status = PayableAdjustment.Status.VOID
        obj.voided_at = timezone.now()
        obj.voided_by = request.employee
        obj.void_reason = serializer.validated_data["reason"]
        obj.save(update_fields=["status", "voided_at", "voided_by", "void_reason", "updated_at"])
        write_audit_log(
            object_type="PAYABLE_ADJUSTMENT", object_id=obj.pk, action="VOID",
            actor_employee=request.employee, request=request,
            context_type=obj.party_type, context_id=obj.factory_id or obj.supplier_id,
            after_data={"number": obj.number, "void_reason": obj.void_reason},
        )
        return Response({"data": self.get_serializer(obj).data}, headers={"ETag": etag_for_instance(obj)})
