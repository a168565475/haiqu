"""同一次交仓的多个款色。批次由包含请求编号的整份申请摘要识别，原单仍逐款记账。"""
from collections import defaultdict
from uuid import uuid5

from django.db import transaction
from django.db.models import Sum
from django.http import Http404
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired, etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.material_issues.models import MaterialIssue
from .assembly_receipts import confirm_pending_assembly_receipt, lock_assembly_receipt_source
from .internal_receipt_quantities import ReceiptQuantityError
from .internal_receipt_services import _create_receipt, _prior_receipt, confirm_receipt, receipt_submission, require_operator
from .models import FinishedGoodsReceipt, InternalSemiFinishedReceipt
from .public_stock_cutover import stock_write_transaction
from .public_stock_services import lock_public_stock_locations
from .receipt_permissions import receipt_plans_for_category
from .selectors import scoped_finished_receipts
from .services import lock_finished_goods_locations, packaging_values
from .tube_processing_services import lock_tube_product_scope


def _lock_products(product_ids):
    # 先锁齐所有领料，再锁同一排产，避免与同时办理第二款的单色申请互相等待。
    ids = sorted(set(product_ids))
    list(MaterialIssue.objects.filter(product_line_id__in=ids).order_by('pk')
         .select_for_update(of=('self',)).values_list('pk', flat=True))
    for product_id in ids:
        lock_tube_product_scope(product_id)


@stock_write_transaction
def submit_color_batch(request, data, *, warehouse_direct=False):
    actor, payload_hash = receipt_submission(request, data, warehouse_direct)
    category = data['plan_category']
    root = data['request_id']
    first = dict(schedule_product_id=data['schedule_product_id'], lines=data['lines'], remark=data.get('remark', ''),
                 etag=request.headers.get('If-Match'))
    if warehouse_direct:
        first['zone_id'] = data['zone_id']
    products = [first, *data['other_products']]
    if not first['etag']:
        raise PreconditionRequired()
    keys = [root, *(uuid5(root, str(row['schedule_product_id'])) for row in products[1:])]
    previous = [_prior_receipt(request, key, payload_hash, warehouse_direct=warehouse_direct) for key in keys]
    if all(previous):
        return previous, True
    if any(previous):
        raise Conflict('本批入库原单不完整，请核对原单。')
    ids = [row['schedule_product_id'] for row in products]
    plans = receipt_plans_for_category(request, category, warehouse_direct=warehouse_direct).filter(pk__in=ids)
    sources = {plan.pk: plan for plan in plans}
    if len(sources) != len(ids):
        raise Http404
    if len({plan.schedule_id for plan in sources.values()}) != 1:
        raise ValidationError({'other_products': '只能一起提交同一排产单、同一工序的款色。'})
    _lock_products(plan.product_line_id for plan in sources.values())
    if warehouse_direct:
        lock_public_stock_locations({row['zone_id'] for row in products})
    receipts = []
    for row, key in zip(products, keys):
        plan = sources[row['schedule_product_id']]
        label = plan.product_line.color_name_snapshot or plan.product_line.product_name_snapshot
        values = dict(request_id=key, schedule_product_id=plan.pk, plan_category=category,
                      receipt_date=data['receipt_date'], remark=row.get('remark', ''), lines=row['lines'])
        if warehouse_direct:
            values['zone_id'] = row['zone_id']
        try:
            receipt, _ = _create_receipt(request, values, actor, payload_hash, row['etag'],
                                         batch_size=len(products), warehouse_direct=warehouse_direct)
        except PreconditionFailed as exc:
            raise PreconditionFailed(f'{label}的可入数量已变化，请刷新该款色后重试。') from exc
        except ReceiptQuantityError as exc:
            raise ValidationError({'detail': f'{label} · {exc}', 'code': exc.code}) from exc
        receipts.append(receipt)
    return receipts, False


def _check_batch(request, items, batch, supplied):
    if not request.headers.get('If-Match'):
        raise PreconditionRequired()
    if request.headers['If-Match'] != items[0]['etag']:
        raise PreconditionFailed()
    if len(supplied) != len(items):
        raise Http404
    if len({row.status for row in supplied}) != 1:
        raise Conflict('该批次的确认状态已变化，请刷新后核对。')
    # 只允许完整确认本批尚待处理的原单。已确认的相同请求交由单据服务核对位置并返回。
    if supplied[0].status == 'PENDING' and set(batch.filter(status='PENDING').values_list('pk', flat=True)) != {
        row.pk for row in supplied
    }:
        raise Conflict('本批次待入库单已变化，请刷新后核对。')


