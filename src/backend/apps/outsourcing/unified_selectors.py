"""委外统一列表：先按原权限合并分页，再批量读取当页摘要。"""

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import has_legacy_permission
from apps.access_control.sales_policy import access_for
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.db.models import Case, CharField, Exists, F, OuterRef, Prefetch, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from rest_framework import serializers

from .models import (
    TubeOutsourcingAction, TubeOutsourcingLine, TubeOutsourcingInput, TubeOutsourcingMaterial, TubeOutsourcingOrder,
    TubeOutsourcingReceipt, TubeOutsourcingReceiptLine,
)
from .tube_selectors import saved_orders_for_permission
from .tube_prices import part_plan_figures, planned_amount
from .warehouse_access import DISPATCH_PERMISSION, RETURN_PERMISSION, warehouse_tube_orders


VIEW_PERMISSION = "outsourcing.view_outsourcingorder"
SOURCE_LABELS = {"RAW_PIPE": "原材料", "PUBLIC_SEMI": "未喷塑半成品", "TUBE_METAL": "未入库半成品",
                 "PUBLIC_CUTTING": "已入库裁片半成品", "SEWING": "未入库车缝完成件",
                 "CUTTING": "车间裁片直发", "PUBLIC_PIECE": "裁片库存", "PUBLIC_PART": "车缝部位库存",
                 "PROCESSOR": "加工点发出"}
SOURCE_GROUP_LABELS = {"RAW": "原材料", "TUBE_PUBLIC": "未喷塑半成品", "TUBE_METAL": "未入库半成品",
                       "CUTTING": "车间裁片直发", "PUBLIC_PIECE": "裁片库存", "PUBLIC_PART": "车缝部位库存",
                       "CUTTING_PUBLIC": "已入库裁片半成品", "SEWING": "未入库车缝完成件", "PROCESSOR": "加工点发出"}
SOURCE_GROUP_KINDS = {"RAW": ("RAW_PIPE",), "TUBE_PUBLIC": ("PUBLIC_SEMI",),
                      "CUTTING": ("CUTTING",), "PUBLIC_PIECE": ("PUBLIC_PIECE",), "PUBLIC_PART": ("PUBLIC_PART",),
                      "CUTTING_PUBLIC": ("PUBLIC_CUTTING",), "SEWING": ("SEWING",), "PROCESSOR": ("PROCESSOR",),
                      "TUBE_METAL": ("TUBE_METAL",)}
TUBE_STATUS_LABELS = {"PENDING_DISPATCH": "待外发", "PROCESSING": "加工中", "COMPLETED": "已结束", "CANCELLED": "已取消"}


class UnifiedOrderFilters(serializers.Serializer):
    warehouse_stage = serializers.ChoiceField(required=False, choices=['all'])
    search = serializers.CharField(required=False, allow_blank=True, max_length=200)
    status = serializers.ChoiceField(required=False, allow_blank=True, choices=list(TUBE_STATUS_LABELS))
    source_kind = serializers.ChoiceField(required=False, allow_blank=True, choices=list(SOURCE_LABELS))
    source_group = serializers.ChoiceField(required=False, allow_blank=True, choices=list(SOURCE_GROUP_LABELS))
    craft_id = serializers.UUIDField(required=False)
    factory_id = serializers.UUIDField(required=False)
    production_task_id = serializers.UUIDField(required=False)
    product_line_id = serializers.UUIDField(required=False)


def workshop_regular_access(request):
    return workshop_list_access(request, VIEW_PERMISSION)


def workshop_list_access(request, permission):
    if not has_permission(request, permission):
        return False
    access = access_for(request)
    scopes = access['actions'].get(permission, {}).get('scopes', [])
    return access['is_superuser'] or set(scopes) != {'FOLLOWED'} or has_legacy_permission(request, permission)


