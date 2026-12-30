"""多色合单共用一次操作凭证，各个产品沿用原有裁片及部位记账。"""
from uuid import uuid4

from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control import module_policy
from apps.core.api.concurrency import PreconditionRequired, require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.inventory.public_stock_cutover import stock_write_transaction

from .material_flow import lock_request
from .models import TubeOutsourcingOrder, TubePlanReceipt, TubePlanRecordCorrection
from .plan_models import SewingGroupRecord
from .plan_services import VOIDED_REQUEST_MESSAGE, _dispatch_plan_batch, receive_locked_plan
from .plan_correction_services import CorrectionRequestConflict, correct_locked_plan_record
from .services import _json_hash
from .sewing_group_materials import group_factories, group_material_options, issue_shared_materials, void_shared_materials
from .sewing_groups import lock_sewing_group_rows, sewing_group_orders
from .tube_selectors import DISPATCH_PERMISSION, RETURN_PERMISSION, require_saved_order_access, saved_orders_for_permission
from .source_access import allowed_source_kinds, require_source


def is_sewing_group(order):
    return bool(order.sewing_group_id or order.sewing_members.exists())


def group_scope(order, permission, request):
    if not module_policy.has_permission(request, permission):
        raise PermissionDenied('当前账号缺少本次收发操作权限。')
    require_saved_order_access(request, order, permission)
    if not is_sewing_group(order):
        raise ValidationError('该单不是多产品委外合单。')
    plans = sewing_group_orders(order).filter(pk__in=saved_orders_for_permission(request, permission).values('pk')).select_related(
        'product_line__production_task', 'craft', 'schedule_product__schedule')
    return [plan for plan in plans if plan.status != 'CANCELLED'
            and plan.source_snapshot.get('sewing_part_assignments', {}).get('has_external', True)]


def shared_options(order, request):
    plans = group_scope(order, DISPATCH_PERMISSION, request)
    if not plans or order.craft.outsourcing_code != 'SEWING' or 'PUBLIC_PIECE' not in allowed_source_kinds(request, DISPATCH_PERMISSION):
        return {'material_rows': [], 'factories': []}
    rows, _ = group_material_options(plans, request)
    return {'material_rows': list(rows.values()), 'factories': list(group_factories(plans, request).values('id', 'name', 'remark'))}


def grouped_record_data(order, *, allowed_plan_ids):
    root_id = order.sewing_group_id or order.pk
    ids = {str(pk) for pk in allowed_plan_ids}
    visible_factories = {str(pk) for pk in TubeOutsourcingOrder.objects.filter(pk__in=ids).values_list('lines__factory_id', flat=True)}
    output = []
    for row in SewingGroupRecord.objects.filter(order_id=root_id, voided_at__isnull=True):
        products = [p for p in row.product_records if p['plan_id'] in ids]
        materials = [m for m in row.shared_materials if m['factory_id'] in visible_factories]
        if not products and not materials:
            continue
        output.append({'id': str(row.pk), 'record_number': row.record_number, 'record_kind': row.kind,
                       'client_request_id': str(row.client_request_id), 'business_date': str(row.business_date),
                       'remark': row.remark, 'products': products, 'materials': materials,
                       'can_correct': len(products) == len(row.product_records) and len(materials) == len(row.shared_materials)})
    return output


def _locked_group(order_id, permission, request):
    host = get_object_or_404(TubeOutsourcingOrder, pk=order_id, is_plan=True)
    require_saved_order_access(request, host, permission)
    if not is_sewing_group(host):
        raise ValidationError('该单不是多产品委外合单。')
    plans = lock_sewing_group_rows(host)
    host = next(plan for plan in plans if plan.pk == order_id)
    scope = {p.pk: p for p in group_scope(host, permission, request)}
    if host.pk not in scope:
        raise Http404
    return host, plans, scope


def _touch_group(plans, request):
    TubeOutsourcingOrder.objects.filter(pk__in=[p.pk for p in plans]).update(
        updated_at=timezone.now(), version=F('version') + 1, updated_by_employee=request.employee)


