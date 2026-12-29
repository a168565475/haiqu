from decimal import Decimal, ROUND_HALF_UP, localcontext
from types import SimpleNamespace

from django.contrib.postgres.aggregates import ArrayAgg
from django.db.models import Case, CharField, Count, DecimalField, Exists, F, Max, OuterRef, Prefetch, Q, Sum, Value, Subquery, When
from django.db.models.functions import Cast, Coalesce, Concat
from django.db.models.fields.json import KeyTextTransform
from .pipe_receipt_basis import ROOT_RECEIPT, root_receipt_line_ids
from .product_identity import finished_product_selection_key
from apps.production_tasks.models import ProductionTaskProduct
from apps.material_catalog.models import MaterialCatalog

from apps.procurement.models import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    PurchaseReturnLine,
    PurchaseReturnStatus,
)
from apps.procurement.selectors import purchase_line_products
from apps.boms.models import Bom
from apps.sales_orders.presentation import specification_display
from apps.samples.models import SampleItem

from .models import (
    FinishedGoodsOutbound,
    FinishedGoodsOutboundLine,
    FinishedGoodsReceipt,
    FinishedGoodsReceiptStatus,
    MaterialInbound,
    MaterialInboundLine,
    MaterialInboundStatus,
    MaterialStockBalance,
    MaterialStockMovement,
    MaterialStockDirection,
    MaterialStockQuality,
    Warehouse,
    WarehouseLocation,
    WarehouseZone,
)


def scoped_inventory_records(queryset, request, permission, *, task_lookup, workshop_lookup=None):
    """记录范围按当前读取动作取并集；FOLLOWED绝不包含无任务的手工/样品记录。"""
    from apps.access_control import module_policy
    from apps.access_control.role_policy import filter_task_scope, role_scopes
    from apps.access_control.resource_scopes import has_legacy_permission
    from apps.access_control.sales_policy import access_for

    scopes = role_scopes(request, permission)
    if not module_policy.enabled() and 'FOLLOWED' not in scopes:
        return queryset
    access = access_for(request)
    if not access['active']:
        return queryset.none()
    if access['is_superuser'] or has_legacy_permission(request, permission):
        return queryset
    selected = filter_task_scope(request, queryset, permission, task_lookup=task_lookup).distinct()
    if workshop_lookup and 'WORKSHOP' in scopes:
        ids = {pk for source in access['actions'].get(permission, {}).get('sources', [])
               if source.get('scope') == 'WORKSHOP' for pk in source.get('resource_ids', [])}
        selected = selected | queryset.filter(**{f'{workshop_lookup}__in': ids}).distinct()
    return selected.distinct()


def visible_confirmed_material_receipts(request):
    from apps.procurement.source_access import purchase_order_access
    from apps.production_tasks.selectors import accessible_production_tasks

    permission = "inventory.view_material_receipt"
    task_ids = accessible_production_tasks(request, permission=permission).order_by().values("pk")
    queryset = MaterialInbound.objects.filter(
        Q(purchase_order__isnull=True) | purchase_order_access(task_ids, request, "purchase_order__", permission=permission),
        status=MaterialInboundStatus.CONFIRMED,
    )
    return scoped_inventory_records(queryset, request, permission, task_lookup="purchase_order__production_task")


def with_receipt_batch_key(queryset):
    """提交摘要包含请求编号，单色和历史无有效摘要的记录保留原单粒度。"""
    if queryset.model is FinishedGoodsReceipt:
        keys = (When(assembly_source__payload_hash__regex=r'^[0-9a-f]{64}$', then=F('assembly_source__payload_hash')),
                When(off_task_source__isnull=False, then=F('off_task_source__payload_hash')))
    else:
        keys = (When(source_snapshot__batch_size__gt=1, then=F('request_payload_hash')),)
    return queryset.annotate(batch_key=Case(*keys, default=Cast('pk', CharField()), output_field=CharField()))


def scoped_finished_receipts(queryset, request, permission='inventory.view_finishedgoodsreceipt'):
    from .receipt_permissions import receipt_record_workshops

    workshops = receipt_record_workshops(request, permission)
    if workshops is not None:
        from apps.production_scheduling.models import ProductionScheduleProductCraft

        assembly_crafts = ProductionScheduleProductCraft.objects.filter(
            schedule_product_id=OuterRef('assembly_source__schedule_product_id'),
            plan_category='ASSEMBLY', craft_type_snapshot='INTERNAL',
        )
        return queryset.filter(
            Exists(assembly_crafts.filter(craft__workshop_id__in=workshops)),
            ~Exists(assembly_crafts.exclude(craft__workshop_id__in=workshops)),
        )
    return scoped_inventory_records(queryset, request, permission,
        task_lookup='production_task_product__production_task',
        workshop_lookup='assembly_source__schedule_product__crafts__craft__workshop_id')


