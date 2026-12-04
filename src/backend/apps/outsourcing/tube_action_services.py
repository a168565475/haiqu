"""D4整单实际发出与待发取消；原数量不编辑，任何失败全单回滚。"""
from decimal import Decimal
from uuid import uuid4

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import PreconditionRequired, require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.inventory.models import PublicStockBalance
from apps.inventory.public_stock_cutover import stock_write_transaction
from apps.inventory.public_stock_services import _lock_source, debit_public_stock
from apps.inventory.tube_outsourcing_limits import prepare_tube_source
from apps.inventory.tube_processing_services import assert_tube_reports_cover_usage
from apps.material_issues.models import OrderMaterialRequirement

from .material_flow import lock_request
from .models import OutsourcingFactory, TubeOutsourcingAction, TubeOutsourcingOrder
from .services import _json_hash
from .sewing_assignments import internal_sewing_assignment_in_use
from .tube_kinds import CUTTING_SOURCES, DIRECT_SOURCES, lock_source_product
from .tube_selectors import (CANCEL_PERMISSION, DISPATCH_PERMISSION, require_saved_order_access,
                            require_tube_feature, source_factories, source_product, source_zone)
from .tube_services import _json, _stock_amount
from .tube_materials import (dispatch_materials, frozen_material_inputs, lock_material_sources,
                            prepare_materials)


MOVEMENT_SOURCE = 'TUBE_OUTSOURCING_DISPATCH'


def _fail(detail):
    raise ValidationError({'detail': detail})


def _matching_frozen_line(line, current, source_kind):
    """只接受原单冻结实物和换算；库存/报工数量变化不等同于身份变化。"""
    snapshot = line.snapshot
    output = snapshot.get('public_output_identity')
    latest = current.get('snapshot', {})
    if not output or _json_hash(output) != _json_hash(latest.get('public_output_identity')):
        raise Conflict('当前BOM的加工部位实物属性或加工颜色与原单不一致，请取消后重新创建。')
    # 已加工来源以实物身份为准，不新增原料长度/每根切割支数的限制。
    material_field = 'material_catalog_id' if line.input_material_catalog_id else 'raw_material_id'
    for field in (material_field, 'cutting_length_mm', 'pieces_per_bar', 'raw_bar_length_m') if source_kind == 'RAW_PIPE' else ():
        try:
            if field == material_field:
                equal = str(snapshot.get(field)) == str(latest.get(field)) and bool(snapshot.get(field))
            else:
                a, b = Decimal(str(snapshot[field])), Decimal(str(latest[field]))
                equal = a.is_finite() and b.is_finite() and a == b and a > 0
        except (KeyError, ValueError, TypeError, ArithmeticError):
            equal = False
        if not equal:
            raise Conflict('当前BOM的原料或切割换算与原单不一致，请取消后重新创建。')
    if source_kind not in DIRECT_SOURCES and _json_hash(line.input_identity) != _json_hash(current.get('input_identity')):
        raise Conflict('来源公共库存的实物身份与原单不一致，请取消后重新创建。')
    stock_quantity, meters = _stock_amount(source_kind, line.quantity, current)
    try:
        matching_meters = source_kind != 'RAW_PIPE' or Decimal(str(snapshot.get('meters'))) == Decimal(meters)
    except (ValueError, TypeError, ArithmeticError):
        matching_meters = False
    if stock_quantity != line.stock_quantity or not matching_meters:
        raise Conflict('原单加工数量与库存数量的换算凭证不一致，不能发出。')
    return stock_quantity, meters


@stock_write_transaction
def confirm_tube_action(*, order_id, kind, data, request, plan_dispatch=False):
    require_tube_feature()
    if kind not in {'DISPATCH', 'CANCEL'}:
        _fail('不支持该外发单操作。')
    permission = DISPATCH_PERMISSION if kind == 'DISPATCH' else CANCEL_PERMISSION
    if not request.headers.get('If-Match'):
        raise PreconditionRequired()
    lock_request('tube-action', data['client_request_id'])
    payload_hash = _json_hash({'order_id': str(order_id), 'kind': kind,
                               'actor_id': str(request.employee.pk), 'data': data})
    existing = TubeOutsourcingAction.objects.select_related('order__schedule_product').filter(
        client_request_id=data['client_request_id']).first()
    if existing:
        require_saved_order_access(request, existing.order, permission)
        if existing.request_payload_hash != payload_hash:
            raise Conflict('相同提交标识已用于不同外发动作、内容或操作人。')
        return existing.order, existing, False
    initial = get_object_or_404(TubeOutsourcingOrder.objects.select_related('schedule_product'), pk=order_id)
    require_saved_order_access(request, initial, permission)
    if kind == 'CANCEL' and initial.is_plan and (initial.sewing_group_id or initial.sewing_members.exists()):
        from .sewing_groups import lock_sewing_group_rows
        from .plan_models import SewingGroupRecord
        members = lock_sewing_group_rows(initial)
        host = next(member for member in members if member.pk == order_id)
        require_matching_etag(request, host)
        for member in members:
            require_saved_order_access(request, member, permission)
        if SewingGroupRecord.objects.filter(order_id=host.sewing_group_id or host.pk).exists():
            raise Conflict('总单已发生收发，不能取消。')
        for member in members:
            values = data if member.pk == host.pk else {**data, 'client_request_id': uuid4()}
            result = _apply_locked_action(member, kind, values, request, permission, payload_hash,
                plan_dispatch=False, group_etag_checked=True)
            if member.pk == host.pk:
                host_result = result
        return host_result
    # 先共同产品锁，后本单锁；与D1入库、D2保存和旧直接交接保持同一顺序。
    lock_source_product(initial.product_line_id, initial.source_kind)
    order = TubeOutsourcingOrder.objects.select_for_update(of=('self',)).select_related(
        'schedule_product', 'product_line', 'zone__warehouse', 'craft').get(pk=order_id)
    require_saved_order_access(request, order, permission)
    return _apply_locked_action(order, kind, data, request, permission, payload_hash, plan_dispatch=plan_dispatch)


