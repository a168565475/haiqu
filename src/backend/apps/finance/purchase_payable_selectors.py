from django.db.models import Exists, OuterRef, Prefetch, Q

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
    queryset = PurchasePayable.objects.select_related(
        "supplier", "material_inbound__purchase_order", "confirmed_by_employee", "voided_by_employee",
    ).prefetch_related(
        Prefetch(
            "lines",
            queryset=pricing_lines().select_related("material_inbound_line", "purchase_order_line"),
        ),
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
        queryset = queryset.filter(status=filters["status"])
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


def purchase_payable_lines(filters):
    queryset = pricing_lines().select_related(
        "payable__material_inbound__purchase_order", "material_inbound_line", "purchase_order_line",
    ).filter(payable__in=purchase_payables({key: value for key, value in filters.items() if key != "q"}))
    if filters.get("q"):
        term = filters["q"]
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
        )
    return queryset.order_by("-payable__material_inbound__inbound_date", "-payable__created_at", "payable_id", "id")


def purchase_payable_suppliers():
    rows = purchase_payables().exclude(supplier_id=None).order_by("supplier_id", "-created_at").distinct("supplier_id")
    return [{"id": row["supplier_id"], "name": row["supplier_name_snapshot"], "number": row["supplier_number_snapshot"]}
            for row in rows.values("supplier_id", "supplier_name_snapshot", "supplier_number_snapshot")]