def unified_order_sources(request, filters, *, workshop_list=False):
    """返回统一列表使用的授权外发单查询，供列表和只读统计共用。"""
    warehouse = filters.get('warehouse_stage') == 'all'
    printing = workshop_list and not warehouse and has_permission(request, CUT_PIECE_PRINTING)
    regular = warehouse or (workshop_regular_access(request) if printing else request.user.has_perm(VIEW_PERMISSION))
    tube_orders = TubeOutsourcingOrder.objects.none()
    detail_access = Value('TUBE', output_field=CharField())
    if getattr(settings, 'TUBE_OUTSOURCING_ENABLED', False):
        if regular:
            tube_orders = warehouse_tube_orders(request) if warehouse else saved_orders_for_permission(request)
        if printing:
            print_orders = saved_orders_for_permission(request, CUT_PIECE_PRINTING)
            detail_access = Case(When(pk__in=tube_orders.values('pk'), then=Value('TUBE')),
                                 default=Value('CUT_PIECE_PRINTING'), output_field=CharField())
            tube_orders = TubeOutsourcingOrder.objects.filter(Q(pk__in=tube_orders.values('pk')) | Q(pk__in=print_orders.values('pk')))
    return _tube_candidates(request, filters, queryset=tube_orders, detail_access=detail_access)


def unified_order_candidates(request, filters):
    """只选择排序和定位列；统一计数、排序和分页。"""
    tubes = unified_order_sources(request, filters, workshop_list=True)
    fields = ("id", "updated_at", "record_type", "unified_source", "unified_access")
    return tubes.order_by().values(*fields).distinct().order_by("-updated_at", "-id")


def _tube_candidates(request, filters, *, queryset, detail_access=None):
    tubes = queryset.filter(plan__isnull=True).annotate(
        record_type=Value("TUBE", output_field=CharField()),
        unified_access=detail_access if detail_access is not None else Value('TUBE', output_field=CharField()),
        unified_source=Case(When(source_kind="METAL", then=Value("TUBE_METAL")),
                            default=F("source_kind"), output_field=CharField()),
    )
    authorized = tubes
    for key in ("craft_id", "product_line_id"):
        if filters.get(key):
            tubes = tubes.filter(**{key: filters[key]})
    if filters.get("production_task_id"):
        tubes = tubes.filter(product_line__production_task_id=filters["production_task_id"])
    if filters.get("source_kind"):
        tubes = tubes.filter(unified_source=filters["source_kind"])
    if filters.get("source_group"):
        tubes = tubes.filter(unified_source__in=SOURCE_GROUP_KINDS[filters["source_group"]])
    if filters.get("factory_id"):
        internal = (Q(source_snapshot__sewing_part_assignments__internal__contains=[{'factory_id': str(filters['factory_id'])}])
                    if filters.get('warehouse_stage') != 'all' else Q(pk__in=[]))
        tubes = tubes.filter(internal | Q(lines__factory_id=filters["factory_id"])
                             | Q(materials__factory_id=filters["factory_id"])
                             | (Q(is_plan=True, dispatch_batches__status__in=['PROCESSING', 'COMPLETED'],
                                  dispatch_batches__actions__kind='DISPATCH') &
                                (Q(dispatch_batches__lines__factory_id=filters['factory_id']) |
                                 Q(dispatch_batches__materials__factory_id=filters['factory_id'])))).distinct()
    keyword = filters.get("search", "")
    if keyword:
        search = (Q(sewing_group__isnull=True, order_number__icontains=keyword)
                  | Q(sewing_group__order_number__icontains=keyword)
                  | Q(bom__product_color_name_snapshot__icontains=keyword)
                  | Q(bom__product_color_code_snapshot__icontains=keyword)
                  | Q(schedule_product__schedule__schedule_number__icontains=keyword)
                  | Q(product_line__production_task__task_number__icontains=keyword))
        for field in ("product_name", "product_number", "item_number", "color_name"):
            search |= Q(**{f"schedule_product__product_snapshot__{field}__icontains": keyword})
            search |= Q(schedule_product__isnull=True, **{f"product_line__{field}_snapshot__icontains": keyword})
        tubes = tubes.filter(search)
    # 先用各产品匹配筛选，再从岗位可见成员中选择一个入口，分页前每组只有一行。
    group_key = Coalesce('sewing_group_id', 'pk')
    matched_keys = tubes.annotate(group_key=group_key).order_by().values('group_key')
    visible = authorized.annotate(group_key=group_key)
    representative = visible.filter(group_key=OuterRef('group_key')).order_by(
        F('sewing_group_id').asc(nulls_first=True), 'product_line__line_number', 'pk')
    result = visible.filter(group_key__in=matched_keys, pk=Subquery(representative.values('pk')[:1]))
    status = filters.get('status')
    if status:
        different_state = Exists(visible.filter(group_key=OuterRef('group_key')).exclude(status=OuterRef('status')))
        if status == 'PROCESSING':
            return result.filter(Q(status=status) | different_state)
        return result.filter(status=status).filter(~different_state)
    return result


