from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.fields import CalendarMonthField
from apps.inventory.models import MaterialInboundStatus, PURCHASE_RECEIVING_SECTION_NAMES
from apps.inventory.pipe_receipt_basis import is_root_receipt
from apps.inventory.purchase_receiving_sections import OTHER_SECTION, RECEIVING_SELECTIONS
from apps.procurement.models import PurchaseOrderLine
from .payable_cut_off import covered_by_opening, cut_off_date, package_complete_by
from .payment_status_helper import PAYMENT_STATUS_CHOICES, compute_payment_status
from .purchase_payable_models import PurchasePayable, PurchasePayableLine, PurchasePayableStatus, PurchaseSettlementBasis
from .purchase_payable_packages import NEEDS_REVIEW, legacy_package_line, package_purchase_line, payable_status_display, snapshot_color
from .purchase_payable_quantities import receipt_quantity, receipt_unit
from .purchase_payable_services import line_amount, settlement_selection


def opening_cut_off(context):
    if "opening_cut_off" not in context:
        context["opening_cut_off"] = cut_off_date()
    return context["opening_cut_off"]


PURCHASE_PAYABLE_SECTIONS = {**PURCHASE_RECEIVING_SECTION_NAMES, OTHER_SECTION: RECEIVING_SELECTIONS[OTHER_SECTION]}


class PurchasePayableQuerySerializer(serializers.Serializer):
    q = serializers.CharField(max_length=200, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=PAYMENT_STATUS_CHOICES, required=False)
    supplier_id = serializers.UUIDField(required=False)
    inbound_date_from = serializers.DateField(required=False)
    inbound_date_to = serializers.DateField(required=False)
    inbound_id = serializers.UUIDField(required=False)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)

    def validate(self, attrs):
        start = attrs.get("inbound_date_from")
        end = attrs.get("inbound_date_to")
        if start and end and start > end:
            raise serializers.ValidationError({"inbound_date_to": "入库日期范围的结束日期不能早于开始日期。"})
        return attrs


class PurchasePayableLineQuerySerializer(PurchasePayableQuerySerializer):
    status = serializers.ChoiceField(choices=[*PAYMENT_STATUS_CHOICES, ("WAITING_REVIEW", "待核对")], required=False)
    payable_id = serializers.UUIDField(required=False)
    material_section = serializers.ChoiceField(choices=PURCHASE_PAYABLE_SECTIONS, required=False)


class PurchasePayablePriceLineSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    line_id = serializers.UUIDField(required=False)
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0"))
    price_unit = serializers.CharField(max_length=50, required=False, allow_blank=True)
    price_unit_text = serializers.CharField(max_length=50, required=False, allow_blank=True)
    price_source = serializers.CharField(max_length=100, required=False, allow_blank=True)
    price_confirmation_remark = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    price_remark = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    tax_mode = serializers.CharField(max_length=50, required=False, allow_null=True, allow_blank=True)
    freight_mode = serializers.CharField(max_length=50, required=False, allow_null=True, allow_blank=True)
    settlement_basis = serializers.ChoiceField(
        choices=[PurchaseSettlementBasis.ORDER, PurchaseSettlementBasis.ACCEPTED, PurchaseSettlementBasis.AGREED],
        required=False, allow_null=True,
    )
    selection_quantity = serializers.DecimalField(
        max_digits=18, decimal_places=4, min_value=Decimal("0"), required=False, allow_null=True,
    )

    def validate(self, attrs):
        if bool(attrs.get("settlement_basis")) != (attrs.get("selection_quantity") is not None):
            raise serializers.ValidationError({"selection_quantity": "请同时提供结算依据和本次结算数量。"})
        return attrs