def scoped_finished_outbounds(queryset, request):
    """混合任务出库单必须每条明细都可读，避免整单/附件泄漏其它任务。"""
    permission = 'inventory.view_finishedgoodsoutbound'
    allowed_receipts = scoped_finished_receipts(FinishedGoodsReceipt.objects.all(), request, permission)
    inaccessible = FinishedGoodsOutboundLine.objects.filter(outbound_id=OuterRef('pk')).exclude(receipt_id__in=allowed_receipts.values('id'))
    visible = FinishedGoodsOutboundLine.objects.filter(outbound_id=OuterRef('pk'), receipt_id__in=allowed_receipts.values('id'))
    return queryset.filter(Exists(visible), ~Exists(inaccessible))


def can_read_inventory_overview(request, permission):
    from apps.access_control.role_policy import role_scopes
    from apps.access_control.resource_scopes import has_legacy_permission
    from .receipt_permissions import receipt_record_workshops

    if permission == 'inventory.view_finishedgoodsreceipt' and receipt_record_workshops(request, permission) is not None:
        return False
    return request.user.is_superuser or role_scopes(request, permission) != {'FOLLOWED'} or has_legacy_permission(request, permission)


def require_inventory_overview(request, permission='inventory.view_materialinbound'):
    from rest_framework.exceptions import PermissionDenied

    if not can_read_inventory_overview(request, permission):
        raise PermissionDenied('当前权限仅可在关联任务中读取库存来源和出入库记录。')


def finished_goods_outbounds(*, keyword="", warehouse_id=None, production_task_id=None, product_line_id=None, schedule_products=None):
    lines = FinishedGoodsOutboundLine.objects.select_related(
        "receipt__unit", "receipt__production_task_product", "receipt__location__zone__warehouse",
    )
    queryset = FinishedGoodsOutbound.objects.select_related(
        "outbound_by_employee", "responsible_employee",
    ).prefetch_related(Prefetch("lines", queryset=lines), "attachments__business_file")
    if keyword or warehouse_id or production_task_id or product_line_id or schedule_products is not None:
        # 所有条件必须命中同一条出库明细；命中后仍返回整张单据的全部明细。
        matching_lines = FinishedGoodsOutboundLine.objects.filter(outbound_id=OuterRef("pk"))
        if keyword:
            matching_lines = matching_lines.filter(
                Q(outbound__outbound_number__icontains=keyword)
                | Q(receipt__task_number_snapshot__icontains=keyword)
                | Q(receipt__product_code_snapshot__icontains=keyword)
                | Q(receipt__product_name_snapshot__icontains=keyword)
                | Q(receipt__item_number_snapshot__icontains=keyword)
                | Q(receipt__specification_snapshot__icontains=keyword)
                | Q(receipt__actual_color__icontains=keyword)
            )
        if warehouse_id:
            matching_lines = matching_lines.filter(receipt__location__zone__warehouse_id=warehouse_id)
        if production_task_id:
            matching_lines = matching_lines.filter(receipt__production_task_product__production_task_id=production_task_id)
        if product_line_id:
            matching_lines = matching_lines.filter(receipt__production_task_product_id=product_line_id)
        if schedule_products is not None:
            matching_lines = matching_lines.filter(receipt__production_task_product_id__in=schedule_products.order_by().values("product_line_id"))
        queryset = queryset.filter(Exists(matching_lines))
    return queryset


def warehouses_with_usage(queryset=None):
    if queryset is None:
        queryset = Warehouse.objects.all()
    return queryset.annotate(
        zone_count=Count("zones", distinct=True),
        location_count=Count("zones__locations", distinct=True),
        capacity_box_slots_total=Sum("zones__locations__capacity_box_slots"),
        occupied_box_slots=Coalesce(
            Sum(
                "zones__locations__finished_goods_receipts__remaining_box_slots",
                filter=Q(
                    zones__locations__finished_goods_receipts__status=FinishedGoodsReceiptStatus.CONFIRMED,
                    zones__locations__finished_goods_receipts__remaining_quantity__gt=0,
                ),
            ),
            Value(0),
        ),
    )


def zones_with_usage(queryset=None):
    if queryset is None:
        queryset = WarehouseZone.objects.all()
    return queryset.select_related("warehouse").annotate(
        location_count=Count("locations", distinct=True),
        capacity_box_slots_total=Sum("locations__capacity_box_slots"),
        occupied_box_slots=Coalesce(
            Sum(
                "locations__finished_goods_receipts__remaining_box_slots",
                filter=Q(
                    locations__finished_goods_receipts__status=FinishedGoodsReceiptStatus.CONFIRMED,
                    locations__finished_goods_receipts__remaining_quantity__gt=0,
                ),
            ),
            Value(0),
        ),
    )


def locations_with_usage(queryset=None):
    if queryset is None:
        queryset = WarehouseLocation.objects.all()
    return queryset.select_related("zone", "zone__warehouse").annotate(
        occupied_box_slots=Coalesce(
            Sum(
                "finished_goods_receipts__remaining_box_slots",
                filter=Q(
                    finished_goods_receipts__status=FinishedGoodsReceiptStatus.CONFIRMED,
                    finished_goods_receipts__remaining_quantity__gt=0,
                ),
            ),
            Value(0),
        )
    )


