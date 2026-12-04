"""车缝合单的共有辅料只记任务和本次交接，库存身份来自可办理产品的 BOM。"""
from collections import defaultdict
from decimal import Decimal
from uuid import uuid4

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.inventory.models import MaterialStockMovement, PublicStockBalance, PublicStockMovement, WarehouseZone
from apps.inventory.public_stock_services import credit_public_stock, debit_public_stock
from apps.inventory.stock_services import credit_material_stock, debit_material_stock
from apps.material_issues.public_issue_services import _lock_public_issue_stock, _pool

from .models import OutsourcingFactory
from .services import _json_hash
from .source_access import require_source
from .tube_materials import _context
from .tube_selectors import DISPATCH_PERMISSION, source_factories, visible_products


GROUP_MATERIAL_SOURCE = 'SEWING_GROUP_MATERIAL_DISPATCH'
GROUP_MATERIAL_REVERSAL = 'SEWING_GROUP_MATERIAL_REVERSAL'
DISPLAY_FIELDS = ('material_number', 'name', 'specification', 'material', 'color', 'unit')


def group_material_options(plans, request):
    rows, facts = {}, {}
    eligible = visible_products(request, DISPATCH_PERMISSION, category='cutting').filter(
        schedule__production_task__status__in=['READY', 'IN_PRODUCTION'],
        crafts__craft_id=plans[0].craft_id, crafts__removed_at__isnull=True, crafts__craft_type_snapshot='EXTERNAL',
    ).values_list('pk', flat=True)
    product_ids = set(eligible.filter(pk__in=[plan.schedule_product_id for plan in plans]))
    for plan in plans:
        if plan.schedule_product_id not in product_ids:
            continue
        context, sources = _context(plan.schedule_product, source_kind='CUTTING', plan_mode=True)
        for row in context['material_rows']:
            source = sources.get(row['bom_line_id'])
            if source:
                key = _json_hash(_pool(source['issue_line']))
                facts[key] = source
            else:
                key = _json_hash([row.get('external_supply'), *[row.get(k) for k in DISPLAY_FIELDS]])
            if key not in rows:
                rows[key] = {k: row.get(k) for k in (*DISPLAY_FIELDS, 'available_stock', 'zones', 'blockers', 'external_supply')}
                rows[key]['material_key'] = key
    return rows, facts


def group_factories(plans, request):
    return source_factories(request, plans[0].craft, DISPATCH_PERMISSION).filter(
        tube_outsourcing_lines__order__in=plans).distinct()


def issue_shared_materials(record, plans, entered, request):
    if not entered:
        return []
    require_source(request, DISPATCH_PERMISSION, 'PUBLIC_PIECE')
    rows, facts = group_material_options(plans, request)
    keys = {row['material_key'] for row in entered}
    if keys - facts.keys():
        raise ValidationError({'materials': '请选择本单有效的非外供辅料。'})
    factories = {value.pk: value for value in OutsourcingFactory.objects.filter(
        pk__in=group_factories(plans, request).values('pk')).select_for_update().order_by('pk')}
    issue_lines = [facts[key]['issue_line'] for key in keys]
    _lock_public_issue_stock(issue_lines[0].issue, issue_lines)
    # 普通领料与委外共用实物池，等待库存锁后核实整次所有加工厂和库区的合计数量。
    rows, facts = group_material_options(plans, request)
    pool_totals, zone_totals = defaultdict(Decimal), defaultdict(Decimal)
    saved = []
    for row in entered:
        key, zone_id = row['material_key'], str(row['zone_id'])
        if key not in facts or row['factory_id'] not in factories:
            raise ValidationError({'materials': '该辅料或外厂不在当前合单可发范围。'})
        source, option = facts[key], rows[key]
        quantity = row['quantity']
        pool_totals[key] += quantity
        zone_totals[key, zone_id] += quantity
        zone = next((z for z in option['zones'] if z['zone_id'] == zone_id), None)
        if not zone or zone_totals[key, zone_id] > Decimal(zone['available_quantity']) or pool_totals[key] > Decimal(option['available_stock']):
            raise Conflict('共有辅料合计超过此库区或物料的实际可用库存。')
        factory = factories[row['factory_id']]
        snapshot = {k: option[k] for k in DISPLAY_FIELDS}
        identity = source['identity']
        snapshot.update(id=str(uuid4()), material_key=key, quantity=str(quantity), factory_id=str(factory.pk),
                        factory_name=factory.name, zone_id=zone_id, zone_name=zone['zone_name'],
                        warehouse_id=zone['warehouse_id'], warehouse_name=zone['warehouse_name'])
        kwargs = dict(quantity=quantity, source_type=GROUP_MATERIAL_SOURCE, source_id=record.pk,
                      source_line_id=snapshot['id'], actor_employee=request.employee,
                      production_task=record.order.product_line.production_task,
                      snapshot={**snapshot, 'order_number': record.order.order_number, 'public_identity': identity})
        if identity:
            balance = get_object_or_404(PublicStockBalance, stock_kind=identity['stock_kind'],
                identity_key=identity['identity_key'], unit_id=identity['unit_id'], zone_id=zone_id, quality='AVAILABLE')
            movement = debit_public_stock(balance_id=balance.pk, **kwargs)
        else:
            movement = debit_material_stock(raw_material=source['raw'], unit=source['unit'],
                zone=WarehouseZone.objects.get(pk=zone_id), **kwargs)
        saved.append({**snapshot, 'movement_id': str(movement.pk), 'catalog': bool(identity)})
    return saved


def void_shared_materials(record, correction, request):
    events = []
    for row in record.shared_materials:
        model = PublicStockMovement if row['catalog'] else MaterialStockMovement
        original = model.objects.select_related('balance__zone__warehouse', 'balance__unit').get(
            pk=row['movement_id'], source_id=record.pk, source_line_id=row['id'],
            source_type=GROUP_MATERIAL_SOURCE, direction='OUT')
        balance = original.balance
        if balance.zone.status != 'ACTIVE' or balance.zone.warehouse.status != 'ACTIVE':
            raise Conflict('共有辅料的原库区或仓库已停用，不能退回。')
        kwargs = dict(zone=balance.zone, quantity=original.quantity, source_type=GROUP_MATERIAL_REVERSAL,
                      source_id=correction.pk, source_line_id=row['id'], actor_employee=request.employee,
                      production_task=original.production_task,
                      snapshot={**original.snapshot, 'original_movement_id': str(original.pk)})
        if original.weight_quantity is not None:
            kwargs['weight_quantity'] = original.weight_quantity
        if row['catalog']:
            movement = credit_public_stock(identity=original.snapshot['public_identity'], **kwargs)
        else:
            movement = credit_material_stock(raw_material=balance.raw_material, unit=balance.unit, **kwargs)
        events.append({'id': str(movement.pk), 'original_line_id': row['id'], 'direction': 'IN',
                       'quantity': str(movement.quantity), 'source_type': GROUP_MATERIAL_REVERSAL})
    return events