@stock_write_transaction
def group_fulfillment(*, order_id, data, request, kind, permission=None):
    from apps.core.numbering import next_business_number

    if not request.headers.get('If-Match'):
        raise PreconditionRequired()
    permission = (permission or DISPATCH_PERMISSION) if kind == 'DISPATCH' else RETURN_PERMISSION
    lock_request('sewing-group-action', data['client_request_id'])
    host, plans, scope = _locked_group(order_id, permission, request)
    root_id = host.sewing_group_id or host.pk
    digest = _json_hash({'order': root_id, 'kind': kind, 'actor': request.employee.pk, 'data': data})
    existing = SewingGroupRecord.objects.filter(client_request_id=data['client_request_id']).first()
    if existing:
        if existing.request_payload_hash != digest:
            raise CorrectionRequestConflict('该提交编号已用于另一笔收发。')
        if kind == 'DISPATCH' and existing.voided_at:
            raise Conflict(VOIDED_REQUEST_MESSAGE)
        return host, False
    require_matching_etag(request, host)
    products = data['products']
    ids = {row['plan_id'] for row in products}
    if len(ids) != len(products) or ids - scope.keys():
        raise ValidationError({'products': '产品重复或不属于本单可办理的产品。'})
    if not scope:
        raise ValidationError('本单没有可办理的外厂部位。')
    if data.get('materials') and host.craft.outsourcing_code != 'SEWING':
        raise ValidationError({'materials': '丝印和喷塑外发不附带辅料。'})
    date = data['actual_dispatch_date' if kind == 'DISPATCH' else 'receipt_date']
    record = SewingGroupRecord(order_id=root_id, kind=kind, business_date=date,
        record_number=next_business_number('OUTSOURCING_ORDER' if kind == 'DISPATCH' else 'TUBE_OUTSOURCING_RECEIPT', date),
        client_request_id=data['client_request_id'], request_payload_hash=digest,
        actor_employee=request.employee, remark=data.get('remark', ''))
    for product in products:
        plan = scope[product['plan_id']]
        if kind == 'DISPATCH':
            for batch in product['batches']:
                child_id = uuid4()
                _dispatch_plan_batch(plan, {**batch, 'client_request_id': child_id, 'actual_dispatch_date': date,
                                           'remark': record.remark}, request, digest, permission=permission)
                child = TubeOutsourcingOrder.objects.get(plan=plan, client_request_id=child_id)
                record.product_records.append({'plan_id': str(plan.pk), 'record_id': str(child.pk)})
        else:
            child_id = uuid4()
            receive_locked_plan(plan, {**product, 'warehouse_id': data['warehouse_id'], 'receipt_date': date,
                                       'remark': record.remark, 'client_request_id': child_id}, request, digest)
            receipt = TubePlanReceipt.objects.get(order=plan, client_request_id=child_id)
            record.product_records.append({'plan_id': str(plan.pk), 'record_id': str(receipt.pk)})
    if kind == 'DISPATCH':
        record.shared_materials = issue_shared_materials(record, list(scope.values()), data.get('materials', []), request)
    record.save(force_insert=True)
    write_audit_log(object_type='TUBE_OUTSOURCING_ORDER', object_id=root_id, action='GROUP_' + kind,
        actor_employee=request.employee, after_data={'record_id': str(record.pk), 'record_number': record.record_number,
            'product_records': record.product_records, 'shared_materials': record.shared_materials},
        **host.audit_context, request=request)
    _touch_group(plans, request)
    return host, True


@stock_write_transaction
def correct_group(*, order_id, data, request):
    if not request.headers.get('If-Match'):
        raise PreconditionRequired()
    lock_request('plan-record-correction', data['client_request_id'])
    kind = data['record_kind']
    permission = DISPATCH_PERMISSION if kind == 'DISPATCH' else RETURN_PERMISSION
    host, plans, scope = _locked_group(order_id, permission, request)
    root_id = host.sewing_group_id or host.pk
    record = get_object_or_404(SewingGroupRecord.objects.select_for_update(), pk=data['record_id'], order_id=root_id, kind=kind)
    digest = _json_hash({'order': root_id, 'actor': request.employee.pk, 'data': data})
    old = TubePlanRecordCorrection.objects.filter(client_request_id=data['client_request_id']).first()
    if old:
        if old.request_payload_hash != digest:
            raise CorrectionRequestConflict('该编号已用于另一笔更正。')
        return host, old, False
    require_matching_etag(request, host)
    if record.voided_at:
        raise Conflict('本次记录已作废。')
    permitted = {str(pk) for pk in scope}
    if any(p['plan_id'] not in permitted for p in record.product_records):
        raise ValidationError('整批更正须有权办理该批全部产品。')
    if record.shared_materials:
        require_source(request, DISPATCH_PERMISSION, 'PUBLIC_PIECE')
        factories = {str(pk) for pk in group_factories(list(scope.values()), request).values_list('pk', flat=True)} if scope else set()
        if any(m['factory_id'] not in factories for m in record.shared_materials):
            raise ValidationError('缺少办理本批部分加工厂辅料的权限。')
    details = {str(p['record_id']): p['lines'] for p in data.get('products', [])}
    if data['operation'] == 'UPDATE' and (len(details) != len(data['products']) or
            set(details) != {r['record_id'] for r in record.product_records}):
        raise ValidationError({'products': '调整应包含原批全部产品凭证。'})
    correction = TubePlanRecordCorrection(order=host, client_request_id=data['client_request_id'], request_payload_hash=digest,
        record_id=record.pk, record_kind=kind, operation=data['operation'], actor_employee=request.employee,
        before_data={'number': record.record_number, 'business_date': str(record.business_date)})
    by_id = {str(pk): p for pk, p in scope.items()}
    for link in record.product_records:
        subdata = {**data, 'client_request_id': uuid4(), 'record_id': link['record_id']}
        if details:
            subdata['lines'] = details[link['record_id']]
        correct_locked_plan_record(by_id[link['plan_id']], subdata, request, digest)
    if data['operation'] == 'DELETE':
        correction.stock_movements = void_shared_materials(record, correction, request)
        record.voided_at = timezone.now()
    else:
        record.business_date = data['business_date']
    correction.after_data = {'number': record.record_number, 'business_date': str(record.business_date),
                             'voided': bool(record.voided_at)}
    correction.save(force_insert=True)
    record.save(update_fields=['business_date', 'voided_at', 'updated_at'])
    write_audit_log(object_type='TUBE_OUTSOURCING_ORDER', object_id=root_id, action='GROUP_RECORD_CORRECTED',
        actor_employee=request.employee, before_data=correction.before_data,
        after_data={**correction.after_data, 'record_id': str(record.pk), 'stock_movements': correction.stock_movements},
        **host.audit_context, request=request)
    _touch_group(plans, request)
    return host, correction, True