def finished_goods_stock(*, warehouse_id="", zone_id="", category="", production_task_id="", exclude_sample=False,
                         request=None, permission="inventory.view_finishedgoodsreceipt"):
    queryset = FinishedGoodsReceipt.objects.filter(
        status=FinishedGoodsReceiptStatus.CONFIRMED,
        remaining_quantity__gt=0,
    )
    if request is not None:
        queryset = scoped_finished_receipts(queryset, request, permission)
    if exclude_sample:
        queryset = queryset.exclude(source_type="SAMPLE_INVENTORY")
    if production_task_id:
        queryset = queryset.filter(production_task_product__production_task_id=production_task_id)
    if warehouse_id:
        queryset = queryset.filter(location__zone__warehouse_id=warehouse_id)
    if zone_id:
        queryset = queryset.filter(location__zone_id=zone_id)
    if category:
        queryset = queryset.filter(category_snapshot=category)
    return queryset


def _stock_matches(queryset, keyword):
    if keyword:
        queryset = queryset.filter(
            Q(product_number_snapshot__icontains=keyword)
            | Q(product_code_snapshot__icontains=keyword)
            | Q(product_name_snapshot__icontains=keyword)
            | Q(task_number_snapshot__icontains=keyword)
            | Q(product_name_pinyin_search__icontains=keyword)
            | Q(item_number_snapshot__icontains=keyword)
            | Q(actual_color__icontains=keyword)
            | Q(specification_snapshot__icontains=keyword)
        )
    return queryset


def finished_goods_inventory_rows(*, keyword="", **filters):
    queryset = _stock_matches(finished_goods_stock(**filters), keyword)
    queryset = queryset.annotate(product_selection_key=finished_product_selection_key())
    return (
        queryset.values(
            "production_task_product__product_id",
            "production_task_product__product_catalog_id",
            "product_selection_key",
            "task_number_snapshot",
            "category_snapshot",
            "product_number_snapshot",
            "product_code_snapshot",
            "product_name_snapshot",
            "item_number_snapshot",
            "specification_snapshot",
            "actual_color",
            "unit_id",
            "unit__unit_code",
            "unit__unit_name",
            "location__zone__warehouse_id",
            "location__zone__warehouse__warehouse_number",
            "location__zone__warehouse__warehouse_name",
            "location__zone_id",
            "location__zone__zone_name",
        )
        .annotate(
            inventory_quantity=Sum("remaining_quantity"),
            batch_count=Count("id"),
            occupied_box_slots=Sum("remaining_box_slots"),
            latest_inbound_time=Max("received_at"),
            receipt_ids=ArrayAgg("id", distinct=True),
        )
        .order_by("-latest_inbound_time", "product_number_snapshot", "product_name_snapshot")
    )


def finished_task_stock_page(*, keyword, offset, limit, **filters):
    """先限定仓、库区和权限，再按命中任一款的任务分页。不在任务单里的按原单号合并，其余无任务的单独显示。"""
    rows = finished_goods_stock(**filters).annotate(stock_task=Case(
        When(source_type='OFF_TASK', then=Concat(Value('order:'), F('task_number_snapshot'))),
        default=Cast(Coalesce('production_task_product__production_task_id', 'pk'), CharField()),
        output_field=CharField()))
    tasks = _stock_matches(rows, keyword).order_by().values('stock_task').annotate(
        latest=Max('received_at')).order_by('-latest', 'stock_task')
    count = tasks.count()
    page = {r['stock_task']: [] for r in tasks[offset:offset + limit]}
    for row in rows.filter(stock_task__in=page.keys()).select_related(
        'production_task_product', 'unit', 'location__zone__warehouse'
    ).order_by('production_task_product__line_number', 'actual_color', 'received_at', 'pk'):
        page[row.stock_task].append(row)
    return count, [_task_stock_summary(key, group) for key, group in page.items() if group]


def _task_stock_summary(key, rows):
    first = rows[0]
    products, totals = {}, {}
    for row in rows:
        # 同一款散放在多个库位只显示一次。同色不同产品行、实物快照或单位仍要分开。
        material = row.material_snapshot or (row.production_task_product.material_snapshot if row.production_task_product_id else '')
        identity = (row.production_task_product_id, row.product_code_snapshot, row.product_name_snapshot,
                    row.specification_snapshot, material, row.actual_color, row.unit_id)
        product = products.setdefault(identity, dict(
            product_line_id=row.production_task_product_id, product_name=row.product_name_snapshot,
            product_code=row.product_code_snapshot, specification=row.specification_snapshot,
            actual_color=row.actual_color, material=material, unit_name=row.unit.unit_name, quantity=0))
        product['quantity'] += row.remaining_quantity
        total = totals.setdefault(row.unit_id, dict(unit=row.unit.unit_name, quantity=0))
        total['quantity'] += row.remaining_quantity
    fields = {name: '、'.join(dict.fromkeys(getattr(row, name + '_snapshot') or '—' for row in rows))
              for name in ('product_number', 'product_code', 'item_number', 'category', 'product_name', 'specification')}
    single = next(iter(totals.values())) if len(totals) == 1 else None
    return dict(**fields, inventory_key=str(key),
                production_task_id=first.production_task_product.production_task_id if first.production_task_product_id else None,
                off_task=first.source_type == 'OFF_TASK',
                task_number=first.task_number_snapshot, actual_color=first.actual_color, products=list(products.values()),
                inventory_quantity=single['quantity'] if single else None, unit_name=single['unit'] if single else '',
                quantity_totals=list(totals.values()), receipt_ids=[str(r.pk) for r in rows], batch_count=len(rows),
                warehouse_name='、'.join(dict.fromkeys(r.location.zone.warehouse.warehouse_name for r in rows)),
                zone_name='、'.join(dict.fromkeys(r.location.zone.zone_name for r in rows)),
                occupied_box_slots=sum(r.remaining_box_slots for r in rows) if all(
                    r.remaining_box_slots is not None for r in rows) else None,
                latest_inbound_time=max(r.received_at for r in rows))


