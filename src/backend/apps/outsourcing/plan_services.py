"""委外总单、实际外发与独立入库；共同产品锁后锁总单，数量在同一事务累加。"""
import hashlib
from decimal import Decimal
from uuid import uuid4

from django.db import connection
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from apps.boms.models import Bom, BomLine
from apps.access_control.module_operations import CUT_PIECE_PRINTING
from rest_framework.exceptions import PermissionDenied
from apps.core.api.concurrency import PreconditionRequired, require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.core.numbering import next_business_number
from apps.inventory.public_stock_cutover import stock_write_transaction
from apps.inventory.public_stock_identity import validate_public_identity
from apps.inventory.models import PublicStockBalance
from apps.inventory.public_stock_services import _lock_source, credit_public_stock, lock_public_stock_locations

from .material_flow import lock_request
from .models import (OutsourcingFactory, PriceUnit, TubeOutsourcingOrder, TubeOutsourcingLine,
                     TubePlanReceipt, TubePlanReceiptLine)
from .plan_selectors import plan_quantities
from .services import _json_hash
from .processing_materials import processing_line_fields, require_saved_processing_materials
from apps.inventory.processing_material_snapshots import KILOGRAM_TUBE_PROCESSING_MESSAGE
from .tube_kinds import CUTTING_FIELDS, CUTTING_SOURCES, lock_source_product, output_unit, source_category
from .field_dispatch import batch_permission
from .tube_selectors import (CREATE_PERMISSION, CUT_DISPATCH_PERMISSION, DISPATCH_PERMISSION, PICKUP_PERMISSION, RETURN_PERMISSION,
    printing_source, require_saved_order_access, require_tube_feature, source_factories, source_product, source_zone)
from .tube_services import _json
from .tube_prices import parse_unit_area


RECEIPT_MOVEMENT_SOURCE = 'TUBE_OUTSOURCING_RETURN'
FULFILLMENT_PERMISSIONS = {DISPATCH_PERMISSION, PICKUP_PERMISSION, CUT_DISPATCH_PERMISSION, RETURN_PERMISSION}
VOIDED_REQUEST_MESSAGE = '这一笔已被作废，请重新登记。'


def _lock_receipt_stock(positive):
    """与领料相同：公共池→事件→仓/区→余额，先全单取齐锁再入账。"""
    pools = sorted({(identity['stock_kind'], identity['identity_key'], str(identity['unit_id']))
                    for _, _, identity in positive})
    for pool in pools:
        token = 'public-issue-pool:' + ':'.join(pool)
        value = int.from_bytes(hashlib.sha256(token.encode()).digest()[:8], 'big', signed=True)
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s)', [value])
    for row, _, _ in sorted(positive, key=lambda item: str(item[0].pk)):
        _lock_source({'source_type': RECEIPT_MOVEMENT_SOURCE, 'source_line_id': row.pk}, 'IN')
    # 同池所有现存库区也纳入位置锁，避免与跨库区领料的父子锁反向等待。
    balance_filter = None
    for kind, key, unit in pools:
        clause = Q(stock_kind=kind, identity_key=key, unit_id=unit, quality='AVAILABLE')
        balance_filter = clause if balance_filter is None else balance_filter | clause
    balances = PublicStockBalance.objects.filter(balance_filter) if balance_filter is not None else PublicStockBalance.objects.none()
    locations = lock_public_stock_locations(set(balances.values_list('zone_id', flat=True))
                                            | {entered['zone_id'] for _, entered, _ in positive})
    list(balances.order_by('pk').select_for_update(of=('self',)).values_list('pk', flat=True))
    return locations


