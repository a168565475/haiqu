from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.core.api.concurrency import require_matching_etag
from apps.core.audit import write_audit_log
from apps.core.daily_numbering import next_daily_business_number
from apps.outsourcing.models import OutsourcingFactory
from .exceptions import FinanceConflict
from .manual_payable_services import term_snapshot
from .outsource_payable_models import OutsourceCoverageClaim, OutsourcePayable, outsource_payable_enabled
from .payable_cut_off import assert_after_cut_off
from .purchase_payable_models import PurchasePayableStatus as Status


SOURCE_FIELDS = ('source_number', 'order_id', 'order_number', 'production_task_id', 'production_task_number',
                 'product_name', 'craft_name', 'factory_id', 'factory_name', 'part_name', 'unit', 'business_date',
                 'business_month', 'reference_unit_price', 'price_unit', 'unit_area_sqm', 'source_snapshot')
COVERAGE_FIELDS = ('coverage_reference', 'coverage_quantity', 'coverage_amount')
MANUAL_FIELDS = ('manual_coverage_quantity', 'manual_coverage_amount')
EDITABLE = (Status.WAITING_PRICE, Status.WAITING_FINANCE_CONFIRM)
TERMS_START = date(2026, 12, 1)


def _snapshot(row):
    return {k: getattr(row, k) for k in ('number','source_id','source_line_id','quantity','business_date','factory_id',
            'status','price_unit','unit_area_sqm','unit_price','amount','adjustment_of_id',*COVERAGE_FIELDS, *MANUAL_FIELDS)}


def _audit(row, action, actor, request, before=None):
    write_audit_log(object_type='OUTSOURCE_PAYABLE', object_id=row.pk, action=action, actor_employee=actor,
                    request=request, context_type='PRODUCTION_TASK' if row.production_task_id else '',
                    context_id=row.production_task_id, before_data=before, after_data=_snapshot(row))


def _set_terms(row, months):
    row.payment_term_months = months if row.business_month >= TERMS_START else None
    row.due_month = None
    if row.payment_term_months is not None:
        year, month = divmod(row.business_month.year * 12 + row.business_month.month - 1 + months, 12)
        row.due_month = date(year, month + 1, 1)


def _factory_terms(row):
    if row.factory_id:
        row.payment_term_months, row.due_month = term_snapshot(row.factory, row.business_date)
    else:
        row.payment_term_months = row.due_month = None


def _source_values(source, prior=None):
    values = {key: source.get(key) for key in SOURCE_FIELDS}
    values['business_month'] = source['business_date'].replace(day=1)
    for key in ('reference_unit_price','unit_area_sqm'):
        if values[key] is not None:
            values[key] = Decimal(str(values[key]))
    for key in ('factory_id','production_task_id','order_id'):
        if values[key]:
            values[key] = UUID(str(values[key]))
    snapshot = dict(source.get('source_snapshot') or {})
    snapshot['billing_factory_id'] = str(values['factory_id'] or '')
    snapshot['billing_unit_area_sqm'] = str(values['unit_area_sqm']) if values['unit_area_sqm'] else None
    values['source_snapshot'] = snapshot
    if prior and not values['factory_id'] and not prior.source_snapshot.get('billing_factory_id'):
        values.update(factory_id=prior.factory_id, factory_name=prior.factory_name)
    if prior and not values['unit_area_sqm'] and not prior.source_snapshot.get('billing_unit_area_sqm'):
        values['unit_area_sqm'] = prior.unit_area_sqm
    return values


def _bucket(values):
    return tuple(values[k] for k in ('factory_id', 'business_month', 'price_unit', 'unit', 'unit_area_sqm'))


def _amount(row):
    total = row.prior_quantity + row.quantity
    gross = row.value_at_price(total)
    if gross is None:
        return None
    external = row.value_at_price(row.coverage_quantity)
    manual = row.value_at_price(row.manual_coverage_quantity)
    amount = gross - row.coverage_amount - row.manual_coverage_amount - row.prior_amount
    difference = row.coverage_amount - external + row.manual_coverage_amount - manual
    if max(abs(gross), abs(amount), abs(difference), abs(row.coverage_amount - external),
           abs(row.manual_coverage_amount - manual)) >= Decimal('1e20'):
        raise ValidationError({'amount': '本行加工费超过金额字段可保存的范围，请核对数量、面积和单价。'})
    if not row.factory_id:
        return None
    # 原单已扣除的旧账仍在同厂往来内，撤单须冲减实际总额（包括原手录部分）。
    if not row.adjustment_of_id and row.coverage_quantity + row.manual_coverage_quantity > total:
        return None
    if external != row.coverage_amount or manual != row.manual_coverage_amount:
        return None
    return amount