def stock_receipt_source_lines(movement_model):
    posted = movement_model.objects.filter(source_type="MATERIAL_INBOUND", direction=MaterialStockDirection.IN,
                                           source_line_id=OuterRef("pk"))
    return MaterialInboundLine.objects.filter(Q(inbound__status=MaterialInboundStatus.CONFIRMED) | Q(Exists(posted)))


def material_inventory_rows(
    *, keyword="", section_title="", warehouse_id="", zone_id="", location_id="", raw_category_names=(),
    attribute_fields=(),
):
    queryset = MaterialStockBalance.objects.filter(quality=MaterialStockQuality.AVAILABLE)
    if raw_category_names:
        queryset = queryset.filter(raw_material__category__category_name__in=raw_category_names)
    inbound_movements = MaterialStockMovement.objects.filter(
        balance_id=OuterRef('pk'), direction=MaterialStockDirection.IN,
    ).order_by().values('balance_id').annotate(total=Count('source_id', distinct=True), latest=Max('occurred_at'))
    if keyword:
        matching_inbound = stock_receipt_source_lines(MaterialStockMovement).filter(
            raw_material_information_id=OuterRef("raw_material_id"),
            material_pinyin_search__icontains=keyword,
        )
        queryset = queryset.annotate(has_matching_inbound=Exists(matching_inbound)).filter(
            Q(raw_material__category__category_name__icontains=keyword)
            | Q(raw_material__material_name__icontains=keyword)
            | Q(raw_material__specification__icontains=keyword)
            | Q(raw_material__material__icontains=keyword)
            | Q(has_matching_inbound=True)
        )
    if section_title:
        matching_section = stock_receipt_source_lines(MaterialStockMovement).filter(
            raw_material_information_id=OuterRef("raw_material_id"),
            section_title_snapshot=section_title,
        )
        queryset = queryset.annotate(has_matching_section=Exists(matching_section)).filter(has_matching_section=True)
    if warehouse_id:
        queryset = queryset.filter(zone__warehouse_id=warehouse_id)
    if zone_id:
        queryset = queryset.filter(zone_id=zone_id)
    if location_id:
        # 净余额当前按库区记账，不能把库位历史入库量冒充成库位净库存。
        queryset = queryset.none()
    return (
        queryset.values(
            'measurement_kind', 'raw_bar_length_m', 'bar_weight_kg',
            "raw_material_id",
            "raw_material__item_type",
            "raw_material__category__category_name",
            "raw_material__material_name",
            "raw_material__specification",
            "raw_material__material",
            "raw_material__color__color_name",
            "raw_material__color_snapshot",
            "unit__unit_name",
            "zone_id",
            "zone__zone_name",
            "zone__warehouse_id",
            "zone__warehouse__warehouse_number",
            "zone__warehouse__warehouse_name",
            *attribute_fields,
        )
        .annotate(missing_weight_count=Count('pk', filter=Q(quantity__gt=0, weight_quantity__isnull=True)))
        .annotate(
            # 先按余额行计算流水统计，再聚合批次数量，避免流水联表将余额重复累加。
            inventory_quantity=Sum('quantity'),
            meter_quantity=Sum('meter_quantity'),
            weight_quantity=Case(When(missing_weight_count__gt=0, then=Value(None)), default=Sum('weight_quantity'), output_field=DecimalField()),
            inbound_count=Sum(Coalesce(Subquery(inbound_movements.values('total')[:1]), 0)),
            latest_inbound_time=Max(Subquery(inbound_movements.values('latest')[:1])),
        )
        .order_by("-latest_inbound_time", "raw_material__category__category_name", "raw_material__material_name", "raw_material_id")
    )


def stock_purchase_bar_counts(lines, receipts, accepted_purchase_quantities):
    """仓库追溯显示整根。已经按重量履约的批次沿用原到齐判断。"""
    from .pipe_receipts import estimated_receipt_roots

    pipes = {line.pk: line for line in lines if line.actual_bar_count is not None}
    counts = {key: {"ordered": line.actual_bar_count, "accepted": 0, "pending": line.actual_bar_count}
              for key, line in pipes.items()}
    if not pipes:
        return counts
    confirmed = receipts.filter(purchase_order_line_id__in=pipes, inbound__status=MaterialInboundStatus.CONFIRMED)
    for row in confirmed.values("purchase_order_line_id").annotate(
        accepted=Sum("accepted_bar_count"), missing=Count("pk", filter=Q(accepted_bar_count__isnull=True)),
        weighed=Count("received_weight_kg"),
    ):
        key = row["purchase_order_line_id"]
        line = pipes[key]
        accepted = None if row["missing"] else row["accepted"]
        pending = None if accepted is None else max(line.actual_bar_count - accepted, 0)
        if row["weighed"] and line.source_unit_text in {"KG", "kg", "千克"}:
            weight = accepted_purchase_quantities.get(key)
            pending = None if weight is None or not line.raw_bar_weight_kg else estimated_receipt_roots(
                max(line.actual_purchase_quantity - weight, 0), line.raw_bar_weight_kg,
                round_down=line.purchase_order.source_type == "PRODUCTION")
        counts[key].update(accepted=accepted, pending=pending)
    return counts