def plan_source_context(*, schedule_product, source_kind, zone, craft, for_plan=False, request=None, printing_line=None):
    from .part_flow_sources import uses_part_flow, part_source_context
    if source_kind == 'PUBLIC_CUTTING' and BomLine.objects.filter(
            section__bom__product_line_id=schedule_product.product_line_id,
            section__bom__archived_at__isnull=True, component_kind='SEWN_PART').exists():
        raise ValidationError({'source_kind': '该 BOM 使用部位与裁片结构：车缝请选择车间裁片直发或裁片库存；丝印、刺绣请选择车缝部位来源。'})
    if printing_line is not None:
        from .printed_pieces import screen_print_context
        context = screen_print_context(product_line=printing_line, source_kind=source_kind, zone=zone, craft=craft, for_plan=for_plan)
    elif uses_part_flow(schedule_product.product_line_id, source_kind):
        context = part_source_context(schedule_product=schedule_product, source_kind=source_kind,
            zone=zone, craft=craft, for_plan=for_plan, request=request)
    elif source_kind in CUTTING_SOURCES:
        from .cutting_sources import cutting_source_context
        context = cutting_source_context(schedule_product=schedule_product, source_kind=source_kind,
            zone=zone, craft=craft, plan_mode=True, group_plan_parts=for_plan and craft.outsourcing_code == 'SEWING')
    else:
        from apps.inventory.tube_outsourcing_limits import tube_source_context
        context = tube_source_context(schedule_product=schedule_product, source_kind=source_kind, zone=zone, plan_mode=True)
    if for_plan:
        # 计划的版本只依赖BOM和实物身份，不让暂时库存/报工变化限制预先建单。
        for row in context['rows']:
            row['max_quantity'] = row['order_required'] if not row['blockers'] else '0'
        context['source_revision'] = _json_hash(_json({'bom_id': context['bom_id'],
            'source_kind': source_kind, 'craft_id': craft.pk,
            'rows': [{'component_identity': row['component_identity'], 'bom_line_id': row['bom_line_id'],
                'order_required': row['order_required'], 'output': row['snapshot'].get('public_output_identity'),
                'component_material_selection_snapshot': row.get('component_material_selection_snapshot'),
                'component_source_materials': row.get('component_source_materials'),
                'unit_area_sqm': row.get('unit_area_sqm'),
                'blockers': row['blockers']} for row in context['rows']]}))
        if context.get('sewing_inputs'):
            _leave_out_taken_parts(context, schedule_product.product_line_id)
    return context


def _leave_out_taken_parts(context, product_line_id):
    """已经有人做的部位不列。版本在这之前算好，别的部位被人选走不影响本次保存。"""
    from .sewing_assignments import taken_sewing_parts
    taken = taken_sewing_parts([product_line_id])[product_line_id]
    if not taken:
        return
    context['rows'] = [row for row in context['rows'] if row['component_identity'] not in taken]
    context['inputs'] = [row for row in context['inputs'] if row['parent_component_identity'] not in taken]
    if not context['rows'] and not context['blockers']:
        context['blockers'] = ['这款的车缝部位都已经有人做了。']
    context['ready'] = not context['blockers'] and any(not row['blockers'] for row in context['rows'])


def _require_free_parts(product_line_id, selected, bom_lines):
    from .sewing_assignments import OUTSOURCED, SEWING, taken_sewing_parts
    taken = taken_sewing_parts([product_line_id])[product_line_id]
    names = {OUTSOURCED: {}, SEWING: {}}
    for line in bom_lines:
        owner = line.component_kind == 'SEWN_PART' and taken.get(str(line.component_identity))
        if owner and str(line.component_identity) in selected:
            names[owner][line.part_name] = None
    reasons = [f'“{"、".join(parts)}”{text}' for parts, text in (
        (names[SEWING], '车缝已经在做'), (names[OUTSOURCED], '已经开过外发单')) if parts]
    if reasons:
        raise Conflict('，'.join(reasons) + '，请刷新后重新选。')


def _plan_product(request, data, permission):
    if permission == CUT_PIECE_PRINTING:
        return printing_source(request, data)
    product, craft = source_product(request, data['schedule_product_id'], permission,
        source_kind=data['source_kind'], craft_id=data.get('craft_id'))
    return product.product_line, product, craft


@stock_write_transaction
def create_plan(*, data, request, permission=CREATE_PERMISSION):
    require_tube_feature()
    lock_request('tube-create', data['client_request_id'])
    payload_hash = _json_hash(data)
    existing = TubeOutsourcingOrder.objects.filter(client_request_id=data['client_request_id']).first()
    if existing:
        require_saved_order_access(request, existing, permission)
        if bool(existing.source_snapshot.get('screen_print_pieces')) != (permission == CUT_PIECE_PRINTING):
            raise PermissionDenied('请选择对应的委外建单入口。')
        if not existing.is_plan or existing.request_payload_hash != payload_hash:
            raise Conflict('相同提交标识已用于不同委外内容。')
        if 'products' in data:
            for member in existing.sewing_members.all():
                require_saved_order_access(request, member, permission)
        return existing, False
    latest_return = max(line.get('expected_return_date', data['expected_return_date'])
        for product in data.get('products', [data]) for line in product['lines'])
    if 'products' in data:
        return _create_plan_group(data, request, permission, payload_hash, latest_return), True
    return _create_plan_product(data, request, permission, payload_hash, latest_return), True


