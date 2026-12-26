"""仓库按生产任务收货，正式采购与仓库直收共用一份材料及到货汇总。"""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Exists, Max, OuterRef, Prefetch, Q

from apps.procurement.models import PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, PurchaseReturn, PurchaseReturnStatus
from apps.procurement.selectors import purchase_line_products
from apps.procurement.services import purchasable_task_statuses
from apps.procurement.tracking_selectors import VALID_PURCHASE_STATUSES
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct

from .direct_receipt_sources import add_saved_sources, sources_by_task
from .direct_receipt_totals import _identity, expected_quantity, resupply_line_ids
from .direct_receiving import _by_roots
from .models import MaterialInboundLine, PURCHASE_RECEIVING_SECTION_NAMES
from .pipe_receipt_basis import is_root_receipt, root_receipt_line_ids
from .purchase_receiving_sections import receiving_lines_in_scope, with_receiving_section
from .selectors import (_inbound_product_summary, material_inbound_order_totals,
                        procurement_inbound_supplier_summaries, recorded_material_totals)
from .task_receipts import task_receipt_activity
from .workflow import purchase_inbound_workflow_status, purchase_receiving_status


DIRECT = PurchaseOrderStatus.RECEIPT_ONLY


def _task_orders(task_ids, sections, keyword):
    tasks = ProductionTask.objects.filter(pk__in=task_ids)
    lines = with_receiving_section(receiving_lines_in_scope(PurchaseOrderLine.objects.all(), sections))
    orders = PurchaseOrder.objects.filter(source_type='PRODUCTION', archived_at__isnull=True,
                                          status__in=(*VALID_PURCHASE_STATUSES, DIRECT))
    # 只在已确认采购或实际直收后出现在首页。按任务定位，关键词不截断其他材料。
    if sections is not None:
        orders = orders.filter(Exists(lines.filter(purchase_order_id=OuterRef('pk'))))
    tasks = tasks.filter(Exists(orders.filter(production_task_id=OuterRef('pk'))))
    if keyword:
        # 搜索只定位任务。命中某一个批次时，仍读取整个任务的可见明细。
        match = (Q(order_number__icontains=keyword) | Q(purchase_group__group_number__icontains=keyword)
                 | Q(Exists(lines.filter(purchase_order_id=OuterRef('pk'), supplier_name_snapshot__icontains=keyword))))
        receipts = receiving_lines_in_scope(MaterialInboundLine.objects.all(), sections,
                                             order_field='inbound__purchase_order')
        match |= Q(Exists(receipts.filter(inbound__purchase_order_id=OuterRef('pk'),
                                         inbound__inbound_number__icontains=keyword)))
        tasks = tasks.filter(Q(task_number__icontains=keyword) | Q(order_number__icontains=keyword)
                             | Q(Exists(orders.filter(production_task_id=OuterRef('pk')).filter(match))))
    tasks = list(tasks.annotate(last_activity=Max(
        'purchase_orders__updated_at', filter=Q(purchase_orders__archived_at__isnull=True,
            purchase_orders__status__in=(*VALID_PURCHASE_STATUSES, DIRECT)),
    )).order_by('-last_activity', '-pk')[:500])
    grouped = defaultdict(list)
    for order in orders.filter(production_task__in=tasks).prefetch_related(
            Prefetch('lines', queryset=lines)).order_by('created_at', 'pk'):
        grouped[order.production_task_id].append(order)
    return tasks, grouped


def _materials(sources, orders, roots):
    # 保留历史已收而后来换料的行。旧实称公斤与点根的管材不能合成一个数量。
    materials = {}
    for source in sources:
        by_roots = _by_roots(source)
        key = source['line_key']
        demand = source['suggested_bar_count'] if by_roots else source['required_quantity']
        materials[key, by_roots] = dict(source=source, key=key, section=source['receiving_section'],
            roots=by_roots, demand=Decimal(demand) if demand is not None else None, purchased=None, lines=[])
    for order in orders:
        for line in order.lines.all():
            if order.status != DIRECT and not line.actual_purchase_quantity:
                continue
            key = _identity(line) or str(line.pk)
            by_roots = is_root_receipt(line) if order.status == DIRECT else line.pk in roots
            if (key, by_roots) not in materials:
                materials[key, by_roots] = dict(source=None, key=key + ('-roots' if by_roots else '-unit'),
                    section=line.receiving_section, roots=by_roots, demand=None, purchased=None, lines=[])
            item = materials[key, by_roots]
            item['lines'].append(line)
            if order.status != DIRECT:
                quantity = line.actual_bar_count if by_roots else line.actual_purchase_quantity
                item['purchased'] = (item['purchased'] or Decimal(0)) + quantity
    return list(materials.values())