def accepted_material_inbound_totals(queryset):
    """采购追溯只计已确认合格入库；重量缺失仅使对应采购行未知。"""
    weight_pipe = (Q(measurement_kind='PIPE') | Q(calculation_snapshot__measurement_kind='HARDWARE_WEIGHT')) & Q(purchase_order_line__source_unit_text__in=['KG', 'kg', '千克'])
    roots = Q(calculation_snapshot__contains=ROOT_RECEIPT)
    settlement = Cast(KeyTextTransform("settlement_weight_kg", "calculation_snapshot"), DecimalField(max_digits=22, decimal_places=4))
    rows = queryset.filter(inbound__status=MaterialInboundStatus.CONFIRMED).order_by().values(
        'purchase_order_line_id',
    ).annotate(
        total=Sum(Case(When(roots, then=settlement), When(weight_pipe, then=F('accepted_weight_kg')), default=F('accepted_quantity'),
                       output_field=DecimalField())),
        missing_weight=Count('id', filter=(weight_pipe & ~roots & Q(accepted_weight_kg__isnull=True))
            | (roots & ~Q(calculation_snapshot__has_key="settlement_weight_kg"))),
    )
    return {row['purchase_order_line_id']: None if row['missing_weight'] else row['total'] for row in rows}


def material_received_totals(line_ids=None, *, allocations=None):
    from .direct_receipt_totals import direct_allocations
    ids = list(line_ids) if line_ids is not None else None
    totals = recorded_material_totals(ids)
    if ids is None:
        ids = PurchaseOrderLine.objects.values_list("pk", flat=True)
    if allocations is None:
        allocations = direct_allocations(ids)
    for line_id, entry in allocations.items():
        totals[line_id] = totals.get(line_id, Decimal(0)) + entry.received
    return totals


def recorded_material_totals(line_ids=None):
    queryset = MaterialInboundLine.objects.filter(purchase_order_line__isnull=False)
    if line_ids is not None:
        queryset = queryset.filter(purchase_order_line_id__in=line_ids)
    weight_pipe = (Q(measurement_kind='PIPE') | Q(calculation_snapshot__measurement_kind='HARDWARE_WEIGHT')) & Q(purchase_order_line__source_unit_text__in=['KG', 'kg', '千克'])
    missing_weight = Q(inbound__status=MaterialInboundStatus.CONFIRMED, accepted_weight_kg__isnull=True) | Q(
        inbound__status=MaterialInboundStatus.PENDING_QUALITY, received_weight_kg__isnull=True)
    roots = Q(calculation_snapshot__contains=ROOT_RECEIPT)
    if queryset.filter(weight_pipe & ~roots & missing_weight).exists():
        from apps.core.api.exceptions import Conflict
        raise Conflict('计重采购存在缺少实际重量的入库记录，请核对后再计算剩余采购量。')
    totals = {}
    confirmed = (
        queryset.filter(inbound__status=MaterialInboundStatus.CONFIRMED)
        .values_list("purchase_order_line_id")
        .annotate(total=Sum(Case(When(roots, then=F('accepted_bar_count')), When(weight_pipe, then=F('accepted_weight_kg')), default=F('accepted_quantity'), output_field=DecimalField())))
    )
    pending = (
        queryset.filter(inbound__status=MaterialInboundStatus.PENDING_QUALITY)
        .values_list("purchase_order_line_id")
        .annotate(total=Sum(Case(When(roots, then=F('received_bar_count')), When(weight_pipe, then=F('received_weight_kg')), default=F('received_quantity'), output_field=DecimalField())))
    )
    for line_id, total in [*confirmed, *pending]:
        totals[line_id] = totals.get(line_id, Decimal("0")) + Decimal(total or 0)
    return totals


def eligible_material_purchase_orders(queryset=None, *, include_open_returns=False, read_optimized=False,
                                      receiving_lines=None):
    if queryset is None:
        queryset = PurchaseOrder.objects.all()
    returns_for_order = PurchaseReturnLine.objects.filter(
        inbound_line__purchase_order_line__purchase_order_id=OuterRef("pk"),
    )
    queryset = queryset.annotate(
            has_completed_material_return=Exists(
                returns_for_order.filter(return_order__status=PurchaseReturnStatus.COMPLETED)
            ),
            has_open_material_return=Exists(
                returns_for_order.exclude(return_order__status=PurchaseReturnStatus.COMPLETED)
            ),
        )
    from .purchase_receiving_sections import open_receiving_orders
    purchasing_filter = open_receiving_orders()
    if not include_open_returns:
        purchasing_filter &= Q(has_open_material_return=False)
    result = (
        queryset.filter(
            purchasing_filter
            | Q(
                status=PurchaseOrderStatus.COMPLETED,
                has_completed_material_return=True,
                has_open_material_return=False,
            ),
            archived_at__isnull=True,
        )
        .order_by("-created_at", "-id")
    )
    if read_optimized:
        return result.prefetch_related(Prefetch("lines", queryset=receiving_lines))
    return result.select_related("production_task").prefetch_related("lines__supplier")