def _create_plan_group(data, request, permission, payload_hash, latest_return):
    products = data['products']
    header = {key: value for key, value in data.items() if key != 'products'}
    entries = [{**header, **product} for product in products]
    targets = [_plan_product(request, entry, permission) for entry in entries]
    allowed = {'SCREEN_PRINTING'} if permission == CUT_PIECE_PRINTING else {'SEWING', 'POWDER_COATING'}
    if len({craft.pk for _, _, craft in targets}) != 1 or targets[0][2].outsourcing_code not in allowed:
        raise ValidationError({'craft_id': '请在对应的建单入口选择同一委外工艺。'})
    if len({line.production_task_id for line, _, _ in targets}) != 1:
        raise ValidationError({'products': '多产品总单只能选择同一生产任务下的产品。'})
    if len({line.pk for line, _, _ in targets}) != len(targets):
        raise ValidationError({'products': '同一产品不能重复选择。'})
    for index in sorted(range(len(targets)), key=lambda i: targets[i][0].pk):
        lock_source_product(targets[index][0].pk, entries[index]['source_kind'])
    group = None
    external_plan = None
    for entry in entries:
        if group:
            entry['client_request_id'] = uuid4()
        try:
            plan = _create_plan_product(entry, request, permission, payload_hash, latest_return, group=group, notify=False)
        except Conflict as exc:
            exc.api_error_code = 'SEWING_GROUP_PRODUCT_CONFLICT'
            key = 'product_line_id' if entry.get('product_line_id') else 'schedule_product_id'
            exc.error_meta = {key: str(entry[key])}
            raise
        group = group or plan
        if plan.source_snapshot.get('sewing_part_assignments', {}).get('has_external', True):
            external_plan = external_plan or plan
    if external_plan:
        from apps.wecom.workshop_notifications import outsourcing_created
        outsourcing_created(external_plan, request.employee)
    return group