def void_pending(row, actor, request):
    if row.status in EDITABLE:
        before = _snapshot(row)
        _apply_coverage(row, dict(coverage_reference='', coverage_amount=0, coverage_quantity=0))
        row.status = Status.VOID
        row.save(update_fields=['status',*COVERAGE_FIELDS,'updated_at'])
        _audit(row, 'SOURCE_VOID', actor, request, before)


def _pending(row, values, qty, actor, request, *, basis=None, confirmed=(), original=None):
    prior_qty = sum((r.quantity for r in confirmed), Decimal(0))
    prior_amount = sum((r.amount for r in confirmed), Decimal(0))
    changed = (row._state.adding or row.status == Status.VOID or row.quantity != qty
               or row.prior_quantity != prior_qty or row.prior_amount != prior_amount
               or any(getattr(row, field) != value for field,value in values.items()))
    if not changed:
        return
    before = None if row._state.adding else _snapshot(row)
    refresh_terms = (row._state.adding or row.factory_id != values['factory_id']
                     or row.business_month < TERMS_START <= values['business_month'])
    for field, value in values.items():
        setattr(row, field, value)
    term_origin = basis or (original if original and original.factory_id == row.factory_id else None)
    if term_origin and not (term_origin.business_month < TERMS_START <= row.business_month):
        _set_terms(row, term_origin.payment_term_months)
    elif refresh_terms:
        _factory_terms(row)
    else:
        _set_terms(row, row.payment_term_months)
    row.quantity, row.prior_quantity, row.prior_amount = qty, prior_qty, prior_amount
    preserved_price = basis is not None and (prior_qty > 0 or prior_amount != 0)
    row.unit_price = basis.unit_price if preserved_price else None
    if basis:
        for field in (*COVERAGE_FIELDS, *MANUAL_FIELDS):
            setattr(row, field, getattr(basis, field))
    row.priced_at = row.pricing_by_employee = None
    row.amount = _amount(row)
    row.status = Status.WAITING_FINANCE_CONFIRM if row.amount is not None else Status.WAITING_PRICE
    if row._state.adding:
        row.number = next_daily_business_number('OUTSOURCE_PAYABLE')
    row.save()
    _audit(row, 'SOURCE_SYNC', actor, request, before)


def _sync_line(kind, head_id, line_id, data, history, actor, request):
    root = history[0] if history else None
    quantity = Decimal(str(data['quantity'])) if data else Decimal(0)
    if not root or root.status != Status.WAITING_PAYMENT:
        if quantity:
            row = root or OutsourcePayable(source_kind=kind, source_id=head_id, source_line_id=line_id)
            _pending(row, _source_values(data, root), quantity, actor, request)
        elif root:
            void_pending(root, actor, request)
        return

    # 月份或加工厂更正时，原归属冲回，实际归属重新计价。原单和每次已确认调整均保持原样。
    buckets = defaultdict(list)
    for row in history:
        if row.status != Status.VOID:
            buckets[_bucket(vars(row))].append(row)
    target = _source_values(data, root) if quantity else None
    target_key = _bucket(target) if target else None
    if target:
        buckets.setdefault(target_key, [])
    revision = max(r.revision for r in history)
    for key, group in buckets.items():
        posted = [r for r in group if r.status == Status.WAITING_PAYMENT]
        pending = next((r for r in group if r.status in EDITABLE), None)
        delta = (quantity if key == target_key else 0) - sum(r.quantity for r in posted)
        if not delta:
            if pending:
                void_pending(pending, actor, request)
            continue
        basis = posted[-1] if posted else None
        values = target if key == target_key else {field: getattr(basis,field) for field in SOURCE_FIELDS}
        if not pending:
            revision += 1
            pending = OutsourcePayable(source_kind=kind, source_id=head_id, source_line_id=line_id,
                                       revision=revision, adjustment_of=root)
        _pending(pending, values, delta, actor, request, basis=basis, confirmed=posted, original=root)


@transaction.atomic
def sync_source(*, source_kind, source_id, rows, actor_employee=None, request=None):
    """调用方已锁定原回货/交接，传本次生效的全组明细；空组表示来源撤回。"""
    history = defaultdict(list)
    locked = OutsourcePayable.objects.select_for_update().filter(source_kind=source_kind, source_id=source_id)
    for row in locked.order_by('source_line_id', 'revision'):
        history[row.source_line_id].append(row)
    for data in rows:
        key = UUID(str(data['source_line_id']))
        _sync_line(source_kind, source_id, key, data, history.pop(key, []), actor_employee, request)
    for key, previous in history.items():
        _sync_line(source_kind, source_id, key, None, previous, actor_employee, request)