class PurchasePayablePricingSerializer(serializers.Serializer):
    lines = PurchasePayablePriceLineSerializer(many=True)
    tax_mode = serializers.CharField(max_length=50, required=False, allow_null=True, allow_blank=True)
    freight_mode = serializers.CharField(max_length=50, required=False, allow_null=True, allow_blank=True)
    short_delivery_reference = serializers.CharField(max_length=500, required=False, allow_blank=True)
    sync_packages = serializers.BooleanField(required=False)
    package_anchor_id = serializers.UUIDField(required=False)
    confirm = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        if bool(attrs.get("sync_packages")) == bool(attrs["lines"]):
            raise serializers.ValidationError({"lines": "请选择归并历史套餐，或提供核价明细。"})
        if attrs.get("package_anchor_id") and len(attrs["lines"]) != 1:
            raise serializers.ValidationError({"lines": "一套只接受一条核定套价。"})
        return attrs

    def validate_lines(self, lines):
        for item in lines:
            if not item.get("id") and not item.get("line_id"):
                raise serializers.ValidationError("每条价格明细必须提供 id。")
            if item.get("id") and item.get("line_id") and item["id"] != item["line_id"]:
                raise serializers.ValidationError("同一明细的 id 与 line_id 不能不一致。")
            if not (item.get("price_unit") or item.get("price_unit_text")):
                raise serializers.ValidationError("每条价格明细必须提供计价单位。")
        line_ids = [item.get("id") or item.get("line_id") for item in lines]
        if len(line_ids) != len(set(line_ids)):
            raise serializers.ValidationError("同一应付明细不能重复提交。")
        return lines


class PurchasePayableVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, allow_blank=False)


class PurchaseQuantityReviewSerializer(serializers.Serializer):
    order_quantity = serializers.CharField(allow_null=True)
    expected_quantity = serializers.CharField(allow_null=True)
    received_quantity = serializers.CharField(allow_null=True)
    return_quantity = serializers.CharField(allow_null=True)
    accepted_quantity = serializers.CharField(allow_null=True)
    accepted_option = serializers.CharField(allow_null=True)
    previously_settled_quantity = serializers.CharField(allow_null=True)
    order_limit = serializers.CharField(allow_null=True)
    difference_quantity = serializers.CharField(allow_null=True)
    selection_quantity = serializers.CharField(allow_null=True)
    settlement_basis = serializers.CharField(allow_blank=True)
    receipt_unit = serializers.CharField(allow_blank=True)
    by_roots = serializers.BooleanField()
    multiple_batches = serializers.BooleanField()
    quantity_known = serializers.BooleanField()
    selection_required = serializers.BooleanField()


class PurchasePayableReceiptSourceSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    zone = serializers.CharField()
    location = serializers.CharField(allow_blank=True)
    received_quantity = serializers.CharField(allow_null=True)
    return_quantity = serializers.CharField(allow_null=True)
    accepted_quantity = serializers.CharField(allow_null=True)
    unit = serializers.CharField(allow_blank=True)


class PackageReceiptBatchSerializer(serializers.Serializer):
    inbound_id = serializers.UUIDField()
    inbound_number = serializers.CharField()
    inbound_date = serializers.DateField()
    received_quantity = serializers.CharField(allow_null=True)
    return_quantity = serializers.CharField(allow_null=True)
    accepted_quantity = serializers.CharField(allow_null=True)
    unit = serializers.CharField(allow_blank=True)


class PackageComponentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField(allow_blank=True)
    specification = serializers.CharField(allow_blank=True)
    color = serializers.CharField(allow_blank=True)
    unit = serializers.CharField(allow_blank=True)
    order_quantity = serializers.CharField(allow_null=True)
    received_quantity = serializers.CharField(allow_null=True)
    return_quantity = serializers.CharField(allow_null=True)
    accepted_quantity = serializers.CharField(allow_null=True)
    missing_quantity = serializers.CharField(allow_null=True)
    batches = PackageReceiptBatchSerializer(many=True)


class PackageCompletionSerializer(serializers.Serializer):
    order_number = serializers.CharField()
    confirmed_by = serializers.CharField()
    confirmed_at = serializers.DateTimeField()
    remark = serializers.CharField(allow_blank=True)


class PurchasePayablePackageSerializer(serializers.Serializer):
    state = serializers.CharField()
    whole_order = serializers.BooleanField(default=False)
    order_quantity = serializers.CharField(allow_null=True)
    reference_unit_price = serializers.CharField(allow_null=True)
    completed_receipt_date = serializers.DateField(allow_null=True)
    settlement_month = serializers.CharField(allow_null=True)
    can_close_short = serializers.BooleanField()
    full_order_received = serializers.BooleanField()
    short_delivery_reference = serializers.CharField(allow_blank=True)
    purchase_completion = PackageCompletionSerializer(allow_null=True)
    historical_payable = serializers.BooleanField(default=False)
    components = PackageComponentSerializer(many=True)