def _create_plan_product(data, request, permission, payload_hash, latest_return, *, group=None, notify=True, preview=False):
    line, product, craft = _plan_product(request, data, permission)
    lock_source_product(line.pk, data['source_kind'])
    boms = list(Bom.objects.filter(product_line=line, archived_at__isnull=True)
        .order_by('pk').select_for_update(of=('self',)))
    bom_lines = {str(line.pk): line for line in BomLine.objects.filter(section__bom__in=boms)
        .select_related('section').order_by('pk').select_for_update(of=('self',))}
    product_line, product, craft = _plan_product(request, data, permission)
    zone = source_zone(data['source_kind'], data.get('zone_id'))
    selected_components = {str(row['component_identity']) for row in data['lines']}
    if craft.outsourcing_code == 'SEWING':
        _require_free_parts(product_line.pk, selected_components, bom_lines.values())
    context = plan_source_context(schedule_product=product, source_kind=data['source_kind'], zone=zone, craft=craft, for_plan=True,
                                  printing_line=product_line if permission == CUT_PIECE_PRINTING else None)
    if bool(context.get('screen_print_pieces')) != (permission == CUT_PIECE_PRINTING):
        raise PermissionDenied('请选择对应的委外建单入口。')
    if any(row.get('unit_price') is None for row in data['lines']):
        raise ValidationError({'lines': '每个委外计划部件都须填写加工单价。'})
    if any(row['component_identity'] in selected_components and KILOGRAM_TUBE_PROCESSING_MESSAGE in row['blockers']
           for row in context['rows']):
        raise ValidationError({'lines': KILOGRAM_TUBE_PROCESSING_MESSAGE})
    if not context['ready']:
        raise ValidationError({'lines': '；'.join(context['blockers']) or '当前BOM部件或实物身份不完整。'})
    if not preview and data['source_revision'] != context['source_revision']:
        raise Conflict('BOM或加工身份已变化，请刷新后重新保存。')
    if not context.get('sewing_inputs') and TubeOutsourcingOrder.objects.filter(
            is_plan=True, product_line=product_line, craft=craft).exclude(status='CANCELLED').exists():
        raise ValidationError({'detail': '该产品与工艺已有有效委外总单，请在原总单登记发货或补料。'})
    requested_materials = data.get('materials', [])
    if requested_materials and craft.outsourcing_code == 'SEWING':
        raise ValidationError({'materials': '车缝辅料请在实际外发时填写。'})
    if context.get('screen_print_pieces'):
        from .models import TubeOutsourcingInput
        from .printed_pieces import planned_print_lines
        if requested_materials:
            raise ValidationError({'materials': '裁片丝印总单只选择需要丝印的裁片。'})
        if planned_print_lines(product_line.pk).filter(component_identity__in=selected_components).exists():
            raise ValidationError({'lines': '所选裁片已有有效丝印总单。'})
        if TubeOutsourcingInput.objects.filter(order__product_line=product_line,
                order__status__in=['PROCESSING', 'COMPLETED'], component_identity__in=selected_components).exists():
            raise ValidationError({'lines': '所选裁片已经实际发出车缝，无法再安排整项丝印。'})
    if requested_materials and data['source_kind'] not in CUTTING_SOURCES:
        raise ValidationError({'materials': '管材委外总单不再选择附带五金。'})
    factory_ids = source_factories(request, craft, permission).values('pk')
    factories = {value.pk: value for value in OutsourcingFactory.objects.filter(pk__in=factory_ids).select_for_update(of=('self',), no_key=True)}
    if any(row['factory_id'] not in factories for row in [*data['lines'], *requested_materials]):
        raise ValidationError({'lines': '加工厂不存在、已停用或无对应工艺权限。'})
    planned_materials = []
    if requested_materials:
        from .tube_materials import tube_material_context
        material_context = tube_material_context(product, source_kind=data['source_kind'], plan_mode=True, for_plan=True)
        available = {row['bom_line_id']: row for row in material_context['material_rows']}
        for entered in requested_materials:
            material = available.get(str(entered['bom_line_id']))
            if material and material.get('external_supply'):
                raise ValidationError({'materials': '该辅料已标为外供，无需填写发料数量。'})
            if not material or material['blockers']:
                raise ValidationError({'materials': '辅料不属于当前产品的有效材料。'})
            if entered.get('zone_id') and not any(str(zone['zone_id']) == str(entered['zone_id']) for zone in material['zones']):
                raise ValidationError({'materials': '辅料或来源库区不属于当前产品的有效材料。'})
            planned_materials.append({**_json(entered), 'name': material['name'], 'unit': material['unit'],
                'specification': material['specification'], 'material': material['material'], 'color': material['color'],
                'material_catalog_id': material.get('material_catalog_id'),
                'material_selection_snapshot': material.get('material_selection_snapshot', {}),
                'factory_name': factories[entered['factory_id']].name})
    rows = {row['component_identity']: row for row in context['rows']}
    lines = []
    own_factory_id = None
    if context.get('sewing_inputs'):
        from .sewing_assignments import internal_sewing_factory_id
        own_factory_id = internal_sewing_factory_id()
    for entered in data['lines']:
        row = rows.get(str(entered['component_identity']))
        if not row or row['blockers'] or Decimal(row['order_required']) <= 0:
            raise ValidationError({'lines': '所选部件不属于有效BOM或加工身份不完整。'})
        if context.get('screen_print_pieces') and entered['quantity'] != Decimal(row['order_required']):
            raise ValidationError({'lines': f'“{row["part_name"]}”须按订单全部需求安排丝印，数量为{row["order_required"]}{row["unit"]}。'})
        validate_public_identity(row['snapshot']['public_output_identity'])
        snapshot = {**row['snapshot'], **{key: row.get(key) for key in (
            'part_name', 'material', 'specification', 'thickness', 'cutting_length_mm', 'raw_color',
            'spray_color', 'order_required', 'pieces_per_bar', 'raw_bar_length_m', *CUTTING_FIELDS)},
            'factory_name': factories[entered['factory_id']].name}
        price_unit = entered.get('price_unit', PriceUnit.PIECE)
        if context.get('part_flow') and price_unit != PriceUnit.PIECE:
            raise ValidationError({'lines': '部位须按各自单位填写单价，按实际回货数量计费。'})
        # 表头展示整单最晚交期。其余沿用原统一日期的行须保留原日期。
        line_return = entered.get('expected_return_date')
        if line_return is None and data['expected_return_date'] != latest_return:
            line_return = data['expected_return_date']
        if entered['factory_id'] == own_factory_id:
            raise ValidationError({'lines': f'“{row["part_name"]}”在本厂做就不用开外发单，不选它就行。'})
        explicit_price_unit = 'price_unit' in entered
        bom_line = bom_lines[row['bom_line_id']]
        if data['source_kind'] not in CUTTING_SOURCES:
            snapshot['pieces_per_product'] = bom_line.pieces_per_product
        unit_area = (parse_unit_area((bom_line.raw_values or {}).get('coating_unit_area_sqm'))
                     if explicit_price_unit and data['source_kind'] not in CUTTING_SOURCES else None)
        if price_unit == PriceUnit.SQUARE_METER and unit_area is None:
            raise ValidationError({'lines': f'“{row.get("part_name", "管材")}”缺少有效的单支喷塑面积，不能按平方米计价。'})
        lines.append(TubeOutsourcingLine(bom_line_id=row['bom_line_id'], component_identity=entered['component_identity'],
            **processing_line_fields(bom_line=bom_line, row=row, craft=craft),
            factory_id=entered['factory_id'], quantity=entered['quantity'], price_unit=price_unit,
            expected_return_date=line_return,
            unit_area_sqm=unit_area, unit_price=entered.get('unit_price'),
            stock_quantity=None, input_identity=_json(row['input_identity']), snapshot=_json(snapshot)))
    if context.get('sewing_inputs'):
        context['sewing_part_assignments'] = {'internal': [], 'has_external': True,
                                              'internal_factory_id': str(own_factory_id) if own_factory_id else None}
    if preview:
        return product, craft, context['source_revision'], lines
    order = TubeOutsourcingOrder.objects.create(is_plan=True, sewing_group=group, order_number=next_business_number('OUTSOURCING_ORDER'),
        schedule_product=product, product_line=product_line, bom_id=context['bom_id'], craft=craft,
        source_kind=data['source_kind'], zone=zone, planned_dispatch_date=data['planned_dispatch_date'],
        expected_return_date=latest_return, remark=data.get('remark', ''),
        client_request_id=data['client_request_id'], request_payload_hash=payload_hash,
        source_revision_hash=context['source_revision'], source_snapshot=_json({**context, 'planned_materials': planned_materials}),
        created_by_employee=request.employee, updated_by_employee=request.employee)
    for line in lines:
        line.order = order
    TubeOutsourcingLine.objects.bulk_create(lines)
    write_audit_log(object_type='TUBE_OUTSOURCING_ORDER', object_id=order.pk, action='PLAN_CREATED',
        actor_employee=request.employee, after_data={'order_number': order.public_order_number,
            'planned_quantity': sum(line.quantity for line in lines), 'is_plan': True,
            'lines': [{'component_identity': str(line.component_identity), 'quantity': line.quantity,
                       'expected_return_date': str(line.expected_return_date or latest_return),
                       'price_unit': line.price_unit,
                       'unit_area_sqm': str(line.unit_area_sqm) if line.unit_area_sqm is not None else None,
                       'unit_price': str(line.unit_price) if line.unit_price is not None else None} for line in lines]},
        **order.audit_context, request=request)
    from apps.wecom.workshop_notifications import outsourcing_created
    if notify and lines:
        outsourcing_created(order, request.employee)
    return order