def eligible_material_lines(purchase_order_id, *, read_optimized=False, receiving_lines=None):
    from .purchase_receiving_sections import open_receiving_orders
    returns_for_line = PurchaseReturnLine.objects.filter(
        inbound_line__purchase_order_line_id=OuterRef("pk"),
    )
    open_returns_for_order = PurchaseReturnLine.objects.filter(
        inbound_line__purchase_order_line__purchase_order_id=OuterRef("purchase_order_id"),
    ).exclude(return_order__status=PurchaseReturnStatus.COMPLETED)
    queryset = (
        (PurchaseOrderLine.objects.all() if receiving_lines is None else receiving_lines).annotate(
            has_completed_material_return=Exists(
                returns_for_line.filter(return_order__status=PurchaseReturnStatus.COMPLETED)
            ),
            has_open_material_return=Exists(
                open_returns_for_order
            ),
        ).filter(
            (open_receiving_orders("purchase_order__") & Q(has_open_material_return=False))
            | Q(
                purchase_order__status=PurchaseOrderStatus.COMPLETED,
                has_completed_material_return=True,
                has_open_material_return=False,
            ),
            purchase_order_id=purchase_order_id,
            purchase_order__archived_at__isnull=True,
            actual_purchase_quantity__isnull=False,
        )
        .order_by("line_number", "id")
    )
    if not read_optimized:
        queryset = queryset.select_related("purchase_order", "purchase_order__production_task", "supplier")
    lines = list(queryset)
    totals = material_received_totals([line.pk for line in lines])
    root_ids = root_receipt_line_ids(lines)
    result = []
    for line in lines:
        ordered = line.actual_bar_count if line.pk in root_ids else line.actual_purchase_quantity
        remaining = Decimal(ordered) - totals.get(line.pk, 0)
        if remaining > 0:
            result.append((line, remaining, 'ROOTS' if line.pk in root_ids else None))
    return result


def material_receiving_warehouse_suggestions(lines):
    catalog_ids = {line.material_catalog_id for line in lines if line.material_catalog_id}
    if not catalog_ids:
        return {}
    catalogs = {catalog.pk: catalog for catalog in MaterialCatalog.objects.filter(
        pk__in=catalog_ids, archived_at__isnull=True,
    ).select_related("base_warehouse", "semi_warehouse")}
    warehouse_ids = {warehouse_id for catalog in catalogs.values()
                     for warehouse_id in (catalog.base_warehouse_id, catalog.semi_warehouse_id) if warehouse_id}
    warehouses_with_zones = set(WarehouseZone.objects.filter(
        warehouse_id__in=warehouse_ids, status="ACTIVE", warehouse__status="ACTIVE",
    ).values_list("warehouse_id", flat=True))
    suggestions = {}
    for line in lines:
        catalog = catalogs.get(line.material_catalog_id)
        state = line.material_selection_snapshot.get("processing_state") if isinstance(line.material_selection_snapshot, dict) else None
        if catalog is None or state not in {"RAW", "PROCESSED"}:
            continue
        # 冻结状态决定仓型；当前目录仅建议收货位置，不改变历史材料快照。
        warehouse = catalog.base_warehouse if state == "RAW" else catalog.semi_warehouse
        expected_type = "MATERIAL" if state == "RAW" else "SEMI_FINISHED"
        if (warehouse is not None and warehouse.status == "ACTIVE" and warehouse.warehouse_type == expected_type
                and warehouse.pk in warehouses_with_zones):
            suggestions[line.pk] = str(warehouse.pk)
    return suggestions


def procurement_inbound_supplier_summaries(lines):
    """按供应商汇总本单采购金额；未核价的明细不冒充零金额。"""
    grouped = {}
    for line in lines:
        if not line.supplier_id and not line.supplier_name_snapshot:
            continue
        key = line.supplier_id or line.supplier_name_snapshot
        grouped.setdefault(key, []).append(line)
    summaries = []
    for supplier_lines in sorted(grouped.values(), key=lambda rows: rows[0].supplier_number_snapshot):
        first = supplier_lines[0]
        amount = None if any(line.amount is None for line in supplier_lines) else sum(
            (line.amount for line in supplier_lines), Decimal("0")
        )
        summaries.append({
            "supplier_id": str(first.supplier_id) if first.supplier_id else None,
            "supplier_name": first.supplier_name_snapshot,
            "total_amount": format(amount, ".4f") if amount is not None else None,
        })
    return summaries


