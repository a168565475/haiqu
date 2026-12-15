from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Case, DecimalField, Exists, F, OuterRef, Prefetch, Q, Sum, When

from apps.boms.models import Bom
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct

from .models import PurchaseAllocationStatus, PurchaseGroup, PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, Supplier


def purchase_line_products(line):
    """读取下单时的成品来源，一条共用原料可能属于多款成品。"""
    sources = (line.calculation_snapshot or {}).get("group_source_contributions")
    if sources:
        for item in sources:
            yield (item["product_line_id"], item["bom_id"], item["product_name"], item["product_specification"])
    else:
        yield (str(line.product_line_id_snapshot or ""), str(line.bom_id or ""), line.product_name_snapshot,
               line.product_specification_snapshot)


def active_suppliers():
    return Supplier.objects.filter(archived_at__isnull=True)


def suppliers_with_context(queryset=None):
    if queryset is None:
        queryset = Supplier.objects.all()
    return queryset.select_related(
        "submitted_by_employee",
        "created_by_employee",
        "updated_by_employee",
    )


def search_suppliers(queryset, search_text):
    if not search_text:
        return queryset
    return queryset.filter(
        Q(supplier_number__icontains=search_text)
        | Q(supplier_name__icontains=search_text)
        | Q(phone__icontains=search_text)
    )


def purchase_request_lines_with_allocated_quantity(queryset):
    return queryset.annotate(_allocated_quantity_total=Sum(
        "allocations__quantity",
        filter=Q(allocations__status__in=[PurchaseAllocationStatus.DRAFT, PurchaseAllocationStatus.ORDERED]),
    ))


def active_purchase_orders():
    return PurchaseOrder.objects.filter(archived_at__isnull=True)


def purchase_orders_by_product(orders):
    """按采购时保存的产品标识匹配，BOM 换版不释放重复采购限制。"""
    result = {}
    for order in orders:
        lines = list(order.lines.all())
        if not lines:
            # 外供调整可能清空草稿。原产品仍由采购需求占用，不能因此拦住同任务的新产品。
            if order.status == PurchaseOrderStatus.DRAFT and order.purchase_group_id and PurchaseGroup.objects.filter(
                Q(product_line_id_snapshot__isnull=False, source_bom_id_snapshot__isnull=False) | Q(bom_sources__isnull=False),
                pk=order.purchase_group_id, production_task_id=order.production_task_id,
                archived_at__isnull=True, compatibility_issues=[],
            ).exists():
                continue
            result.setdefault(None, order)
        for line in lines:
            result.setdefault(line.product_line_id_snapshot, order)
    return result


def purchase_orders_with_product_ids(queryset=None):
    if queryset is None:
        queryset = PurchaseOrder.objects.all()
    return queryset.prefetch_related(Prefetch(
        "lines",
        queryset=PurchaseOrderLine.objects.only("id", "purchase_order_id", "product_line_id_snapshot"),
    ))


def purchase_return_amount(record):
    """按本次退货数量和原采购单价汇总，沿用采购金额四位小数规则。"""
    from apps.inventory.pipe_receipt_basis import allocated_order_kg, is_root_receipt
    lines = list(record.lines.all())
    if not lines:
        return None
    total = Decimal("0")
    for line in lines:
        purchase_line = line.inbound_line.purchase_order_line
        if not purchase_line or purchase_line.unit_price is None:
            return None
        quantity = allocated_order_kg(purchase_line, line.quantity) if is_root_receipt(line.inbound_line) else line.quantity
        total += (quantity * purchase_line.unit_price).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return format(total, ".4f")