@stock_write_transaction
def preview_tube_plan(*, data, request, permission=CREATE_PERMISSION):
    require_tube_feature()
    latest_return = max(row.get('expected_return_date', data['expected_return_date']) for row in data['lines'])
    return _create_plan_product(data, request, permission, None, latest_return, preview=True)


def _lock_plan(order_id, request, permission):
    require_tube_feature()
    if not request.headers.get('If-Match'):
        raise PreconditionRequired()
    initial = get_object_or_404(TubeOutsourcingOrder, pk=order_id, is_plan=True)
    require_saved_order_access(request, initial, permission)
    if permission == 'outsourcing.change_outsourcingorder' and (initial.sewing_group_id or initial.sewing_members.exists()):
        from .sewing_groups import lock_sewing_group_rows
        lock_sewing_group_rows(initial)
    else:
        lock_source_product(initial.product_line_id, initial.source_kind)
    order = TubeOutsourcingOrder.objects.select_for_update(of=('self',)).select_related('schedule_product__schedule', 'craft').get(pk=order_id)
    require_saved_order_access(request, order, permission)
    require_matching_etag(request, order)
    if permission in FULFILLMENT_PERMISSIONS and (order.sewing_group_id or order.sewing_members.exists()):
        raise Conflict('多产品外发单请按合单办理收发和更正。')
    if order.status == 'CANCELLED':
        raise Conflict('已取消的委外总单不能再办理。')
    assignment = order.source_snapshot.get('sewing_part_assignments')
    if assignment is not None and not assignment['has_external'] and permission in FULFILLMENT_PERMISSIONS:
        raise Conflict('本单车缝部位均由本厂制作，无需外发或回货。')
    return order


def _update_plan(order, request):
    quantities = plan_quantities([order])[str(order.pk)]['summary']
    has_dispatched = (any(int(row['dispatched_quantity']) for row in quantities['input_totals'])
                      if order.source_snapshot.get('sewing_inputs') else bool(int(quantities['dispatched_quantity'])))
    order.status = ('PENDING_DISPATCH' if not has_dispatched and not int(quantities['received_quantity'])
                    else 'COMPLETED' if quantities['receipt_progress'] >= 100 else 'PROCESSING')
    order.version += 1
    order.updated_by_employee = request.employee
    order.save(update_fields=['status', 'version', 'updated_by_employee', 'updated_at'])