def procurement_inbound_product_summaries(orders):
    lines_by_order = {
        order.pk: sorted(
            (line for line in order.lines.all() if line.actual_purchase_quantity is not None),
            key=lambda line: (line.line_number, str(line.pk)),
        )
        for order in orders
    }
    return inbound_product_summaries({order.pk: order for order in orders}, lines_by_order)


def inbound_product_summaries(orders_by_key, lines_by_key, *, include_unlinked=False):
    """按单据可见明细取成品来源；打样材料展示来源打样明细。"""
    sources = {key: [source for line in lines_by_key[key] for source in purchase_line_products(line)]
               for key, order in orders_by_key.items() if order.source_type == "PRODUCTION"}
    products = {
        (str(product.pk), product.production_task_id): product
        for product in ProductionTaskProduct.objects.filter(
            pk__in={item[0] for rows in sources.values() for item in rows if item[0]},
        ).only("id", "production_task_id", "item_number_snapshot", "material_snapshot", "color_name_snapshot")
    }
    boms = {
        str(bom.pk): bom
        for bom in Bom.objects.filter(pk__in={item[1] for rows in sources.values() for item in rows if item[1]}).only(
            "id", "production_task_id", "product_line_id", "item_number_snapshot",
            "material_snapshot", "product_color_name_snapshot",
        )
    }
    sample_products = {}
    sample_ids = {order.sample_procurement_request_id for order in orders_by_key.values() if order.source_type == "SAMPLE"}
    items = SampleItem.objects.filter(
        sample_request__material_request__procurement_request__id__in=sample_ids,
    ).select_related("sample_product").annotate(
        procurement_request_id=F("sample_request__material_request__procurement_request__id"),
    ).order_by("sample_request_id", "line_number", "id")
    for item in items:
        product = item.sample_product
        if product and product.sample_request_id != item.sample_request_id:
            product = None
        sample_products.setdefault(item.procurement_request_id, []).append(_inbound_product_summary(
            item.pk, item.product_description_snapshot, item.specification_snapshot,
            product.item_number_snapshot if product else "", item.color_name_snapshot,
            product.material_snapshot if product else "",
        ))
    result = {}
    for key, order in orders_by_key.items():
        if order.source_type == "SAMPLE":
            result[key] = sample_products.get(order.sample_procurement_request_id, [])
            continue
        summary, seen = [], set()
        for product_id, bom_id, name, specification in sources[key]:
            product = products.get((product_id, order.production_task_id))
            if not product:
                saved_identity = (product_id, name, specification)
                if include_unlinked and (name or specification) and saved_identity not in seen:
                    seen.add(saved_identity)
                    summary.append(_inbound_product_summary(None, name, specification, '', '', ''))
                continue
            if product.pk in seen:
                continue
            seen.add(product.pk)
            bom = boms.get(bom_id)
            if bom and (bom.product_line_id != product.pk or bom.production_task_id != order.production_task_id):
                bom = None
            source = bom or product
            # 采购行 material_snapshot 是原料材质，不能作为成品材质。
            summary.append(_inbound_product_summary(
                product.pk, name, specification,
                source.item_number_snapshot,
                bom.product_color_name_snapshot if bom else product.color_name_snapshot,
                source.material_snapshot,
            ))
        result[key] = summary
    return result


def _inbound_product_summary(product_id, name, specification, item_number, color, material):
    return {
        "product_line_id": str(product_id) if product_id is not None else None,
        "product_name": name or "",
        "item_number": item_number or "",
        "specification": specification_display(SimpleNamespace(
            specification_snapshot=specification, color_snapshot=color, material_snapshot=material,
        )),
        "color_name": color or "",
        "material": material or "",
    }


def material_inbound_order_totals(order_ids, *, receipt_lines=None):
    """列表只汇总进度；批次跨多行时用 distinct 防止批次数被放大。"""
    root_receipt = Q(lines__calculation_snapshot__receipt_quantity_mode='ROOTS')
    pipe_weight = (Q(lines__measurement_kind='PIPE') | Q(lines__calculation_snapshot__measurement_kind='HARDWARE_WEIGHT')) & Q(lines__source_unit_text_snapshot__in=['KG', 'kg', '千克', '公斤'])
    kg_unit = Q(lines__source_unit_text_snapshot__in=['KG', 'kg', '千克', '公斤'])
    batches = MaterialInbound.objects.filter(purchase_order_id__in=order_ids)
    if receipt_lines is not None:
        batches = batches.filter(lines__in=receipt_lines)
    rows = batches.order_by().values("purchase_order_id").annotate(
        pending_count=Count("id", filter=Q(status=MaterialInboundStatus.PENDING_QUALITY), distinct=True),
        confirmed_count=Count("id", filter=Q(status=MaterialInboundStatus.CONFIRMED), distinct=True),
        received_quantity=Sum(Case(When(root_receipt, then=F('lines__received_bar_count')),
                                   default=F('lines__received_quantity'), output_field=DecimalField()), default=0),
        return_quantity=Sum(Case(When(root_receipt, then=F('lines__return_bar_count')),
                                 default=F('lines__return_quantity'), output_field=DecimalField()), default=0),
        received_weight_quantity=Sum(Case(When(pipe_weight, then=F('lines__received_weight_kg')), When(kg_unit, then=F('lines__received_quantity')), default=Value(0), output_field=DecimalField()), default=0),
        return_weight_quantity=Sum(Case(When(pipe_weight, then=F('lines__return_weight_kg')), When(kg_unit, then=F('lines__return_quantity')), default=Value(0), output_field=DecimalField()), default=0),
        missing_received_weight=Count('lines', filter=pipe_weight & Q(lines__received_weight_kg__isnull=True)),
        missing_return_weight=Count('lines', filter=pipe_weight & Q(status=MaterialInboundStatus.CONFIRMED, lines__return_weight_kg__isnull=True)),
    )
    result = {}
    for row in rows:
        if row.pop('missing_received_weight'):
            row['received_weight_quantity'] = None
        if row.pop('missing_return_weight'):
            row['return_weight_quantity'] = None
        result[row['purchase_order_id']] = row
    return result