def _apply_locked_action(order, kind, data, request, permission, payload_hash, *, plan_dispatch, group_etag_checked=False):
    if order.is_plan and kind == 'DISPATCH':
        raise Conflict('委外总单请使用分次实际外发。')
    if order.plan_id and not plan_dispatch:
        raise Conflict('实际外发记录由委外总单统一办理。')
    if order.is_plan and order.dispatch_batches.exists():
        raise Conflict('总单已经发生外发，不能取消历史记录。')
    if not plan_dispatch and not group_etag_checked:
        require_matching_etag(request, order)
    if order.status != 'PENDING_DISPATCH':
        raise Conflict('只有待外发原单可以发出或取消，请刷新查看当前状态。')
    if kind == 'CANCEL' and internal_sewing_assignment_in_use(order):
        raise Conflict('本厂车缝分工已有工价送审、领料、报工或入库记录，不能取消总单。')
    lines = list(order.lines.select_for_update(of=('self',)).order_by('pk'))
    materials = list(order.materials.select_for_update(of=('self',)).select_related('order_line', 'zone').order_by('pk'))
    if not lines and not (kind == 'CANCEL' and order.source_snapshot.get('sewing_part_assignments', {}).get('internal')):
        _fail('原单没有可办理明细，不能提交。')
    before = {'status': order.status, 'version': order.version}
    movements = []
    context = None
    prepared_materials = []
    if kind == 'DISPATCH':
        product, craft = source_product(request, order.schedule_product_id, permission,
            source_kind=order.source_kind, craft_id=order.craft_id)
        if craft.pk != order.craft_id:
            raise Conflict('当前加工工艺与原单不一致，请取消后重新创建。')
        zone = source_zone(order.source_kind, order.zone_id)
        material_inputs = frozen_material_inputs(materials)
        material_stock_lines = lock_material_sources(product, material_inputs, source_kind=order.source_kind,
                                                    frozen_materials=materials)
        # 同一事件在库存余额前锁定，且不引入采购批次查询。
        if order.source_kind not in DIRECT_SOURCES:
            for line in lines:
                _lock_source({'source_type': MOVEMENT_SOURCE, 'source_line_id': line.pk}, 'OUT')
        prepare, craft_args = prepare_tube_source, {}
        if order.source_kind in CUTTING_SOURCES:
            from .cutting_sources import prepare_cutting_source
            prepare, craft_args = prepare_cutting_source, {'craft': craft}
        context = prepare(schedule_product=product, source_kind=order.source_kind, zone=zone,
            requested={str(line.component_identity): line.quantity for line in lines}, expected_revision=None,
            exclude_order_id=order.pk, require_revision=False, additional_stock_lines=material_stock_lines,
            plan_mode=bool(order.plan_id), **craft_args)
        frozen = {str(value.pk): value for value in materials}
        prepared_materials = prepare_materials(product, material_inputs, exclude_order_id=order.pk,
                                               frozen=frozen, source_kind=order.source_kind, plan_mode=bool(order.plan_id))
        # 在可能的锁等待后重新检查当前计划、工艺权限和库区。
        product, craft = source_product(request, order.schedule_product_id, permission,
            source_kind=order.source_kind, craft_id=order.craft_id)
        if craft.pk != order.craft_id:
            raise Conflict('当前加工工艺已变化，请取消后重新创建。')
        source_zone(order.source_kind, order.zone_id)
        factories = {line.factory_id for line in [*lines, *materials]}
        locked_factories = list(OutsourcingFactory.objects.select_for_update(of=('self',))
                                .filter(pk__in=factories).order_by('pk'))
        visible = set(source_factories(request, craft, permission).filter(pk__in=factories).values_list('pk', flat=True))
        if {factory.pk for factory in locked_factories} != factories or visible != factories:
            _fail('加工厂不存在、已停用或不再获授权办理本单加工工艺，请取消后重建。')
        by_component = {row['component_identity']: row for row in context['rows']}
        for line in lines:
            current = by_component.get(str(line.component_identity))
            if current is None:
                raise Conflict('当前BOM不再包含原单部位，请取消后重新创建。')
            _matching_frozen_line(line, current, order.source_kind)
    # 解除本单预留后，底层扣库仍保护所有其他待发单。失败会回滚此状态及整单流水。
    order.status = 'PROCESSING' if kind == 'DISPATCH' else 'CANCELLED'
    order.version += 1
    order.updated_by_employee = request.employee
    order.save(update_fields=['status', 'version', 'updated_by_employee', 'updated_at'])
    material_movements = []
    if kind == 'DISPATCH':
        by_component = {row['component_identity']: row for row in context['rows']}
        for line in lines:
            row = by_component[str(line.component_identity)]
            if order.source_kind in DIRECT_SOURCES:
                continue
            identity = line.input_identity
            balance = PublicStockBalance.objects.filter(stock_kind=identity['stock_kind'],
                identity_key=identity['identity_key'], unit_id=identity['unit_id'], zone_id=order.zone_id,
                quality='AVAILABLE').first()
            if not balance:
                raise Conflict('原单来源库区公共库存已不足，请刷新后重新复核。')
            snapshot = _json({'order_number': order.public_order_number, 'source_kind': order.source_kind,
                'actual_dispatch_date': str(data['actual_dispatch_date']), 'actor_name': request.employee.display_name,
                'factory_id': str(line.factory_id), 'factory_name': line.snapshot.get('factory_name', ''),
                'quantity': str(line.quantity), 'stock_quantity': str(line.stock_quantity),
                'meters': line.snapshot.get('meters'), 'public_identity': line.input_identity,
                'saved_bom_line_id': str(line.bom_line_id), 'current_bom_line_id': row['bom_line_id'],
                'source_revision': context['source_revision'], 'client_request_id': str(data['client_request_id'])})
            movement = debit_public_stock(balance_id=balance.pk, quantity=line.stock_quantity,
                source_type=MOVEMENT_SOURCE, source_id=order.pk, source_line_id=line.pk,
                actor_employee=request.employee, production_task=product.schedule.production_task_id,
                product_line=order.product_line_id, bom_line=row['bom_line_id'], snapshot=snapshot)
            movements.append({'line_id': str(line.pk), 'movement_id': str(movement.pk),
                'before_quantity': str(movement.before_quantity), 'after_quantity': str(movement.after_quantity),
                'meter_quantity': str(movement.meter_quantity) if movement.meter_quantity is not None else None})
            if order.source_kind == 'RAW_PIPE':
                requirement = get_object_or_404(OrderMaterialRequirement,
                    pk=row['snapshot']['requirement_id'], product_line_id=order.product_line_id,
                    component_identity=line.component_identity)
                requirement.outsourcing_issued_quantity += line.quantity
                requirement.save(update_fields=['outsourcing_issued_quantity', 'updated_at'])
        if order.source_kind == 'METAL' and not order.plan_id:
            assert_tube_reports_cover_usage(order.product_line_id)
        elif order.source_kind == 'SEWING' and not order.plan_id:
            from apps.inventory.sewing_processing_services import assert_sewing_reports_cover_usage
            assert_sewing_reports_cover_usage(order.product_line_id)
        material_movements = dispatch_materials(order, materials, prepared_materials, request)
    record = TubeOutsourcingAction.objects.create(order=order, kind=kind,
        client_request_id=data['client_request_id'], request_payload_hash=payload_hash,
        actual_dispatch_date=data.get('actual_dispatch_date'), remark=data.get('remark', ''),
        actor_employee=request.employee, snapshot=_json({'quantity': sum(line.quantity for line in lines),
            'source_revision': context['source_revision'] if context else None, 'movements': movements,
            'material_movements': material_movements}))
    write_audit_log(object_type='TUBE_OUTSOURCING_ORDER', object_id=order.pk,
        action='DISPATCH_CONFIRMED' if kind == 'DISPATCH' else 'CANCELLED', actor_employee=request.employee,
        before_data=before, after_data={'order_number': order.public_order_number, 'status': order.status,
            'version': order.version, 'source_kind': order.source_kind, 'action_id': str(record.pk),
            'client_request_id': str(record.client_request_id), 'actual_dispatch_date': str(record.actual_dispatch_date)
            if record.actual_dispatch_date else None, 'remark': record.remark, **record.snapshot},
        **order.audit_context, request=request)
    return order, record, True