def review_for_line(context, line):
    return context.get("quantity_reviews", {}).get(line.pk)


def current_settlement_quantity(context, line):
    if line.payable.status in {PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM}:
        review = review_for_line(context, line)
        if review:
            _, chosen = settlement_selection(line, review)
            return review.charge_quantity(line.purchase_order_line, chosen)
    return line.settlement_quantity if line.quantity_snapshot else line.accepted_quantity


class PurchasePayableLineSerializer(serializers.ModelSerializer):
    settlement_quantity = serializers.SerializerMethodField()
    quantity_review = serializers.SerializerMethodField()
    receipt_sources = serializers.SerializerMethodField()
    production_task_number = serializers.SerializerMethodField()
    color = serializers.SerializerMethodField()
    package = serializers.SerializerMethodField()
    legacy_package = serializers.SerializerMethodField()
    line_id = serializers.UUIDField(source="id", read_only=True)
    id = serializers.UUIDField(read_only=True)
    inbound_line_id = serializers.UUIDField(source="material_inbound_line_id", read_only=True, allow_null=True)
    material_inbound_line_id = serializers.UUIDField(read_only=True, allow_null=True)
    purchase_order_line_id = serializers.UUIDField(read_only=True)
    purchase_order_number = serializers.CharField(source="payable.purchase_order_number_snapshot", read_only=True)
    inbound_number = serializers.CharField(source="payable.inbound_number_snapshot", read_only=True)
    supplier_number = serializers.CharField(source="payable.supplier_number_snapshot", read_only=True)
    supplier_name = serializers.CharField(source="payable.supplier_name_snapshot", read_only=True)
    material = serializers.CharField(source="material_snapshot", read_only=True)
    specification = serializers.CharField(source="specification_snapshot", read_only=True)
    part_name = serializers.CharField(source="part_name_snapshot", read_only=True)
    material_attributes = serializers.JSONField(source="material_attributes_snapshot", read_only=True)
    accepted_unit = serializers.CharField(source="source_unit_text_snapshot", read_only=True)
    received_quantity = serializers.DecimalField(source="material_inbound_line.received_quantity", max_digits=18, decimal_places=4, read_only=True, allow_null=True)
    return_quantity = serializers.DecimalField(source="material_inbound_line.return_quantity", max_digits=18, decimal_places=4, read_only=True, allow_null=True)
    received_weight_kg = serializers.DecimalField(source="material_inbound_line.received_weight_kg", max_digits=22, decimal_places=4, read_only=True, allow_null=True)
    return_weight_kg = serializers.DecimalField(source="material_inbound_line.return_weight_kg", max_digits=22, decimal_places=4, read_only=True, allow_null=True)
    accepted_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, read_only=True)
    accepted_weight_kg = serializers.DecimalField(max_digits=22, decimal_places=4, read_only=True)
    accepted_bar_count = serializers.IntegerField(read_only=True)
    receipt_bar_counts = serializers.SerializerMethodField()
    reference_unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, read_only=True)
    reference_amount = serializers.DecimalField(max_digits=22, decimal_places=4, read_only=True)
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, allow_null=True, read_only=True)
    price_unit = serializers.CharField(source="price_unit_text", allow_blank=True, read_only=True)
    currency_code = serializers.CharField(source="currency_code_snapshot", allow_null=True, read_only=True)
    price_confirmation_remark = serializers.CharField(source="price_remark", read_only=True)
    price_confirmed_by = serializers.SerializerMethodField()
    blocked_reason = serializers.SerializerMethodField()
    amount = serializers.SerializerMethodField()

    class Meta:
        model = PurchasePayableLine
        fields = (
            "line_id", "material_inbound_line_id", "purchase_order_line_id",
            "id", "inbound_line_id", "purchase_order_number", "inbound_number", "supplier_number", "supplier_name",
            "material_snapshot", "specification_snapshot", "part_name_snapshot",
            "material_attributes_snapshot", "source_unit_text_snapshot",
            "material", "specification", "part_name", "material_attributes", "accepted_unit",
            "received_quantity", "return_quantity", "received_weight_kg", "return_weight_kg",
            "accepted_quantity", "accepted_weight_kg", "accepted_bar_count", "settlement_quantity", "receipt_bar_counts",
            "production_task_number", "color", "quantity_review", "receipt_sources", "package", "legacy_package",
            "reference_unit_price", "reference_amount", "unit_price", "price_unit_text", "price_unit",
            "currency_code_snapshot", "currency_code", "price_source", "price_confirmed_by_name",
            "price_confirmed_at", "price_remark", "price_confirmation_remark", "price_confirmed_by",
            "tax_mode", "freight_mode", "blocked_reason", "amount",
        )

    def get_settlement_quantity(self, obj) -> str | None:
        quantity = current_settlement_quantity(self.context, obj)
        return str(quantity) if quantity is not None else None

    @extend_schema_field(PurchaseQuantityReviewSerializer(allow_null=True))
    def get_quantity_review(self, obj):
        if obj.payable.set_anchor_line_id:
            return PurchaseQuantityReviewSerializer({**obj.quantity_snapshot, "settlement_basis": obj.settlement_basis}).data
        review = review_for_line(self.context, obj)
        if obj.payable.status in {PurchasePayableStatus.WAITING_PAYMENT, PurchasePayableStatus.VOID}:
            if obj.quantity_snapshot:
                values = obj.quantity_snapshot
                basis = obj.settlement_basis
            elif review:
                values = {**review.values, "selection_quantity": (
                    obj.accepted_bar_count if review.values["by_roots"] else obj.accepted_quantity
                )}
                basis = ""
            else:
                return None
        elif review:
            basis, chosen = settlement_selection(obj, review)
            values = {**review.values, "selection_quantity": chosen}
        else:
            return None
        return PurchaseQuantityReviewSerializer({**values, "settlement_basis": basis}).data

    @extend_schema_field(PurchasePayablePackageSerializer(allow_null=True))
    def get_package(self, obj):
        if not obj.payable.set_anchor_line_id:
            return None
        snapshot = obj.payable.set_snapshot
        if not self.context.get("include_receipt_sources"):
            snapshot = {**snapshot, "components": []}
        return PurchasePayablePackageSerializer(snapshot).data

    def get_legacy_package(self, obj) -> bool:
        return legacy_package_line(obj)

    @extend_schema_field(PurchasePayableReceiptSourceSerializer(many=True))
    def get_receipt_sources(self, obj):
        if not self.context.get("include_receipt_sources") or not obj.material_inbound_line_id:
            return []
        review = review_for_line(self.context, obj)
        sources = review.batch.sources if review else [obj.material_inbound_line]
        return PurchasePayableReceiptSourceSerializer([{
            "id": source.pk, "zone": source.zone.zone_name,
            "location": source.location.location_number if source.location_id else "",
            "received_quantity": receipt_quantity(source, "received"),
            "return_quantity": receipt_quantity(source, "return"),
            "accepted_quantity": receipt_quantity(source, "accepted")
            if obj.payable.material_inbound.status == MaterialInboundStatus.CONFIRMED else None,
            "unit": receipt_unit(source),
        } for source in sources], many=True).data

    def get_production_task_number(self, obj) -> str:
        order = obj.payable.material_inbound.purchase_order
        source_task = obj.material_inbound_line.production_task_number_snapshot if obj.material_inbound_line_id else ""
        return source_task or (
            order.production_task_number_snapshot if order else ""
        )

    def get_color(self, obj) -> str:
        selection = obj.material_inbound_line.material_selection_snapshot if obj.material_inbound_line_id else {}
        return snapshot_color(obj.material_attributes_snapshot, selection)

    def get_amount(self, obj) -> str | None:
        amount = obj.amount
        if obj.payable.status in {PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM}:
            if review_for_line(self.context, obj) and obj.accepted_quantity > 0:
                quantity = current_settlement_quantity(self.context, obj)
                amount = line_amount(quantity, obj.unit_price) if quantity is not None and obj.unit_price is not None else None
        return str(amount) if amount is not None else None

    def get_receipt_bar_counts(self, obj) -> dict[str, int] | None:
        line = obj.material_inbound_line
        if line and is_root_receipt(line):
            review = review_for_line(self.context, obj)
            if review:
                received, returned = (review.values[key] for key in ("received_quantity", "return_quantity"))
                return {"received": int(received), "returned": int(returned)} if received is not None and returned is not None else None
            return {"received": line.received_bar_count, "returned": line.return_bar_count}
        return None

    def get_price_confirmed_by(self, obj) -> dict[str, str] | None:
        if not obj.price_confirmed_by_name:
            return None
        return {"name": obj.price_confirmed_by_name}

    def get_blocked_reason(self, obj) -> str | None:
        if obj.accepted_quantity == 0:
            return None
        if obj.unit_price is None:
            return "待确认价格。"
        return None