def _progress(materials, recorded):
    remaining = 0
    fractions = []
    for item in materials:
        if item['purchased']:
            # 仓库只核对同物料同供应商的累计净收货。多到的量可抵该供应商后续的采购。
            ordered = defaultdict(Decimal)
            received = defaultdict(Decimal)
            for line in item['lines']:
                if line.purchase_order.status != DIRECT:
                    ordered[line.supplier_id] += line.actual_bar_count if item['roots'] else line.actual_purchase_quantity
                received[line.supplier_id] += recorded.get(line.pk, 0)
            covered = sum(min(target, received[supplier]) for supplier, target in ordered.items())
            fractions.append(covered / item['purchased'])
        elif item['demand']:
            received = sum(recorded.get(line.pk, 0) for line in item['lines'])
            fractions.append(min(Decimal(1), received / item['demand']))
        else:
            continue
        remaining += fractions[-1] < 1
    percent = None
    if fractions:
        avg = (sum(fractions) * 100 / len(fractions)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)
        percent = str(min(avg, Decimal('99.9'))) if remaining else '100.0'
    return remaining, percent


def _pending_suppliers(materials, recorded, resupply):
    """还有货没到齐的供应商。仓管看这一列就知道这张单还在等谁的货；采购已经结案的单不再等。"""
    names = {}
    for item in materials:
        if not item['purchased']:
            continue
        ordered, received, labels = defaultdict(Decimal), defaultdict(Decimal), {}
        for line in item['lines']:
            arrived = recorded.get(line.pk, 0)
            if line.purchase_order.status != DIRECT:
                quantity = line.actual_bar_count if item['roots'] else line.actual_purchase_quantity
                ordered[line.supplier_id] += expected_quantity(line, quantity, arrived, resupply)
                labels[line.supplier_id] = line.supplier_name_snapshot
            received[line.supplier_id] += arrived
        for supplier, target in ordered.items():
            if received[supplier] < target:
                names.setdefault(supplier, labels[supplier])
    return list(names.values())


def _products(materials, products):
    ids = set()
    for item in materials:
        if item['source']:
            for part in item['source']['source_contributions']:
                ids.add(str(part['product_line_id']))
                ids.update(map(str, part.get('packaging_product_ids', [])))
        for line in item['lines']:
            ids.update(str(pid) for pid, *_ in purchase_line_products(line))
    return [_inbound_product_summary(p.pk, p.product_name_snapshot, p.specification_snapshot,
                                     p.item_number_snapshot, p.color_name_snapshot, p.material_snapshot)
            for p in products if str(p.pk) in ids]