@stock_write_transaction
def update_plan_quantity(*, order_id, data, request, preview=False):
    order = _lock_plan(order_id, request, 'outsourcing.change_outsourcingorder')
    lines = list(order.lines.select_for_update(of=('self',)).order_by('pk'))
    entered = {str(row['order_line_id']): row for row in data['lines']}
    if len(entered) != len(data['lines']) or set(entered) != {str(line.pk) for line in lines}:
        raise ValidationError({'lines': '须完整提交原委外总单部件，不能增加、删除或重复部件。'})
    part_flow = bool(order.source_snapshot.get('part_flow'))
    if order.source_snapshot.get('screen_print_pieces') and any(
            entered[str(line.pk)]['quantity'] != line.quantity for line in lines):
        raise ValidationError({'lines': '丝印计划数量由订单裁片需求确定，不能调整。'})
    if not part_flow and any('unit_price' in row for row in entered.values()):
        raise ValidationError({'lines': '本入口只允许修改部位总单单价；原管材和旧裁剪计价不变。'})
    changed = [line for line in lines if entered[str(line.pk)]['quantity'] != line.quantity
               or entered[str(line.pk)].get('unit_price', line.unit_price) != line.unit_price]
    if not changed:
        return order
    quantities = plan_quantities([order])[str(order.pk)]['lines']
    if order.source_snapshot.get('sewing_inputs'):
        from .part_flow_sources import input_dispatched
        sent_inputs = input_dispatched(order)
        for line in changed:
            for piece in line.snapshot.get('pieces', []):
                if entered[str(line.pk)]['quantity'] * piece['pieces_per_part'] < sent_inputs.get(piece['component_identity'], 0):
                    raise ValidationError({'lines': '调整后目标对应裁片数量不能少于累计已发裁片。'})
    before, after = [], []
    for line in changed:
        key = str(line.pk)
        quantity = entered[key]['quantity']
        name = line.snapshot.get('part_name', '部件')
        if quantity <= 0 or quantity < int(quantities[key]['dispatched_quantity']):
            raise ValidationError({'lines': f'“{name}”计划数量须为正整数，且不能少于累计已外发数量。'})
        price = entered[key].get('unit_price', line.unit_price)
        before.append({'order_line_id': key, 'quantity': line.quantity,
                       'unit_price': str(line.unit_price) if line.unit_price is not None else None})
        after.append({'order_line_id': key, 'quantity': quantity,
                      'unit_price': str(price) if price is not None else None})
    if preview:
        return order
    for line in changed:
        line.quantity = entered[str(line.pk)]['quantity']
        fields = ['quantity', 'updated_at']
        if 'unit_price' in entered[str(line.pk)]:
            line.unit_price = entered[str(line.pk)]['unit_price']
            fields.append('unit_price')
        line.save(update_fields=fields)
    order_fields = ['version', 'updated_by_employee', 'updated_at']
    if part_flow and any('unit_price' in row for row in entered.values()):
        order.source_snapshot = {**order.source_snapshot, 'billing_basis': 'PART_RECEIPT',
                                 'fees_deferred': any(line.unit_price is None for line in lines)}
        order_fields.append('source_snapshot')
    order.version += 1
    order.updated_by_employee = request.employee
    order.save(update_fields=order_fields)
    if order.sewing_group_id or order.sewing_members.exists():
        from django.db.models import F
        from .sewing_groups import sewing_group_orders
        sewing_group_orders(order).exclude(pk=order.pk).update(updated_at=order.updated_at, version=F('version') + 1,
            updated_by_employee=request.employee)
    write_audit_log(object_type='TUBE_OUTSOURCING_ORDER', object_id=order.pk, action='PLAN_QUANTITY_UPDATED',
        actor_employee=request.employee, before_data={'lines': before},
        after_data={'lines': after, 'version': order.version},
        **order.audit_context, request=request)
    return order


def dispatch_request_stands(batch):
    """batch 所在的那一次登记还算不算数：一次可以分几批，全作废了才不算。"""
    return TubeOutsourcingOrder.objects.filter(plan_id=batch.plan_id,
        source_snapshot__plan_dispatch_payload_hash=batch.source_snapshot.get('plan_dispatch_payload_hash'),
    ).exclude(status='CANCELLED').exists()


@stock_write_transaction
def dispatch_plan(*, order_id, data, request, preview=False, permission=DISPATCH_PERMISSION):
    if not request.headers.get('If-Match'):
        raise PreconditionRequired()
    lock_request('plan-dispatch', data['client_request_id'])
    payload_hash = _json_hash({'order_id': str(order_id), 'actor': str(request.employee.pk), 'data': data})
    existing = TubeOutsourcingOrder.objects.select_related('plan').filter(client_request_id=data['client_request_id']).first()
    if existing:
        if existing.plan_id != order_id or existing.source_snapshot.get('plan_dispatch_payload_hash') != payload_hash:
            raise Conflict('相同提交标识已用于不同的委外发货。')
        require_saved_order_access(request, existing.plan, permission)
        if not dispatch_request_stands(existing):  # 不能回成功，让人以为又记上了
            raise Conflict(VOIDED_REQUEST_MESSAGE)
        return existing.plan, False
    order = _lock_plan(order_id, request, permission)
    for index, batch in enumerate(data.get('batches', [data])):
        # 首批保留整次请求编号，重试时从首批确认整笔事务。
        details = _dispatch_plan_batch(order, {
            **batch, 'client_request_id': uuid4() if index else data['client_request_id'],
            'actual_dispatch_date': data['actual_dispatch_date'], 'remark': data.get('remark', ''),
        }, request, payload_hash, preview=preview, permission=permission)
        if preview:
            return details
    return order, True