def _decimal(value):
    return format(Decimal(value).normalize(), "f")


def _quantities(group):
    return [{"quantity": _decimal(quantity), "unit": unit} for unit, quantity in sorted(group.items())]


def _base_row(order, record_type, source_kind, detail_access):
    return {
        "id": str(order.pk), "row_key": f"{record_type}:{order.pk}", "record_type": record_type,
        "source_kind": source_kind, "source_label": SOURCE_LABELS[source_kind], "detail_access": detail_access,
        "source_group": next(group for group, kinds in SOURCE_GROUP_KINDS.items() if source_kind in kinds),
        "order_number": order.order_number,
        "schedule_id": "", "schedule_number": "", "production_task_number": "", "craft": {"id": "", "name": ""},
        "delivery_date": None, "status": order.status,
        "status_display": TUBE_STATUS_LABELS.get(order.status, order.status),
        "product": {}, "product_count": 0, "processing_count": 0, "returned_processing_count": None,
        "factory_names": [], "factory_count": 0, "planned_amount": None,
        "factory_allocated_quantity": None, "factory_allocated_unit": None, "factory_allocation_count": None,
        "factory_returned_quantity": None, "factory_remaining_quantity": None,
        "dispatched_quantities": [], "returned_quantities": [], "updated_at": order.updated_at,
    }