def _summary(task, orders, materials, products, recorded, totals, returns, activity, resupply):
    remaining, percent = _progress(materials, recorded)
    supplier_lines = [line for item in materials for line in item['lines'] if line.purchase_order.status != DIRECT]
    known = {line.supplier_id for line in supplier_lines}
    supplier_lines.extend(line for item in materials for line in item['lines']
                          if line.purchase_order.status == DIRECT and line.supplier_id not in known)
    suppliers = procurement_inbound_supplier_summaries(supplier_lines)
    currencies = {o.currency_code_snapshot for o in orders if o.status != DIRECT}
    if len(currencies) > 1:
        for supplier in suppliers:
            supplier['total_amount'] = None
    records = [totals[o.pk] for o in orders if o.pk in totals]
    pending = sum(row['pending_count'] for row in records)
    confirmed = sum(row['confirmed_count'] for row in records)
    has_received = any(recorded.get(line.pk, 0) > 0 for item in materials for line in item['lines'])
    # 这里累计的是原始收货单，不再把上面分摊给采购批次的量加一次。
    units = {'根' if item['roots'] else line.source_unit_text for item in materials for line in item['lines']}
    units = {'kg' if u.upper() in {'千克', '公斤', 'KG'} else u for u in units}
    unit = next(iter(units), '') if len(units) < 2 else 'MIXED'
    def total(field):
        values = [row[field] for row in records]
        return None if None in values else f'{sum(values):.4f}'
    statuses = {status for o in orders for status in returns[o.pk]}
    state = next((s for s in (PurchaseReturnStatus.QUALITY_GENERATED, PurchaseReturnStatus.PROCUREMENT_CONFIRMED,
                              PurchaseReturnStatus.COMPLETED) if s in statuses), 'NONE')
    workflow, display = purchase_inbound_workflow_status(
        order_status=PurchaseOrderStatus.PURCHASING, has_lines=bool(materials), has_remaining_lines=bool(remaining),
        pending_quality_count=pending, received_quantity=int(has_received), return_status=state)
    status = purchase_receiving_status(line_count=len(materials), remaining_line_count=remaining,
        has_received=has_received, has_pending_quality=bool(pending),
        has_open_return=state in (PurchaseReturnStatus.QUALITY_GENERATED, PurchaseReturnStatus.PROCUREMENT_CONFIRMED))
    available = {item['section'] for item in materials if item['source']}
    if task.archived_at or task.status not in purchasable_task_statuses():
        available.clear()
    updates = [o.updated_at for o in orders]
    if activity:
        updates.append(activity["latest"])
    return dict(
        id=task.pk, task_receipts=True, production_task_number=task.task_number, source_number=task.task_number,
        source_type='PRODUCTION', sales_order_number=task.order_number, order_number='', batch_number=None,
        product_summary=_products(materials, products), supplier_summary=suppliers,
        supplier_names=[s['supplier_name'] for s in suppliers], pending_suppliers=_pending_suppliers(materials, recorded, resupply),
        currency_code=next(iter(currencies)) if len(currencies)==1 else '',
        line_count=len(materials), remaining_line_count=remaining, receipt_progress_percent=percent,
        receiving_sections=[{'id': key, 'name': label} for key, label in PURCHASE_RECEIVING_SECTION_NAMES.items() if key in available],
        receipt_batch_count=activity["count"] if activity else 0,
        pending_quality_count=pending, confirmed_batch_count=confirmed, weight_unit=unit=='kg', quantity_unit=unit,
        received_quantity=None if unit=='MIXED' else total('received_weight_quantity' if unit=='kg' else 'received_quantity'),
        return_quantity=None if unit=='MIXED' else total('return_weight_quantity' if unit=='kg' else 'return_quantity'),
        received_weight_quantity=total('received_weight_quantity'), return_weight_quantity=total('return_weight_quantity'),
        receiving_status=status, workflow_status=workflow, workflow_status_display=display, return_status=state,
        updated_at=max(updates, default=task.updated_at),
    )


def inbound_task_rows(task_ids, sections, keyword='', *, detail=False):
    tasks, grouped = _task_orders(task_ids, sections, keyword)
    if not tasks:
        return []
    ids = [t.pk for t in tasks]
    sources, issues = sources_by_task(ids, sections)
    orders = [order for rows in grouped.values() for order in rows]
    lines = [line for order in orders for line in order.lines.all()]
    roots = root_receipt_line_ids(lines)
    add_saved_sources(sources, lines, roots)
    recorded = recorded_material_totals([line.pk for line in lines])
    resupply = resupply_line_ids(lines)
    products = defaultdict(list)
    for product in ProductionTaskProduct.objects.filter(production_task_id__in=ids).order_by('line_number'):
        products[product.production_task_id].append(product)
    order_ids = [order.pk for order in orders]
    visible = receiving_lines_in_scope(MaterialInboundLine.objects.all(), sections, order_field='inbound__purchase_order')
    return_rows = PurchaseReturn.objects.filter(purchase_order_id__in=order_ids)
    if sections is not None:
        return_rows = return_rows.filter(Exists(visible.filter(purchase_return_line__return_order_id=OuterRef('pk'))))
    totals = material_inbound_order_totals(order_ids, receipt_lines=visible if sections is not None else None)
    updates = task_receipt_activity(visible, order_ids)
    returns = defaultdict(set)
    for order_id, state in return_rows.values_list('purchase_order_id', 'status'):
        returns[order_id].add(state)
    result = []
    for task in tasks:
        orders = grouped[task.pk]
        # 单张旧采购若没有可用的 BOM 来源，保留原单的冻结材料及原收货入口。
        if not sources[task.pk] and len(orders) == 1 and orders[0].status != DIRECT:
            continue
        items = _materials(sources[task.pk], orders, roots)
        if not items and not issues[task.pk]:
            continue
        row = _summary(task, orders, items, products[task.pk], recorded, totals, returns, updates.get(task.pk), resupply)
        if detail:
            from .inbound_task_detail import task_detail
            row.update(materials=items, warnings=issues[task.pk])
            return [task_detail(task, orders, sections, row)]
        result.append(row)
    return result