class PurchasePayableSerializer(serializers.ModelSerializer):
    supplier = serializers.SerializerMethodField()
    lines = PurchasePayableLineSerializer(many=True, read_only=True)
    supplier_number = serializers.CharField(source="supplier_number_snapshot", read_only=True)
    supplier_name = serializers.CharField(source="supplier_name_snapshot", read_only=True)
    purchase_order_id = serializers.UUIDField(source="material_inbound.purchase_order_id", read_only=True, allow_null=True)
    purchase_order_number = serializers.CharField(source="purchase_order_number_snapshot", read_only=True)
    inbound_id = serializers.UUIDField(source="material_inbound_id", read_only=True)
    inbound_number = serializers.CharField(source="inbound_number_snapshot", read_only=True)
    inbound_date = serializers.DateField(source="material_inbound.inbound_date", read_only=True)
    payment_term_id = serializers.UUIDField(read_only=True, allow_null=True)
    due_month = CalendarMonthField(read_only=True, allow_null=True)
    currency_code = serializers.CharField(source="currency_code_snapshot", read_only=True)
    amount = serializers.SerializerMethodField()
    paid_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal("0.00"))
    remaining_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal("0.00"))
    payment_status = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    confirmed_by = serializers.SerializerMethodField()
    price_complete = serializers.SerializerMethodField()
    blocked_reason = serializers.SerializerMethodField()
    etag = serializers.SerializerMethodField()
    can_price = serializers.SerializerMethodField()
    can_confirm = serializers.SerializerMethodField()
    can_void = serializers.SerializerMethodField()
    can_sync_packages = serializers.SerializerMethodField()

    class Meta:
        model = PurchasePayable
        fields = (
            "id", "number", "material_inbound_id", "supplier", "supplier_number_snapshot",
            "supplier_name_snapshot", "purchase_order_number_snapshot", "inbound_number_snapshot",
            "currency_code_snapshot", "currency_name_snapshot", "status", "payment_status", "status_display",
            "amount", "paid_amount", "remaining_amount",
            "supplier_number", "supplier_name", "purchase_order_id", "purchase_order_number", "inbound_id",
            "inbound_number", "inbound_date", "currency_code", "price_complete", "blocked_reason",
            "payment_term_id", "payment_term_months", "due_month",
            "tax_mode", "freight_mode",
            "confirmed_by_employee_id", "confirmed_at", "voided_by_employee_id", "voided_at",
            "confirmed_by", "void_reason", "created_at", "updated_at", "etag", "can_price", "can_confirm",
            "can_void", "can_sync_packages", "lines",
        )

    def get_payment_status(self, obj) -> str:
        if hasattr(obj, "payment_status"):
            return obj.payment_status
        return compute_payment_status(obj.status, obj.amount, getattr(obj, "paid_amount", Decimal("0.00")))

    def get_supplier(self, obj) -> dict[str, str] | None:
        return {"id": str(obj.supplier_id), "number": obj.supplier_number_snapshot,
                "name": obj.supplier_name_snapshot} if obj.supplier_id else None

    def get_status_display(self, obj) -> str:
        return payable_status_display(obj)

    def get_etag(self, obj) -> str:
        return etag_for_instance(obj)

    def get_can_price(self, obj) -> bool:
        return (obj.status in {PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM}
                and not covered_by_opening(obj, opening_cut_off(self.context))
                and obj.set_snapshot.get("state") != NEEDS_REVIEW
                and not self.get_can_sync_packages(obj))

    def get_can_sync_packages(self, obj) -> bool:
        return (not obj.set_anchor_line_id
                and obj.status in {PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM}
                and any(package_purchase_line(row.purchase_order_line) for row in obj.lines.all()))

    def get_can_confirm(self, obj) -> bool:
        return (obj.status == PurchasePayableStatus.WAITING_FINANCE_CONFIRM
                and not covered_by_opening(obj, opening_cut_off(self.context))
                and obj.material_inbound.status == MaterialInboundStatus.CONFIRMED
                and not self.get_can_sync_packages(obj)
                and (not obj.set_anchor_line_id or bool(obj.set_snapshot["completed_receipt_date"]))
                and self.get_price_complete(obj))

    def get_can_void(self, obj) -> bool:
        return obj.status in {PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM}

    def get_confirmed_by(self, obj) -> dict[str, str] | None:
        employee = getattr(obj, "confirmed_by_employee", None)
        if employee is None:
            return None
        return {"id": str(employee.pk), "code": employee.employee_code, "name": employee.display_name}

    def get_price_complete(self, obj) -> bool:
        return self.get_amount(obj) is not None and obj.status != PurchasePayableStatus.VOID

    def get_amount(self, obj) -> str | None:
        if obj.set_anchor_line_id or obj.status in {PurchasePayableStatus.WAITING_PAYMENT, PurchasePayableStatus.VOID}:
            return str(obj.amount) if obj.amount is not None else None
        line_serializer = PurchasePayableLineSerializer(context=self.context)
        amounts = [line_serializer.get_amount(line) for line in obj.lines.all() if line.accepted_quantity > 0]
        if not amounts or None in amounts:
            return None
        return str(sum(Decimal(amount) for amount in amounts))

    def get_blocked_reason(self, obj) -> str | None:
        cut_off = opening_cut_off(self.context)
        if covered_by_opening(obj, cut_off) and not self.get_can_sync_packages(obj):
            return f"切账日（{cut_off}）及以前收货，货款已计入期初余额"
        if obj.set_anchor_line_id and obj.status == PurchasePayableStatus.WAITING_PRICE:
            return None
        if self.get_can_price(obj) and obj.material_inbound.status == MaterialInboundStatus.PENDING_QUALITY:
            return "本批入库仍待质检"
        if obj.status == PurchasePayableStatus.WAITING_PRICE:
            if any((review := review_for_line(self.context, line)) and not review.values["quantity_known"]
                   for line in obj.lines.all() if line.accepted_quantity > 0):
                return "本批原应收量待核实"
        return None