def _dispatch_plan_batch(order, data, request, payload_hash, *, preview=False, permission=DISPATCH_PERMISSION):
    if source_category(order.source_kind) != source_category(data['source_kind']):
        raise ValidationError({'source_kind': '实际发货来源与总单加工类别不一致。'})
    if order.source_snapshot.get('part_flow'):
        if preview:
            raise ValidationError('此预览仅支持管材总单。')
        from .part_flow_services import dispatch_parts
        dispatch_parts(order=order, data=data, request=request, payload_hash=payload_hash,
                       permission=batch_permission(permission, data['source_kind']))
        return
    if data.get('inputs') or not data.get('lines'):
        raise ValidationError({'lines': '该历史总单须提交原部件发货明细。'})
    expected = {str(line.component_identity): line for line in order.lines.all()}
    if any(str(line['component_identity']) not in expected for line in data['lines']):
        raise ValidationError({'lines': '只能发出本委外总单包含的部件。'})
    quantities = plan_quantities([order])[str(order.pk)]['lines']
    for entered in data['lines']:
        target = expected[str(entered['component_identity'])]
        remaining = max(target.quantity - int(quantities[str(target.pk)]['dispatched_quantity']), 0)
        if entered['quantity'] > remaining:
            raise ValidationError({'lines': f'“{target.snapshot.get("part_name", "部件")}”本次最多可发{remaining}{output_unit(order.source_kind)}，累计实发不能超过委外总单填写数量。'})
    from .tube_services import create_tube_order
    from .tube_action_services import confirm_tube_action
    batch_data = {**data, 'is_plan': False, 'schedule_product_id': order.schedule_product_id,
        'craft_id': order.craft_id, 'source_revision': '', 'planned_dispatch_date': data['actual_dispatch_date'],
        'expected_return_date': max(order.expected_return_date, data['actual_dispatch_date'])}
    if preview:
        lines, context = create_tube_order(data=batch_data, request=request, plan=order, frozen_plan_lines=expected, preview=True)
        for line in lines:
            target = expected[str(line.component_identity)]
            if _json_hash(line.snapshot.get('public_output_identity')) != _json_hash(target.snapshot.get('public_output_identity')):
                raise Conflict('实际发货的加工产物与总单冻结身份不一致，请核对BOM。')
        limits = {row['component_identity']: row['max_quantity'] for row in context['rows']}
        return {'source_version': context['source_revision'], 'lines': [
            {'component_identity': str(line.component_identity), 'part': line.snapshot['part_name'],
             'factory': line.snapshot['factory_name'], 'quantity': line.quantity,
             'stock_quantity': line.stock_quantity, 'meters': line.snapshot['meters'],
             'maximum': limits[str(line.component_identity)]} for line in lines]}
    batch, _ = create_tube_order(data=batch_data, request=request, plan=order, frozen_plan_lines=expected)
    planned_materials = {row['bom_line_id']: row for row in order.source_snapshot.get('planned_materials', [])}
    for material in batch.materials.all():
        planned = planned_materials.get(str(material.bom_line_id))
        if planned and planned.get('material_catalog_id') and (
                str(material.material_catalog_id) != planned['material_catalog_id']
                or material.material_selection_snapshot != planned['material_selection_snapshot']):
            raise Conflict('实际发出附带料与总单保存的材料不一致，请核对BOM。')
    for line in batch.lines.all():
        target = expected[str(line.component_identity)]
        if _json_hash(line.snapshot.get('public_output_identity')) != _json_hash(target.snapshot.get('public_output_identity')):
            raise Conflict('实际发货的加工产物与总单冻结身份不一致，请核对BOM。')
    batch.source_snapshot['plan_dispatch_payload_hash'] = payload_hash
    batch.save(update_fields=['source_snapshot'])
    confirm_tube_action(order_id=batch.pk, kind='DISPATCH', data={'client_request_id': data['client_request_id'],
        'actual_dispatch_date': data['actual_dispatch_date'], 'remark': data.get('remark', '')}, request=request, plan_dispatch=True)
    _update_plan(order, request)


@stock_write_transaction
def receive_plan(*, order_id, data, request, preview=False):
    if not request.headers.get('If-Match'):
        raise PreconditionRequired()
    lock_request('plan-receipt', data['client_request_id'])
    payload_hash = _json_hash({'order_id': str(order_id), 'actor': str(request.employee.pk), 'data': data})
    existing = TubePlanReceipt.objects.select_related('order').filter(client_request_id=data['client_request_id']).first()
    if existing:
        if existing.order_id != order_id or existing.request_payload_hash != payload_hash:
            raise Conflict('相同提交标识已用于不同的委外入库。')
        require_saved_order_access(request, existing.order, RETURN_PERMISSION)
        if existing.voided_at:
            raise Conflict(VOIDED_REQUEST_MESSAGE)
        return existing.order, False
    order = _lock_plan(order_id, request, RETURN_PERMISSION)
    return receive_locked_plan(order, data, request, payload_hash, preview=preview)