def filter_purchase_return_status(queryset, status):
    from apps.inventory.models import MaterialInboundLine, MaterialInboundStatus
    from .models import PurchaseReturn, PurchaseReturnStatus

    returned = MaterialInboundLine.objects.filter(
        purchase_order_line__purchase_order_id=OuterRef("pk"),
        inbound__status=MaterialInboundStatus.CONFIRMED,
    ).filter(Q(return_quantity__gt=0) | Q(return_weight_kg__gt=0))
    records = PurchaseReturn.objects.filter(purchase_order_id=OuterRef("pk"))
    return_quantity_mismatch = ~Q(purchase_return_line__quantity=Case(
        When(calculation_snapshot__receipt_quantity_mode='ROOTS', then=F('return_bar_count')),
        When(purchase_order_line__source_unit_text__in=["KG", "kg", "千克"], then=F('return_weight_kg')),
        default=F('return_quantity'), output_field=DecimalField(),
    ))
    queryset = queryset.alias(
        has_returns=Exists(returned),
        missing_returns=Exists(returned.filter(Q(purchase_return_line__isnull=True) | return_quantity_mismatch)),
        quality_returns=Exists(records.filter(status=PurchaseReturnStatus.QUALITY_GENERATED)),
        confirmed_returns=Exists(records.filter(status=PurchaseReturnStatus.PROCUREMENT_CONFIRMED)),
    )
    if status == "NONE":
        return queryset.filter(has_returns=False)
    if status == "MISSING":
        return queryset.filter(missing_returns=True)
    queryset = queryset.filter(missing_returns=False)
    if status == PurchaseReturnStatus.QUALITY_GENERATED:
        return queryset.filter(quality_returns=True)
    if status == PurchaseReturnStatus.PROCUREMENT_CONFIRMED:
        return queryset.filter(quality_returns=False, confirmed_returns=True)
    return queryset.filter(has_returns=True, quality_returns=False, confirmed_returns=False)


def purchase_orders_with_context(queryset=None, *, read_optimized=False, receiving_sections=None):
    if queryset is None:
        queryset = PurchaseOrder.objects.all()
    # 读接口使用订单快照；写入服务仍保留原有关联对象。
    line_relations = ("sample_material_source",) if read_optimized else ("supplier", "bom", "bom_line", "sample_material_source")
    from apps.inventory.purchase_receiving_sections import receiving_lines_in_scope
    lines = receiving_lines_in_scope(PurchaseOrderLine.objects.all(), receiving_sections)
    lines = lines.select_related(*line_relations).prefetch_related(
        "material_inbound_lines__inbound",
        "material_inbound_lines__purchase_return_line__return_order",
    )
    products = ProductionTaskProduct.objects.only(
        "id",
        "production_task_id",
        "line_number",
        "color_card_snapshot",
        "color_name_snapshot",
        "color_code_snapshot",
        "material_snapshot",
    ).order_by("line_number", "id")
    relations = (
        "production_task", "purchase_group",
        "sample_procurement_request__material_request__sample_request",
        "created_by_employee",
    ) if read_optimized else (
        "production_task", "purchase_group",
        "production_task__sales_order",
        "sample_procurement_request__material_request__sample_request__customer_account",
        "currency",
        "created_by_employee",
    )
    return queryset.select_related(*relations).prefetch_related(
        Prefetch("lines", queryset=lines),
        "sample_procurement_request__material_request__sample_request__products__details",
        Prefetch(
            "production_task__products",
            queryset=products,
            to_attr="purchase_order_products",
        ),
    )


def search_purchase_orders(queryset, search_text):
    if not search_text:
        return queryset
    return queryset.filter(
        Q(order_number__icontains=search_text)
        | Q(production_task_number_snapshot__icontains=search_text)
        | Q(sales_order_number_snapshot__icontains=search_text)
        | Q(sample_number_snapshot__icontains=search_text)
        | Q(customer_name_snapshot__icontains=search_text)
        | Q(lines__supplier_number_snapshot__icontains=search_text)
        | Q(lines__supplier_name_snapshot__icontains=search_text)
        | Q(lines__part_name_snapshot__icontains=search_text)
    ).distinct()


def production_tasks_with_purchase_sources(queryset=None):
    from .purchase_scope import packaging_order_filter
    if queryset is None:
        queryset = ProductionTask.objects.filter(archived_at__isnull=True)
    boms = (
        Bom.objects.filter(archived_at__isnull=True)
        .order_by("-version_number", "-id")
        .prefetch_related("sections__lines")
    )
    products = (
        ProductionTaskProduct.objects.select_related("unit")
        .order_by("line_number", "id")
        .prefetch_related(Prefetch("boms", queryset=boms, to_attr="purchase_source_boms"))
    )
    return queryset.select_related("customer_account").prefetch_related(
        Prefetch("products", queryset=products, to_attr="purchase_source_products"),
        Prefetch("purchase_orders", queryset=purchase_orders_with_product_ids(
            PurchaseOrder.objects.exclude(packaging_order_filter()),
        ), to_attr="purchase_source_orders"),
    )