class PurchasePayableResponseSerializer(serializers.Serializer):
    data = PurchasePayableSerializer()
    source_etag = serializers.CharField(required=False)


class PurchasePayablePageMetaSerializer(serializers.Serializer):
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    total = serializers.IntegerField()
    total_pages = serializers.IntegerField()


class PurchasePayablePageSerializer(serializers.Serializer):
    data = PurchasePayableSerializer(many=True)
    meta = PurchasePayablePageMetaSerializer()


class PayablePurchaseMaterialSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseOrderLine
        fields = (
            "part_name_snapshot", "material_snapshot", "specification_snapshot", "section_type_snapshot",
            "section_title_snapshot", "category_snapshot", "material_attributes_snapshot", "material_selection_snapshot",
        )


class PayableListPackageComponentSerializer(PackageComponentSerializer):
    purchase_material = PayablePurchaseMaterialSerializer(allow_null=True)


class LegacyPackagePricingSerializer(serializers.Serializer):
    state = serializers.CharField()
    has_difference = serializers.BooleanField()
    can_close_short = serializers.BooleanField()


class PurchasePayablePackageSummarySerializer(serializers.Serializer):
    name = serializers.CharField()
    whole_order = serializers.BooleanField(default=False)
    anchor_component_id = serializers.UUIDField()
    order_quantity = serializers.CharField(allow_null=True)
    reference_unit_price = serializers.CharField(allow_null=True)
    reference_amount = serializers.DecimalField(max_digits=22, decimal_places=2, allow_null=True)
    components = PayableListPackageComponentSerializer(many=True)
    full_components = PayableListPackageComponentSerializer(many=True, required=False)
    legacy_pricing = LegacyPackagePricingSerializer(required=False)


