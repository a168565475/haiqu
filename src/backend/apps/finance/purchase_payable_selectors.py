from django.db.models import Case, Count, Exists, F, OuterRef, Prefetch, Q, Subquery, TextField, Value, When, Window
from django.db.models.fields.json import DataContains, KeyTextTransform, KeyTransform
from django.db.models.functions import Cast, JSONArray, JSONObject, NullIf, RowNumber

from apps.inventory.purchase_receiving_sections import with_receiving_section
from apps.procurement.models import PurchaseOrderLine
from .payment_status_helper import PAYMENT_STATUS_VALUES, annotate_payable_payment_progress
from .purchase_payable_models import PurchasePayable, PurchasePayableLine, PurchasePayableStatus


def pricing_lines():
    earlier = PurchasePayableLine.objects.filter(
        payable_id=OuterRef("payable_id"), purchase_order_line_id=OuterRef("purchase_order_line_id"),
        id__lt=OuterRef("id"), batch_detail=False,
    )
    return PurchasePayableLine.objects.filter(batch_detail=False).filter(
        Q(payable__status__in=[PurchasePayableStatus.WAITING_PAYMENT, PurchasePayableStatus.VOID])
        | Q(purchase_order_line__calculation_snapshot__has_key="set_pricing")
        | Q(purchase_order_line__calculation_snapshot__has_key="set_pricing_review")
        | ~Exists(earlier)
    )


def purchase_payables(filters=None, *, detail=False):
    filters = filters or {}
    queryset = annotate_payable_payment_progress(
        PurchasePayable.objects.select_related(
            "supplier", "material_inbound__purchase_order", "confirmed_by_employee", "voided_by_employee",
        ).prefetch_related(
            Prefetch(
                "lines",
                queryset=pricing_lines().select_related("material_inbound_line", "purchase_order_line"),
            ),
        ),
        fk_field="payable_id",
    )
    if filters.get("q"):
        term = filters["q"]
        queryset = queryset.filter(
            Q(number__icontains=term)
            | Q(supplier_number_snapshot__icontains=term)
            | Q(supplier_name_snapshot__icontains=term)
            | Q(purchase_order_number_snapshot__icontains=term)
            | Q(inbound_number_snapshot__icontains=term)
            | Q(set_snapshot__components__icontains=term)
            | Q(material_inbound__purchase_order__production_task_number_snapshot__icontains=term)
        )
    if filters.get("status"):
        req_status = filters["status"]
        if req_status in ("WAITING_PAYMENT", "PARTIALLY_PAID", "PAID"):
            queryset = queryset.filter(payment_status=req_status)
        else:
            queryset = queryset.filter(status=req_status)
    if filters.get("supplier_id"):
        queryset = queryset.filter(supplier_id=filters["supplier_id"])
    if filters.get("inbound_id"):
        inbound_id = filters["inbound_id"]
        queryset = queryset.filter(
            Q(material_inbound_id=inbound_id)
            | Q(set_snapshot__components__contains=[{"batches": [{"inbound_id": str(inbound_id)}]}])
        )
    if filters.get("inbound_date_from"):
        queryset = queryset.filter(material_inbound__inbound_date__gte=filters["inbound_date_from"])
    if filters.get("inbound_date_to"):
        queryset = queryset.filter(material_inbound__inbound_date__lte=filters["inbound_date_to"])
    return queryset.order_by("-created_at", "-id")


def payable_detail(payable_id):
    return purchase_payables({"id": payable_id}, detail=True).filter(pk=payable_id).first()


def _purchase_section_lines(section):
    return with_receiving_section(PurchaseOrderLine.objects.all()).filter(receiving_section=section)


def _filter_payable_section(queryset, section):
    matching = _purchase_section_lines(section)
    same_order = matching.filter(purchase_order_id=OuterRef("purchase_order_line__purchase_order_id"))
    legacy_members = same_order.alias(
        set_anchor=KeyTextTransform("anchor_id", KeyTransform("set_pricing", "calculation_snapshot")),
    ).filter(supplier_id=OuterRef("payable__supplier_id"), set_anchor=OuterRef("list_package_anchor"))
    package_members = same_order.filter(DataContains(
        KeyTransform("components", OuterRef("payable__set_snapshot")),
        JSONArray(JSONObject(id=Cast("pk", TextField()))),
    ))
    return queryset.filter(
        (Q(payable__set_anchor_line__isnull=True)
         & (Q(purchase_order_line_id__in=matching.values("pk")) | Exists(legacy_members)))
        | (Q(payable__set_anchor_line__isnull=False) & Exists(package_members)),
    )