@stock_write_transaction
def confirm_semi_batch(request, items):
    require_operator(request, permission='confirm_internalsemifinishedreceipt')
    ids = [item['id'] for item in items]
    rows = InternalSemiFinishedReceipt.objects.select_related('schedule_product').filter(pk__in=ids)
    receipts = list(rows)
    if len(receipts) != len(items):
        raise Http404
    first = receipts[0]
    if first.plan_category not in ('CUTTING', 'SEWING') or not first.source_snapshot.get('batch_size'):
        raise ValidationError({'items': '请选择一次提交的裁片或车缝入库单。'})
    plans = receipt_plans_for_category(request, first.plan_category, confirmation=True)
    if plans.filter(pk__in=[r.schedule_product_id for r in receipts]).count() != len(items):
        raise Http404
    _lock_products(r.schedule_product.product_line_id for r in receipts)
    batch = InternalSemiFinishedReceipt.objects.filter(request_payload_hash=first.request_payload_hash,
        plan_category=first.plan_category, schedule_product__schedule_id=first.schedule_product.schedule_id,
        receipt_date=first.receipt_date, actor_employee_id=first.actor_employee_id)
    supplied = list(batch.filter(pk__in=ids).order_by('pk').select_for_update(of=('self',)))
    _check_batch(request, items, batch, supplied)
    if supplied[0].status == 'PENDING':
        lock_public_stock_locations({item['zone_id'] for item in items})
    return [confirm_receipt(request, item['id'], zone_id=item['zone_id'], expected_etag=item['etag'])
            for item in items]


def _check_shared_locations(items, receipts, locations):
    # 同一库位先合计各色所需箱位。逐单写入后的临时占用会随整批回退，不能当作仓库原有占用提示。
    by_id = {row.pk: row for row in receipts}
    required = defaultdict(int)
    for item in items:
        row = by_id[item['id']]
        if item['etag'] != etag_for_instance(row):
            raise PreconditionFailed()
        per_box = item.get('quantity_per_box', row.quantity_per_box)
        required[item['location_id']] += packaging_values(row.received_quantity, per_box)[2] or 0
    occupied = dict(FinishedGoodsReceipt.objects.filter(
        location_id__in=required, status='CONFIRMED', remaining_quantity__gt=0,
    ).order_by().values('location_id').annotate(used=Sum('remaining_box_slots')).values_list('location_id', 'used'))
    for pk, needed in required.items():
        location = locations[str(pk)]
        if location.capacity_box_slots is not None:
            available = location.capacity_box_slots - (occupied.get(pk) or 0)
            if needed > available:
                raise ValidationError({'items': f'库位 {location.location_number} 本批需 {needed} 个箱位，'
                                                f'剩余 {available} 个，请调整库位。本批未入库。'})


@transaction.atomic
def confirm_finished_batch(request, items):
    ids = [item['id'] for item in items]
    allowed = scoped_finished_receipts(FinishedGoodsReceipt.objects.filter(
        pk__in=ids, assembly_source__isnull=False), request, 'inventory.confirm_finishedgoodsreceipt')
    if allowed.count() != len(items):
        raise Http404
    first = lock_assembly_receipt_source(ids[0])
    batch = FinishedGoodsReceipt.objects.filter(assembly_source__payload_hash=first.payload_hash,
        assembly_source__receipt_date=first.receipt_date,
        assembly_source__schedule_product__schedule_id=first.schedule_product.schedule_id,
        submitted_by_employee_id=first.receipt.submitted_by_employee_id)
    supplied = list(batch.filter(pk__in=ids).order_by('pk').select_for_update(of=('self',)))
    _check_batch(request, items, batch, supplied)
    if supplied[0].status == 'PENDING':
        location_ids = {item['location_id'] for item in items}
        locations = lock_finished_goods_locations(location_ids)
        if len(locations) != len(location_ids):
            raise ValidationError({'items': '成品库位不存在，请重新选择。'})
        if len(location_ids) < len(items):
            _check_shared_locations(items, supplied, locations)
    return [confirm_pending_assembly_receipt(request, item['id'],
            {key: item[key] for key in ('location_id', 'quantity_per_box') if key in item},
            expected_etag=item['etag']) for item in items]