def _tube_rows(candidates, filters):
    """当页冻结摘要；查询次数不随单数变化，不读取当前BOM、报工或来源额度。"""
    if not candidates:
        return {}, {}
    sources = {row["id"]: row["unified_source"] for row in candidates}
    access = {row['id']: row['unified_access'] for row in candidates}
    orders = TubeOutsourcingOrder.objects.filter(pk__in=sources).select_related(
        "schedule_product__schedule", "product_line__production_task", "craft", "sewing_group",
    ).prefetch_related(
        Prefetch("lines", queryset=TubeOutsourcingLine.objects.order_by("created_at", "id")),
        Prefetch("materials", queryset=TubeOutsourcingMaterial.objects.order_by("created_at", "id"), to_attr="list_materials"),
        Prefetch("actions", queryset=TubeOutsourcingAction.objects.all(), to_attr="list_actions"),
    )
    receipts = {receipt.order_id: receipt for receipt in TubeOutsourcingReceipt.objects.filter(order_id__in=sources)
        .prefetch_related(Prefetch("lines", queryset=TubeOutsourcingReceiptLine.objects.all(), to_attr="list_lines"))}
    factory_id, rows = str(filters.get("factory_id", "")), {}
    orders = list(orders)
    from .plan_selectors import plan_quantities
    totals = plan_quantities(order for order in orders if order.is_plan)
    plan_factories = defaultdict(dict)
    for model in (TubeOutsourcingLine, TubeOutsourcingInput, TubeOutsourcingMaterial):
        for value in model.objects.filter(order__plan_id__in=totals,
                order__status__in=['PROCESSING', 'COMPLETED'], order__actions__kind='DISPATCH').values(
                    'order__plan_id', 'factory_id', 'snapshot__factory_name').distinct():
            plan_factories[str(value['order__plan_id'])][str(value['factory_id'])] = value['snapshot__factory_name'] or ''
    for order in orders:
        order.list_lines = list(order.lines.all())
        row = _base_row(order, "TUBE", sources[order.pk], access[order.pk])
        row['order_number'] = order.public_order_number
        from .tube_kinds import output_unit
        unit = output_unit(order.source_kind)
        lines = [line for line in order.list_lines if order.is_plan or not factory_id or str(line.factory_id) == factory_id]
        materials = [material for material in order.list_materials
                     if order.is_plan or not factory_id or str(material.factory_id) == factory_id]
        factories = {}
        for line in [*lines, *materials]:
            snapshot = line.snapshot if isinstance(line.snapshot, dict) else {}
            factories[str(line.factory_id)] = snapshot.get("factory_name", "")
        internal_parts = []
        if order.is_plan:
            factories.update(plan_factories[str(order.pk)])
            if filters.get('warehouse_stage') != 'all':
                internal_parts = order.source_snapshot.get('sewing_part_assignments', {}).get('internal', [])
                for part in internal_parts:
                    factories[part['factory_id']] = part['factory_name']
            for material in order.source_snapshot.get('planned_materials', []):
                factories[str(material['factory_id'])] = material.get('factory_name', '')
        product = (order.schedule_product.product_snapshot if order.schedule_product_id else {
            field: getattr(order.product_line, f"{field}_snapshot")
            for field in ("product_name", "product_number", "item_number", "color_name")})
        product = product if isinstance(product, dict) else {}
        row.update(
            is_plan=order.is_plan,
            part_flow=bool(order.source_snapshot.get('part_flow')),
            fees_deferred=bool(order.source_snapshot.get('fees_deferred')),
            schedule_id=str(order.schedule_product.schedule_id) if order.schedule_product_id else "",
            schedule_number=order.schedule_product.schedule.schedule_number if order.schedule_product_id else "",
            production_task_number=order.product_line.production_task.task_number,
            product={**{field: product.get(field, "") for field in ("product_name", "product_number", "item_number", "color_name")},
                     "material": product.get("material", order.product_line.material_snapshot)},
            product_count=1, craft={"id": str(order.craft_id), "name": order.craft.name},
            delivery_date=order.expected_return_date, processing_count=len(lines),
            factory_names=sorted(factories.values()), factory_count=len(factories),
            planned_amount=planned_amount(lines),
            receipt_state="MISSING" if order.status == "COMPLETED" else "NOT_RECEIVED", shortage_quantities=[],
        )
        if factory_id and not order.is_plan:
            row["factory_allocation_count"] = len(lines) + len(materials)
        if order.is_plan:
            summary = totals[str(order.pk)]['summary']
            completed_label = '交付达标' if order.source_snapshot.get('screen_print_pieces') else '入库达标'
            row.update(plan_summary=summary,
                dispatched_quantities=[{'quantity': summary['dispatched_quantity'], 'unit': unit}],
                returned_quantities=[{'quantity': summary['received_quantity'], 'unit': unit}],
                receipt_state='RECORDED' if Decimal(summary['received_quantity']) > 0 else 'NOT_RECEIVED',
                status_display=completed_label if order.status == 'COMPLETED' else row['status_display'])
            if order.source_snapshot.get('part_flow'):
                row.update(part_plan_figures(summary['quantity_totals'], row['planned_amount'], internal_parts))
                if order.source_snapshot.get('sewing_part_assignments', {}).get('has_external') is False and order.status != 'CANCELLED':
                    row['status_display'] = '本厂车缝'
                row['dispatched_quantities'] = ([{'quantity': value['dispatched_quantity'], 'unit': value['unit']}
                    for value in summary['input_totals']] if order.source_snapshot.get('sewing_inputs') else [
                        {'quantity': value['dispatched_quantity'], 'unit': value['unit']} for value in summary['quantity_totals']])
                row['returned_quantities'] = [{'quantity': value['received_quantity'], 'unit': value['unit']}
                    for value in summary['quantity_totals']]
            rows[row['row_key']] = row
            continue
        actions = {action.kind: action for action in order.list_actions}
        dispatch = actions.get("DISPATCH")
        # 状态或保存数量不能单独证明实发；先核对整单动作，再按厂投影冻结明细。
        valid_dispatch = (bool(order.list_lines) and dispatch is not None and "CANCEL" not in actions
                          and isinstance(dispatch.snapshot, dict)
                          and dispatch.snapshot.get("quantity") == sum(line.quantity for line in order.list_lines))
        if valid_dispatch:
            quantities = defaultdict(Decimal)
            if lines:
                quantities[unit] += sum(line.quantity for line in lines)
            for material in materials:
                quantities[material.snapshot.get('unit', '')] += material.quantity
            row["dispatched_quantities"] = _quantities(quantities)
        receipt = receipts.get(order.pk)
        if receipt is not None:
            receipt_lines = {line.order_line_id: line for line in receipt.list_lines}
            valid_receipt = (valid_dispatch and order.status == "COMPLETED"
                and len(receipt_lines) == len(order.list_lines)
                and all(line.pk in receipt_lines
                    and receipt_lines[line.pk].dispatched_quantity == line.quantity
                    and 0 <= receipt_lines[line.pk].received_quantity
                    and receipt_lines[line.pk].shortage_quantity == max(line.quantity - receipt_lines[line.pk].received_quantity, 0)
                    for line in order.list_lines))
            row["receipt_state"] = "RECORDED" if valid_receipt else "MISSING"
            if valid_receipt:
                received = sum(receipt_lines[line.pk].received_quantity for line in lines)
                shortage = sum(receipt_lines[line.pk].shortage_quantity for line in lines)
                row.update(returned_quantities=[{"quantity": str(received), "unit": unit}] if lines else [],
                           shortage_quantities=[{"quantity": str(shortage), "unit": unit}] if lines else [])
                if factory_id:
                    row["factory_returned_quantity"] = str(received)
        rows[row["row_key"]] = row
    return rows, totals