def _editable(request, pk):
    hint = get_object_or_404(OutsourcePayable.objects.only('adjustment_of_id'), pk=pk)
    if hint.adjustment_of_id:
        # 与来源同步共用原单优先的锁序，跨月变更的冲回与新计不会交叉确认。
        OutsourcePayable.objects.select_for_update().get(pk=hint.adjustment_of_id)
    row = get_object_or_404(OutsourcePayable.objects.select_for_update(), pk=pk)
    require_matching_etag(request, row)
    if row.status not in EDITABLE:
        raise FinanceConflict('PAYABLE_NOT_EDITABLE', '当前外发应付已确认或原来源已撤销。')
    return row


def _apply_coverage(row, data):
    if not any(field in data for field in COVERAGE_FIELDS):
        return
    previous = row.coverage_reference
    for field in COVERAGE_FIELDS:
        setattr(row, field, data[field])
    if row.coverage_reference:
        claim, _ = OutsourceCoverageClaim.objects.get_or_create(reference=row.coverage_reference,
                                                                defaults={'origin_id': row.adjustment_of_id or row.pk})
        if claim.origin_id != (row.adjustment_of_id or row.pk):
            raise FinanceConflict('COVERAGE_ALREADY_LINKED','这条旧账凭证已关联其他外发来源，请核对原账行号。')
    if previous and previous != row.coverage_reference and not OutsourcePayable.objects.filter(
            coverage_reference=previous).exclude(pk=row.pk).exclude(status=Status.VOID).exists():
        OutsourceCoverageClaim.objects.filter(reference=previous, origin_id=row.adjustment_of_id or row.pk).delete()


@transaction.atomic
def update_pricing(request, payable_id, data):
    row = _editable(request, payable_id)
    before = _snapshot(row)
    if 'factory_id' in data and data['factory_id'] != row.factory_id:
        if row.source_snapshot.get('billing_factory_id') or row.prior_quantity:
            raise FinanceConflict('SOURCE_FACTORY_FIXED', '请在原来源核对已确定的加工厂。')
        factories = OutsourcingFactory.objects.filter(status='ACTIVE')
        if craft := row.source_snapshot.get('craft_id'):
            factories = factories.filter(craft_links__craft_id=craft)
        factory = get_object_or_404(factories, pk=data['factory_id'])
        row.factory, row.factory_name = factory, factory.name
        _factory_terms(row)
    if 'unit_area_sqm' in data and data['unit_area_sqm'] != row.unit_area_sqm:
        if row.price_unit != 'SQUARE_METER' or row.source_snapshot.get('billing_unit_area_sqm') or row.prior_quantity:
            raise FinanceConflict('SOURCE_AREA_FIXED', '仅缺少单支面积的面积计价明细可补录面积。')
        row.unit_area_sqm = data['unit_area_sqm']
    if 'unit_price' in data:
        if (row.prior_quantity or row.prior_amount) and data['unit_price'] != row.unit_price:
            raise FinanceConflict('CONFIRMED_PRICE_FIXED', '调整原账数量须沿用原核定单价。')
        row.unit_price = data['unit_price']
    if row.adjustment_of_id and (row.prior_quantity or row.prior_amount) and any(
            field in data and data[field] != getattr(row, field) for field in COVERAGE_FIELDS):
        raise FinanceConflict('CONFIRMED_COVERAGE_FIXED', '原账冲减沿用原已确认的覆盖金额，原凭证可在原应付中核对。')
    _apply_coverage(row, data)
    from .outsource_payable_matching import apply_manual_reviews
    apply_manual_reviews(row, data.get('manual_reviews'), request)
    row.amount = _amount(row)
    row.status = Status.WAITING_PRICE if row.amount is None else Status.WAITING_FINANCE_CONFIRM
    row.priced_at, row.pricing_by_employee = timezone.now(), request.employee
    row.save()
    _audit(row, 'PRICE', request.employee, request, before)
    return row


@transaction.atomic
def confirm_payable(request, payable_id):
    row = _editable(request, payable_id)
    if row.status != Status.WAITING_FINANCE_CONFIRM or row.amount is None or row.amount != _amount(row):
        raise FinanceConflict('PRICE_REQUIRED', '请核实加工厂、单价、计价面积和旧账覆盖差额，完成核价后再确认。')
    if row.adjustment_of_id and row.quantity > 0 and OutsourcePayable.objects.filter(
            adjustment_of_id=row.adjustment_of_id, status__in=EDITABLE, quantity__lt=0).exists():
        raise FinanceConflict('PRIOR_REVERSAL_PENDING', '请先确认原加工厂或原归属月份的冲减明细，再确认本笔调整。')
    from .outsource_payable_matching import assert_outsource_reviewed
    assert_outsource_reviewed(row)
    if row.amount:
        assert_after_cut_off(row.business_date)
    before = _snapshot(row)
    row.status = Status.WAITING_PAYMENT
    row.confirmed_by_employee, row.confirmed_at = request.employee, timezone.now()
    row.save(update_fields=['status','confirmed_by_employee','confirmed_at','updated_at'])
    _audit(row, 'CONFIRM', request.employee, request, before)
    return row
