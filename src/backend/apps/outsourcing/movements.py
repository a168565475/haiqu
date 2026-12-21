"""车缝、丝印按有效收发凭证显示实际物品和数量。"""
from decimal import Decimal
from itertools import chain

from django.conf import settings
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import filter_crafts
from apps.inventory.public_stock_mode import public_flow_enabled

from .models import TubeOutsourcingAction, TubeOutsourcingOrder, TubeOutsourcingReceiptLine, TubePlanReceiptLine
from .plan_models import SewingGroupRecord
from .movement_groups import grouped_movements, movement_source
from .sewing_tracking import TRACKED_CRAFTS
from .tube_selectors import DISPATCH_PERMISSION, RETURN_PERMISSION, VIEW_PERMISSION, saved_orders_for_permission
from .unified_selectors import workshop_list_access
from .warehouse_access import warehouse_tube_orders


def _row(key, record, task_number, process, business_date, voucher_number, *,
         name, factory, quantity, unit, direct_transfer=False, source=None):
    return {
        "id": str(key), "created_at": record.created_at, "task_number": task_number,
        "process": process, "business_date": business_date, "voucher_number": voucher_number,
        "item_name": name, "factory_name": factory, "quantity": quantity, "unit": unit,
        "direct_transfer": direct_transfer, **(source or {}),
    }


def _tube_dispatches(roots):
    # 实发批次由原计划单的查看权限覆盖，独立单则检查自身权限。
    actions = TubeOutsourcingAction.objects.filter(
        Q(order__plan_id__in=roots.filter(is_plan=True).values("pk"))
        | Q(order_id__in=roots.filter(is_plan=False).values("pk")),
        kind="DISPATCH", order__is_plan=False, order__status__in=("PROCESSING", "COMPLETED"),
    ).select_related("order__product_line__production_task", "order__plan__product_line", "order__plan__sewing_group",
                     "order__sewing_group", "order__craft").prefetch_related(
        "order__inputs__factory", "order__lines__factory", "order__materials__factory", "order__materials__unit",
    ).order_by()
    for action in actions.iterator(chunk_size=200):
        order = action.order
        process = order.craft.outsourcing_code
        facts = (action, order.product_line.production_task.task_number, process,
                 action.actual_dispatch_date, order.order_number)
        uses_inputs = order.source_snapshot.get("sewing_inputs")
        for line in (order.inputs if uses_inputs else order.lines).all():
            yield _row(line.pk, *facts, name=line.snapshot.get("part_name") or "",
                       factory=line.snapshot.get("factory_name") or line.factory.name,
                       quantity=line.quantity, unit=line.snapshot.get("unit") or "",
                       source=movement_source(order.plan or order, order, line.factory_id, line.snapshot, "INPUT" if uses_inputs else "PART"),
                       direct_transfer=bool(uses_inputs and line.print_order_line_id))
        if process == "SEWING":
            for material in order.materials.all():
                snap = material.snapshot
                unit = snap.get("unit") or material.unit.unit_name
                key = f"{order.pk}:{material.bom_line_id}:{material.factory_id}:{unit}"
                yield _row(key, *facts, name=snap.get("name") or snap.get("part_name") or snap.get("material") or "",
                           factory=snap.get("factory_name") or material.factory.name,
                           source=movement_source(order.plan or order, order, material.factory_id, snap, "MATERIAL"),
                           quantity=material.quantity, unit=unit)


def _shared_dispatches(roots):
    # 共用辅料没有产品子凭证。沿用总单详情的授权工厂范围，不能给每个产品各记一遍。
    visible = {(group_id or pk, str(factory_id)): number for pk, group_id, factory_id, number in roots.filter(
        is_plan=True, craft__outsourcing_code="SEWING",
    ).values_list("pk", "sewing_group_id", "lines__factory_id", "product_line__production_task__task_number")}
    records = SewingGroupRecord.objects.filter(
        order_id__in={key[0] for key in visible}, kind="DISPATCH", voided_at__isnull=True,
    ).exclude(shared_materials=[]).select_related("order")
    for record in records:
        for material in record.shared_materials:
            scope = record.order_id, material["factory_id"]
            if scope not in visible:
                continue
            unit = material["unit"]
            key = f"shared:{record.pk}:{material['factory_id']}:{material['material_key']}:{unit}"
            yield _row(key, record, visible[scope], "SEWING", record.business_date, record.record_number,
                       name=material["name"], factory=material["factory_name"], unit=unit,
                       quantity=Decimal(material["quantity"]),
                       source={"order_number": record.order.order_number, "shared_color": material.get("color") or ""})