def receive_locked_plan(order, data, request, payload_hash, *, preview=False):
    lines = {line.pk: line for line in order.lines.select_for_update(of=('self',)).order_by('pk')}
    print_quantities = plan_quantities([order])[str(order.pk)]['lines'] if order.source_snapshot.get('screen_print_pieces') else {}
    pending = []
    for entered in data['lines']:
        line = lines.get(entered['order_line_id'])
        if line is None:
            raise ValidationError({'lines': '入库部件不属于该委外总单。'})
        quantity = entered['received_quantity']
        if not quantity:
            continue
        if print_quantities and quantity > int(print_quantities[str(line.pk)]['receivable_quantity']):
            raise ValidationError({'lines': f'“{line.snapshot["part_name"]}”本次丝印收回不能超过实际已发未收数量。'})
        require_saved_processing_materials(line)
        identity = validate_public_identity(line.snapshot['public_output_identity'])
        if identity['identity_snapshot']['completed_craft']['id'] != str(order.craft_id):
            raise Conflict('总单冻结加工身份不匹配。')
        snapshot = {**line.snapshot, 'price_unit': line.price_unit,
                    'unit_area_sqm': str(line.unit_area_sqm) if line.unit_area_sqm is not None else None,
                    'unit_price': str(line.unit_price) if line.unit_price is not None else None}
        if order.source_snapshot.get('part_flow'):
            from .part_flow_prices import receipt_price_snapshot
            snapshot.update(receipt_price_snapshot(line))
        row = TubePlanReceiptLine(order_line=line, received_quantity=quantity, zone_id=entered['zone_id'], snapshot=snapshot)
        pending.append((row, entered, identity))
    if not pending:
        raise ValidationError({'lines': '本次至少填写一个大于0的入库数量。'})
    locations = _lock_receipt_stock(pending)
    for row, entered, _ in pending:
        zone = locations[entered['zone_id']]
        if zone.warehouse_id != data['warehouse_id'] or zone.status != 'ACTIVE' or zone.warehouse.status != 'ACTIVE' or zone.warehouse.warehouse_type != 'SEMI_FINISHED':
            raise ValidationError({'warehouse_id': '入库库区必须属于所选的有效半成品仓。'})
        row.zone = zone
    if preview:
        return order, False
    receipt = TubePlanReceipt.objects.create(order=order, receipt_number=next_business_number('TUBE_OUTSOURCING_RECEIPT'),
        client_request_id=data['client_request_id'], request_payload_hash=payload_hash, receipt_date=data['receipt_date'],
        warehouse_id=data['warehouse_id'], actor_employee=request.employee, remark=data.get('remark', ''))
    for row, _, identity in pending:
        row.receipt = receipt
        row.stock_movement = credit_public_stock(identity=identity, zone=row.zone, quantity=row.received_quantity,
            source_type='TUBE_OUTSOURCING_RETURN', source_id=receipt.pk, source_line_id=row.pk, actor_employee=request.employee,
            production_task=order.product_line.production_task_id, product_line=order.product_line_id,
            bom_line=row.order_line.bom_line_id, snapshot=_json({'order_id': order.pk, 'order_number': order.public_order_number,
                'receipt_number': receipt.receipt_number, 'receipt_date': receipt.receipt_date, 'is_plan': True,
                'source_kind': order.source_kind,
                'input_material_selection_snapshot': row.order_line.input_material_selection_snapshot,
                'output_material_selection_snapshot': row.order_line.output_material_selection_snapshot,
                'raw_color': row.order_line.snapshot.get('raw_color', ''),
                'spray_color': row.order_line.snapshot.get('spray_color', ''),
                'quantity': row.received_quantity, 'public_identity': identity, 'remark': receipt.remark}))
        row.save(force_insert=True)
    from .quality_sources import record_tube_quality
    record_tube_quality(receipt, [row for row, _, _ in pending])
    previous_status = order.status
    _update_plan(order, request)
    write_audit_log(object_type='TUBE_OUTSOURCING_ORDER', object_id=order.pk, action='PLAN_RECEIVED',
        actor_employee=request.employee, after_data={'receipt_id': str(receipt.pk), 'receipt_number': receipt.receipt_number,
            'quantity': sum(row.received_quantity for row, _, _ in pending), 'version': order.version,
            'previous_status': previous_status},
        **order.audit_context, request=request)
    return order, True