class PurchasePayableListLineSerializer(PurchasePayableLineSerializer):
    payable_id = serializers.UUIDField(read_only=True)
    payable_number = serializers.CharField(source="payable.number", read_only=True)
    supplier_id = serializers.UUIDField(source="payable.supplier_id", read_only=True, allow_null=True)
    inbound_date = serializers.DateField(source="payable.material_inbound.inbound_date", read_only=True)
    status = serializers.CharField(source="payable.status", read_only=True)
    payment_status = serializers.SerializerMethodField()
    paid_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal("0.00"))
    remaining_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal("0.00"))
    status_display = serializers.SerializerMethodField()
    covered_by_opening = serializers.SerializerMethodField()
    package_summary = serializers.SerializerMethodField()
    purchase_material = PayablePurchaseMaterialSerializer(source="purchase_order_line", read_only=True)

    class Meta(PurchasePayableLineSerializer.Meta):
        fields = PurchasePayableLineSerializer.Meta.fields + (
            "payable_id", "payable_number", "supplier_id", "inbound_date", "status", "payment_status",
            "paid_amount", "remaining_amount", "status_display", "covered_by_opening", "package_summary", "purchase_material",
        )

    def get_covered_by_opening(self, obj) -> bool:
        cut_off = opening_cut_off(self.context)
        if not covered_by_opening(obj.payable, cut_off):
            return False
        return not legacy_package_line(obj) or package_complete_by(
            self.context["legacy_packages"].get(obj.purchase_order_line_id), cut_off)

    def get_payment_status(self, obj) -> str:
        if hasattr(obj, "payment_status"):
            return obj.payment_status
        return compute_payment_status(obj.payable.status, obj.payable.amount, getattr(obj, "paid_amount", Decimal("0.00")))

    @extend_schema_field(PurchasePayablePackageSummarySerializer(allow_null=True))
    def get_package_summary(self, obj):
        legacy_pricing = None
        if obj.payable.set_anchor_line_id:
            data = obj.payable.set_snapshot
            name = obj.part_name_snapshot
            anchor_id = obj.payable.set_anchor_line_id
            amount = obj.reference_amount
        elif legacy_package_line(obj):
            package = self.context["legacy_packages"].get(obj.purchase_order_line_id)
            data = package.data if package else {}
            anchor = package.anchor if package else obj.purchase_order_line
            name = f"{anchor.part_name_snapshot or anchor.material_snapshot}套餐"
            anchor_id = anchor.pk
            amount = None
            if data.get("state") not in (None, NEEDS_REVIEW):
                amount = line_amount(data["order_quantity"], data["reference_unit_price"])
            else:
                data = {**data, "order_quantity": None, "reference_unit_price": None}
            if package:
                protected = not self.context["confirmed_package_members"].isdisjoint(package.member_ids)
                legacy_pricing = {
                    "state": NEEDS_REVIEW if protected else data["state"],
                    "has_difference": data["has_difference"],
                    "can_close_short": data["can_close_short"] and not protected,
                }
        else:
            return None
        materials = self.context["package_component_materials"]
        section_ids = self.context.get("section_component_ids")
        components = [{**component, "purchase_material": materials.get(component["id"])}
                      for component in data.get("components", [])]
        summary = {
            "name": name,
            "whole_order": bool(data.get("whole_order")),
            "anchor_component_id": anchor_id,
            "order_quantity": data.get("order_quantity"),
            "reference_unit_price": data.get("reference_unit_price"),
            "reference_amount": amount,
            "components": components if section_ids is None else [component for component in components if component["id"] in section_ids],
        }
        if section_ids is not None:
            summary["full_components"] = components
        if legacy_pricing is not None:
            summary["legacy_pricing"] = legacy_pricing
        return PurchasePayablePackageSummarySerializer(summary).data

    def get_status_display(self, obj) -> str:
        if legacy_package_line(obj):
            package = self.context["legacy_packages"].get(obj.purchase_order_line_id)
            return "待归并" if package and package.data["state"] != NEEDS_REVIEW else "待核实"
        return payable_status_display(obj.payable)


class PurchasePayableLinePageSerializer(serializers.Serializer):
    data = PurchasePayableListLineSerializer(many=True)
    meta = PurchasePayablePageMetaSerializer()
    status_counts = serializers.DictField(child=serializers.IntegerField(min_value=0))


class PurchasePayableSupplierSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    number = serializers.CharField()


class PurchasePayableSectionSerializer(serializers.Serializer):
    key = serializers.ChoiceField(choices=PURCHASE_PAYABLE_SECTIONS)
    label = serializers.CharField()


class PurchasePayableFilterOptionsSerializer(serializers.Serializer):
    suppliers = PurchasePayableSupplierSerializer(many=True)
    material_sections = PurchasePayableSectionSerializer(many=True)


class PurchasePayableFilterOptionsResponseSerializer(serializers.Serializer):
    data = PurchasePayableFilterOptionsSerializer()
