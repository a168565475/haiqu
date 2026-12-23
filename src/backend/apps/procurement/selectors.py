from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Case, DecimalField, Exists, F, OuterRef, Prefetch, Q, When

from apps.boms.models import Bom
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct

from .models import PurchaseGroup, PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, Supplier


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


def active_purchase_orders():
    return PurchaseOrder.objects.filter(archived_at__isnull=True).exclude(status=PurchaseOrderStatus.RECEIPT_ONLY)


def purchase_order_status_options():
    """仓库直收只是收货记录，不进采购单列表，也不作为筛选项。"""
    return [{"value": value, "label": label} for value, label in PurchaseOrderStatus.choices
            if value != PurchaseOrderStatus.RECEIPT_ONLY]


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
    return queryset.exclude(status=PurchaseOrderStatus.RECEIPT_ONLY).prefetch_related(Prefetch(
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


def _direct_return_receipts(order, allocations):
    from .completion_services import _inbound_quantity

    for line in order.lines.all():
        credit = allocations.get(line.pk)
        if credit:
            for receipt in credit.confirmed_lines:
                if _inbound_quantity(receipt, "return") > 0:
                    yield receipt


def direct_return_lines_for_order(order, *, allocations=None):
    """只取当前批次可见行实际分摊到的直收退货行，重复分摊不重复展示。"""
    if allocations is None:
        allocations = purchase_direct_allocations([order])
    lines = {}
    for receipt in _direct_return_receipts(order, allocations):
        line = getattr(receipt, "purchase_return_line", None)
        if line is None:
            continue
        record = line.return_order
        if (record.inbound_id == receipt.inbound_id and record.purchase_order_id == receipt.inbound.purchase_order_id
                and record.supplier_id == receipt.purchase_order_line.supplier_id):
            lines[line.pk] = line
    return list(lines.values())


def _direct_return_statuses(queryset):
    """按任务缩小候选范围，只有实际抵扣到直收退货的批次才重算合并状态。"""
    from apps.inventory.models import MaterialInboundLine, MaterialInboundStatus
    from .completion_services import purchase_completion_summary
    from .tracking_selectors import VALID_PURCHASE_STATUSES

    # 以质检退回量为准，退货单缺失的批次也要纳入 MISSING。
    tasks = MaterialInboundLine.objects.filter(
        inbound__purchase_order__status=PurchaseOrderStatus.RECEIPT_ONLY,
        inbound__purchase_order__archived_at__isnull=True,
        inbound__status=MaterialInboundStatus.CONFIRMED,
    ).filter(Q(return_quantity__gt=0) | Q(return_weight_kg__gt=0) | Q(return_bar_count__gt=0)).order_by().values(
        "inbound__purchase_order__production_task_id",
    )
    orders = queryset.filter(
        production_task_id__in=tasks, status__in=VALID_PURCHASE_STATUSES,
    ).order_by().select_related("purchase_group").prefetch_related(Prefetch(
        "lines__material_inbound_lines",
        queryset=MaterialInboundLine.objects.select_related("inbound", "purchase_return_line__return_order"),
    ))
    allocations = purchase_direct_allocations(orders)
    return {
        order.pk: purchase_completion_summary(order, allocations=allocations)["return_status"]
        for order in orders if any(_direct_return_receipts(order, allocations))
    }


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
        condition = Q(has_returns=False)
    elif status == "MISSING":
        condition = Q(missing_returns=True)
    elif status == PurchaseReturnStatus.QUALITY_GENERATED:
        condition = Q(missing_returns=False, quality_returns=True)
    elif status == PurchaseReturnStatus.PROCUREMENT_CONFIRMED:
        condition = Q(missing_returns=False, quality_returns=False, confirmed_returns=True)
    else:
        condition = Q(missing_returns=False, has_returns=True, quality_returns=False, confirmed_returns=False)
    direct = _direct_return_statuses(queryset)
    if direct:
        matching = [pk for pk, value in direct.items() if value == status]
        condition = (condition & ~Q(pk__in=list(direct))) | Q(pk__in=matching)
    return queryset.filter(condition)


def purchase_direct_allocations(orders):
    """整页复用同一份直收分配，仅对可见的采购行返回结果。"""
    from apps.inventory.direct_receipt_totals import direct_allocations
    ids = [line.pk for order in orders
           if getattr(order, "production_task_id", None) and getattr(order, "has_direct_receipts", True)
           and order.status != PurchaseOrderStatus.DRAFT
           for line in order.lines.all()]
    return direct_allocations(ids, include_returns=True) if ids else {}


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
    return queryset.annotate(
        has_direct_receipts=Exists(PurchaseOrder.objects.filter(
            production_task_id=OuterRef("production_task_id"), status=PurchaseOrderStatus.RECEIPT_ONLY,
            archived_at__isnull=True,
        )),
    ).select_related(*relations).prefetch_related(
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


def active_purchase_source_groups():
    return PurchaseGroup.objects.filter(archived_at__isnull=True).prefetch_related("bom_sources", "combined_into_sources")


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
        Prefetch("purchase_groups", queryset=active_purchase_source_groups(), to_attr="purchase_source_groups"),
    )