def _grouped_tube_rows(request, candidates, filters):
    from .plan_selectors import sewing_dispatch_progress
    from .sewing_groups import sewing_product_summary, visible_group_plans
    if not candidates:
        return {}
    by_id = {row['id']: row for row in candidates}
    selected = TubeOutsourcingOrder.objects.filter(pk__in=by_id).filter(
        Q(sewing_group__isnull=False) | Exists(TubeOutsourcingOrder.objects.filter(sewing_group_id=OuterRef('pk'))))
    groups = {root or pk: by_id[pk] for pk, root in selected.values_list('pk', 'sewing_group_id')}
    if not groups:
        rows, _ = _tube_rows(candidates, filters)
        return rows
    visible = visible_group_plans(request)
    printing_groups = [pk for pk, row in groups.items() if row['unified_access'] == 'CUT_PIECE_PRINTING']
    if printing_groups:
        printed = visible_group_plans(request, CUT_PIECE_PRINTING).filter(
            Q(pk__in=printing_groups) | Q(sewing_group_id__in=printing_groups))
        visible = TubeOutsourcingOrder.objects.filter(Q(pk__in=visible.values('pk')) | Q(pk__in=printed.values('pk')))
    members = visible.filter(Q(pk__in=groups) | Q(sewing_group_id__in=groups)
        ).select_related('bom', 'sewing_group', 'product_line').order_by('product_line__line_number', 'pk')
    grouped = defaultdict(list)
    for member in members:
        root_id = member.sewing_group_id or member.pk
        grouped[root_id].append(member)
        by_id[member.pk] = dict(groups[root_id], id=member.pk)
    rows, plans = _tube_rows(list(by_id.values()), filters)
    for root_id, products in grouped.items():
        representative = rows[f"TUBE:{groups[root_id]['id']}"]
        items = [rows[f'TUBE:{product.pk}'] for product in products]
        # 合单计算期间，每款的原始摘要保持独立。
        representative = representative.copy()
        rows[representative['row_key']] = representative
        product_summaries = []
        for product, item in zip(products, items):
            quantities = item['plan_summary']['quantity_totals']
            planned = [{'unit': amount['unit'], 'quantity': amount['planned_quantity']}
                       for amount in quantities]
            summary = {**sewing_product_summary(product),
                'planned_quantities': planned, 'dispatched_quantities': item['dispatched_quantities'],
                'returned_quantities': item['returned_quantities']}
            if product.source_snapshot.get('screen_print_pieces'):
                summary['receivable_quantities'] = [{'unit': amount['unit'], 'quantity': amount['receivable_quantity']}
                                                    for amount in quantities]
            product_summaries.append(summary)
        representative.update(sewing_group_id=str(root_id), sewing_products=product_summaries,
            product_count=len(products), processing_count=sum(row['processing_count'] for row in items),
            factory_names=sorted({name for row in items for name in row['factory_names']}))
        representative['factory_count'] = len(representative['factory_names'])
        amounts = [row['planned_amount'] for row in items]
        representative['planned_amount'] = str(sum(Decimal(amount) for amount in amounts)) if all(
            amount is not None for amount in amounts) else None
        fields = ['dispatched_quantities', 'returned_quantities']
        if representative['part_flow']:
            fields.append('bom_quantities')
            representative['dispatch_required'] = any(row['dispatch_required'] for row in items)
            representative['fees_deferred'] = any(row['fees_deferred'] and row['planned_amount'] is None for row in items)
            if representative['dispatch_required'] and representative['status_display'] == '本厂车缝':
                representative['status_display'] = next(row['status_display'] for row in items if row['dispatch_required'])
        for field in fields:
            quantities = defaultdict(Decimal)
            for row in items:
                for value in row[field]:
                    quantities[value['unit']] += Decimal(value['quantity'])
            representative[field] = _quantities(quantities)
        states = {product.status for product in products}
        if len(states) > 1:
            representative.update(status='PROCESSING', status_display='加工中')
        if any(row['receipt_state'] == 'RECORDED' for row in items):
            representative['receipt_state'] = 'RECORDED'
        summaries = [row['plan_summary'] for row in items]
        targets = defaultdict(lambda: defaultdict(Decimal))
        for summary in summaries:
            for amount in summary['quantity_totals']:
                for key, quantity in amount.items():
                    if key != 'unit':
                        targets[amount['unit']][key] += Decimal(quantity)
        totals = [{'unit': unit, **{key: str(value) for key, value in values.items()}}
                  for unit, values in sorted(targets.items())]
        amount = totals[0] if len(totals) == 1 else {}
        target = Decimal(amount.get('bom_quantity', 0))
        covered = sum(Decimal(summary['bom_quantity']) * Decimal(str(summary['receipt_progress'])) for summary in summaries
                      if summary['receipt_progress'] is not None)
        inputs = [{'unit': value['unit'], 'dispatched_quantity': value['quantity']} for value in representative['dispatched_quantities']]
        if products[0].source_snapshot.get('sewing_inputs'):
            dispatch_progress = sewing_dispatch_progress(plans[str(p.pk)]['sewing_dispatch_basis'] for p in products)
            # 入库按外厂部位数加权，裁片用量和本厂部位均不参与。
            target = sum(Decimal(summary['bom_quantity']) for summary in summaries)
        else:
            dispatched = Decimal(amount.get('dispatched_quantity', 0))
            dispatch_progress = float(dispatched * 100 / target) if target and all(
                summary['dispatch_progress'] is not None for summary in summaries) else None
        representative['plan_summary'] = {'quantity_totals': totals, 'input_totals': inputs,
            'dispatch_progress': dispatch_progress,
            'receipt_progress': float(covered / target) if target else None,
            'dispatched_quantity': inputs[0]['dispatched_quantity'] if len(inputs) == 1 else None,
            **{key: amount.get(key) for key in ('bom_quantity', 'planned_quantity', 'received_quantity')},
            **{key: amount[key] for key in ('transferred_quantity', 'receivable_quantity') if key in amount}}
    return rows