def material_receipt_progress(purchase_lines, *, root_ids=None, allocations=None):
    """按行计算履约比例再等权平均；按根收货时，已退的根数等待补货。"""
    from .pipe_receipt_basis import root_receipt_line_ids
    lines = {line.pk: line for line in purchase_lines}
    if root_ids is None:
        root_ids = root_receipt_line_ids(lines.values())
    ordered = {pk: line.actual_bar_count if pk in root_ids else line.actual_purchase_quantity for pk, line in lines.items()}
    received = {line_id: Decimal("0") for line_id in lines}
    for line_id, entry in (allocations or {}).items():
        received[line_id] = entry.received
    rows = MaterialInboundLine.objects.filter(purchase_order_line_id__in=lines).order_by().values(
        "purchase_order_line_id", "measurement_kind", "calculation_snapshot__measurement_kind",
    ).annotate(
        received_quantity=Sum("received_quantity", default=0),
        occupied_roots=Sum(Case(When(inbound__status=MaterialInboundStatus.CONFIRMED, then=F('accepted_bar_count')),
                                default=F('received_bar_count')), default=0),
        received_weight_quantity=Sum("received_weight_kg", default=0),
        missing_received_weight=Count("id", filter=Q(received_weight_kg__isnull=True)),
    )
    for row in rows:
        line_id = row["purchase_order_line_id"]
        line = lines[line_id]
        uses_weight = str(line.source_unit_text or "").strip().upper() in {"KG", "千克", "公斤"} and (
            line.section_type_snapshot == "PROFILE" or line.raw_bar_length_m is not None
            or line.calculation_snapshot.get("measurement_kind") == "HARDWARE_WEIGHT"
            or row["measurement_kind"] == "PIPE" or row["calculation_snapshot__measurement_kind"] == "HARDWARE_WEIGHT")
        value = row['occupied_roots'] if line_id in root_ids else None if uses_weight and row["missing_received_weight"] else row[
            "received_weight_quantity" if uses_weight else "received_quantity"]
        # 旧米制的 received_quantity 已按冻结原长换算成米，不能再次乘原长。
        current = received[line_id]
        received[line_id] = current + value if current is not None and value is not None else None
    orders = {}
    for line in lines.values():
        orders.setdefault(line.purchase_order_id, []).append(line)
    result = {}
    with localcontext() as context:
        context.prec = 64
        for order_id, order_lines in orders.items():
            if any(ordered[line.pk] is None or ordered[line.pk] <= 0
                   or received[line.pk] is None for line in order_lines):
                result[order_id] = None
                continue
            all_received = all(received[line.pk] >= ordered[line.pk] for line in order_lines)
            average = sum(min(received[line.pk] / ordered[line.pk], Decimal("1"))
                          for line in order_lines) * 100 / len(order_lines)
            percentage = average.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            result[order_id] = "100.0" if all_received else f"{min(percentage, Decimal('99.9')):.1f}"
    return result


def material_inbounds(queryset=None, *, read_optimized=False):
    from .purchase_receiving_sections import with_receipt_section_history
    if queryset is None:
        queryset = MaterialInbound.objects.all()
    queryset = with_receipt_section_history(queryset)
    if read_optimized:
        # 品质读取使用数量/物料快照，无需再加载采购行和原料对象。
        return queryset.select_related("purchase_order", "received_by_employee", "quality_confirmed_by_employee").prefetch_related(
            Prefetch("lines", queryset=MaterialInboundLine.objects.select_related("zone__warehouse", "location")),
        )
    return queryset.select_related(
        "purchase_order",
        "received_by_employee",
        "quality_confirmed_by_employee",
    ).prefetch_related(
        "lines__purchase_order_line",
        "lines__raw_material_information",
        "lines__zone__warehouse",
        "lines__location",
    )


def receipt_batches(queryset=None):
    if queryset is None:
        queryset = FinishedGoodsReceipt.objects.all()
    return queryset.select_related(
        "production_task_product",
        "production_task_product__production_task",
        "source_sample_inventory_line",
        "source_sample_inventory_line__receipt",
        "source_sample_inventory_line__sample_item__sample_request",
        "location",
        "location__zone",
        "location__zone__warehouse",
        "supplier",
        "unit",
        "received_by_employee",
        "submitted_by_employee",
        "confirmed_by_employee",
    )