def _tube_receipts(roots):
    plans = TubePlanReceiptLine.objects.filter(receipt__order_id__in=roots.filter(is_plan=True).values("pk"),
                                               receipt__voided_at__isnull=True)
    final = TubeOutsourcingReceiptLine.objects.filter(
        receipt__order_id__in=roots.filter(is_plan=False, status="COMPLETED").values("pk"))
    for queryset in (plans, final):
        lines = queryset.filter(received_quantity__gt=0).select_related(
            "receipt__order__product_line__production_task", "receipt__order__sewing_group", "receipt__order__craft", "order_line__factory",
        ).order_by()
        for line in lines.iterator(chunk_size=500):
            receipt, ordered = line.receipt, line.order_line
            order = receipt.order
            yield _row(line.pk, receipt, order.product_line.production_task.task_number,
                       order.craft.outsourcing_code, receipt.receipt_date, receipt.receipt_number,
                       name=line.snapshot.get("part_name") or ordered.snapshot.get("part_name") or "",
                       unit=line.snapshot.get("unit") or ordered.snapshot.get("unit") or "",
                       factory=line.snapshot.get("factory_name") or ordered.snapshot.get("factory_name") or ordered.factory.name,
                       source=movement_source(order, receipt, ordered.factory_id, {**ordered.snapshot, **line.snapshot}, "PART"),
                       quantity=line.received_quantity)


def movement_rows(request, *, task_number, direction, process, by_task=False):
    warehouse_code = DISPATCH_PERMISSION if direction == "dispatch" else RETURN_PERMISSION
    regular = workshop_list_access(request, VIEW_PERMISSION)
    printing = has_permission(request, CUT_PIECE_PRINTING)
    warehouse = workshop_list_access(request, warehouse_code)
    if not (regular or printing or warehouse):
        raise PermissionDenied("当前账号没有此方向的外协收发查看权限。")

    processes = (process,) if process else TRACKED_CRAFTS
    tube_scope = Q(pk__in=[])
    if regular:
        orders = filter_crafts(saved_orders_for_permission(request), request, VIEW_PERMISSION)
        tube_scope |= Q(pk__in=orders.values("pk"))
    if printing:
        tube_scope |= Q(pk__in=saved_orders_for_permission(request, CUT_PIECE_PRINTING).values("pk"))
    if warehouse:
        tube_scope |= Q(pk__in=warehouse_tube_orders(request, warehouse_code).values("pk"))
    current = ()
    if settings.TUBE_OUTSOURCING_ENABLED and public_flow_enabled():
        roots = TubeOutsourcingOrder.objects.filter(
            tube_scope, plan__isnull=True, craft__outsourcing_code__in=processes,
            product_line__production_task__task_number__icontains=task_number,
        ).exclude(status="CANCELLED").order_by()
        current = _tube_dispatches(roots) if direction == "dispatch" else _tube_receipts(roots)
        if by_task and direction == "dispatch" and "SEWING" in processes:
            current = chain(current, _shared_dispatches(roots))
    # 同一凭证的同一物品可能分库区或品质保存；不同凭证始终分行。
    rows = {}
    for row in current:
        key = row["id"]
        if key in rows:
            rows[key]["quantity"] += row["quantity"]
        else:
            rows[key] = row
    results = grouped_movements(rows.values(), direction) if by_task else rows.values()
    return sorted(results, key=lambda row: (row["business_date"], row["created_at"], row["id"]), reverse=True)