def unified_order_rows(request, candidates, filters):
    all_rows = _grouped_tube_rows(request, [row for row in candidates if row["record_type"] == "TUBE"], filters)
    if filters.get('warehouse_stage') == 'all':
        _warehouse_actions(request, all_rows)
        for row in all_rows.values():
            if row.get('sewing_products'):
                row['warehouse_actions'] = sorted({action for member in row['sewing_products']
                    for action in all_rows[f"TUBE:{member['id']}"]['warehouse_actions']})
    return [all_rows[f"{row['record_type']}:{row['id']}"] for row in candidates]


def _warehouse_actions(request, rows):
    """按钮同时满足动作的数据范围和当前状态；写接口仍复核库存及并发。"""
    tube_ids = [row['id'] for row in rows.values() if row['record_type'] == 'TUBE']
    allowed = {}
    allowed[('TUBE', 'dispatch')] = set(map(str, warehouse_tube_orders(request, DISPATCH_PERMISSION).filter(
        Q(status='PENDING_DISPATCH') | Q(is_plan=True, status__in=['PROCESSING', 'COMPLETED']),
        pk__in=tube_ids).values_list('pk', flat=True)))
    receivable = warehouse_tube_orders(request, RETURN_PERMISSION).filter(pk__in=tube_ids, status='PROCESSING').filter(
        Exists(TubeOutsourcingAction.objects.filter(order_id=OuterRef('pk'), kind='DISPATCH')),
        ~Exists(TubeOutsourcingAction.objects.filter(order_id=OuterRef('pk'), kind='CANCEL')),
        ~Exists(TubeOutsourcingReceipt.objects.filter(order_id=OuterRef('pk'))),
    )
    allowed[('TUBE', 'return')] = set(map(str, receivable.values_list('pk', flat=True)))
    allowed[('TUBE', 'return')].update(map(str, warehouse_tube_orders(request, RETURN_PERMISSION).filter(
        pk__in=tube_ids, is_plan=True, status__in=['PENDING_DISPATCH', 'PROCESSING', 'COMPLETED']).values_list('pk', flat=True)))
    for row in rows.values():
        row['warehouse_actions'] = [action for action in ('dispatch', 'return')
            if row['id'] in allowed.get((row['record_type'], action), set())
            and not (row['record_type'] == 'TUBE' and action == 'return' and row.get('receipt_state') == 'MISSING')]