def purchase_payable_lines(filters):
    payable_filters = {key: value for key, value in filters.items() if key != "q"}
    pending_review = payable_filters.get("status") == "WAITING_REVIEW"
    if pending_review:
        payable_filters.pop("status")
    queryset = annotate_payable_payment_progress(
        pricing_lines().select_related(
            "payable__material_inbound__purchase_order__completed_by_employee", "material_inbound_line", "purchase_order_line",
        ).filter(payable__in=purchase_payables(payable_filters)),
        fk_field="payable_id",
        amount_field="payable__amount",
        status_field="payable__status",
        outer_ref="payable_id",
    )
    if pending_review:
        queryset = queryset.filter(payable__status__in=[PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM])
    if payable_id := filters.get("payable_id"):
        queryset = queryset.filter(payable_id=payable_id)
    queryset = queryset.alias(list_package_anchor=Case(When(
        payable__set_anchor_line__isnull=True,
        payable__status__in=[PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM],
        then=NullIf(KeyTextTransform("anchor_id", KeyTransform("set_pricing", "purchase_order_line__calculation_snapshot")),
                    Value("", output_field=TextField())),
    )))
    if section := filters.get("material_section"):
        queryset = _filter_payable_section(queryset, section)
    if filters.get("q"):
        term = filters["q"]
        package_member = PurchaseOrderLine.objects.alias(
            set_anchor=KeyTextTransform("anchor_id", KeyTransform("set_pricing", "calculation_snapshot")),
        ).filter(
            purchase_order_id=OuterRef("purchase_order_line__purchase_order_id"),
            supplier_id=OuterRef("payable__supplier_id"), set_anchor=OuterRef("list_package_anchor"),
        ).filter(Q(part_name_snapshot__icontains=term) | Q(material_snapshot__icontains=term)
                 | Q(specification_snapshot__icontains=term))
        queryset = queryset.filter(
            Q(material_snapshot__icontains=term)
            | Q(part_name_snapshot__icontains=term)
            | Q(specification_snapshot__icontains=term)
            | Q(payable__number__icontains=term)
            | Q(payable__supplier_number_snapshot__icontains=term)
            | Q(payable__supplier_name_snapshot__icontains=term)
            | Q(payable__purchase_order_number_snapshot__icontains=term)
            | Q(payable__inbound_number_snapshot__icontains=term)
            | Q(material_inbound_line__production_task_number_snapshot__icontains=term)
            | Q(payable__material_inbound__purchase_order__production_task_number_snapshot__icontains=term)
            | Q(payable__set_snapshot__components__icontains=term)
            | Exists(package_member)
        )
    # Group legacy parts before pagination. An ordinary or already confirmed line keeps its own row.
    ordering = ["-payable__material_inbound__inbound_date", "-payable__created_at", "payable_id", "id"]
    return queryset.alias(package_row=Window(
        expression=RowNumber(),
        partition_by=[F("purchase_order_line__purchase_order_id"), F("payable__supplier_id"), F("list_package_anchor"),
                      Case(When(list_package_anchor__isnull=True, then=F("pk")))],
        order_by=ordering,
    )).filter(package_row=1).order_by(*ordering)


def purchase_payable_status_counts(filters):
    lines = purchase_payable_lines({key: value for key, value in filters.items() if key != "status"})
    counts = annotate_payable_payment_progress(
        PurchasePayableLine.objects.filter(pk__in=Subquery(lines.order_by().values("pk"))),
        fk_field="payable_id",
        amount_field="payable__amount",
        status_field="payable__status",
        outer_ref="payable_id",
    ).values("payment_status").annotate(total=Count("pk"))
    return {**dict.fromkeys(PAYMENT_STATUS_VALUES, 0), **{row["payment_status"]: row["total"] for row in counts}}


def purchase_payable_suppliers():
    rows = purchase_payables().exclude(supplier_id=None).order_by("supplier_id", "-created_at").distinct("supplier_id")
    return [{"id": row["supplier_id"], "name": row["supplier_name_snapshot"], "number": row["supplier_number_snapshot"]}
            for row in rows.values("supplier_id", "supplier_name_snapshot", "supplier_number_snapshot")]


def package_component_purchase_lines(snapshots, section=None):
    component_ids = {component["id"] for snapshot in snapshots for component in snapshot.get("components", [])}
    lines = _purchase_section_lines(section) if section else PurchaseOrderLine.objects.all()
    return {str(pk): line for pk, line in lines.in_bulk(component_ids).items()}
