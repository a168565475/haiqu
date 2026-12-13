from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.core.api.concurrency import PreconditionFailed, etag_for_instance, require_matching_etag
from apps.core.audit import write_audit_log
from apps.outsourcing.models import OutsourcingFactory
from .exceptions import FinanceConflict
from .manual_payable_models import ManualPayable, ManualPayableLine
from .outsource_manual_models import OutsourceManualMatch
from .outsource_payable_models import OutsourcePayable, outsource_payable_enabled
from .purchase_payable_models import PurchasePayableStatus as Status


def _lock_factory(factory_id):
    if factory_id:
        OutsourcingFactory.objects.select_for_update(no_key=True).only('pk').get(pk=factory_id)


def _basis(line, row):
    def number(value):
        return None if value is None else str(Decimal(value).normalize())
    return [str(row.factory_id), str(row.business_date), number(row.quantity), row.unit, number(row.unit_price),
            number(row.unit_area_sqm), line.item_name, line.task_number, line.unit, number(line.quantity),
            number(line.amount), line.payable.document_number, str(line.payable.business_date)]


def _billable_source(row):
    # 跨月/跨厂重记是新归属的正向应付；同归属的数量差额沿用已确认的覆盖。
    return not row.adjustment_of_id or (not row.prior_quantity and not row.prior_amount and row.quantity > 0)


def _posted_quantity(row):
    return OutsourcePayable.objects.filter(
        source_kind=row.source_kind, source_line_id=row.source_line_id, factory_id=row.factory_id,
        business_month=row.business_month, price_unit=row.price_unit, unit=row.unit, unit_area_sqm=row.unit_area_sqm,
        status=Status.WAITING_PAYMENT,
    ).aggregate(quantity=Sum('quantity'))['quantity'] or 0


def _manual_lines(row):
    if not _billable_source(row) or not row.factory_id:
        return []
    if row.status == Status.WAITING_PAYMENT and _posted_quantity(row) <= 0:
        return list(ManualPayableLine.objects.filter(pk__in=row.manual_matches.values('manual_line_id')).select_related('payable'))
    items = {n for n in (row.part_name, row.product_name, row.craft_name) if n}
    key = Q(payable__document_number__in=[n for n in (row.source_number, row.order_number) if n])
    key |= Q(payable__business_date=row.business_date, item_name__in=items)
    if row.production_task_number:
        key |= Q(task_number__iexact=row.production_task_number) & (Q(item_name__in=items) | Q(quantity=row.quantity, unit=row.unit))
    key |= Q(pk__in=row.manual_matches.values('manual_line_id'))
    return list(ManualPayableLine.objects.select_related('payable').filter(key, payable__factory_id=row.factory_id)
                .order_by('payable__number','line_number'))


def manual_candidates(row):
    previous = {d.manual_line_id:d for d in row.manual_matches.all()} if _billable_source(row) else {}
    result = []
    for line in _manual_lines(row):
        d = previous.get(line.pk)
        current = bool(d and d.reviewed_basis == _basis(line, row))
        result.append(dict(id=line.pk, etag=etag_for_instance(line.payable), number=line.payable.number, line_number=line.line_number, item_name=line.item_name,
                           unit=line.unit, quantity=line.quantity, amount=line.amount, status=line.payable.status,
                           editable=row.status != Status.VOID and (row.status != Status.WAITING_PAYMENT or
                                   line.payable.status == ManualPayable.Status.DRAFT),
                           decision=d.decision if current else '', covered_quantity=d.quantity if d else 0,
                           covered_amount=d.amount if d else 0))
    return result


def _check_share(line, row, quantity, amount):
    if line.unit.strip() != row.unit.strip() or line.amount is None:
        raise ValidationError('同笔手录明细须单位一致且已有金额。')
    others = line.outsource_matches.filter(decision='COVER', origin__factory_id=line.payable.factory_id).exclude(origin_id=row.pk).exclude(origin__status=Status.VOID)
    used = others.aggregate(qty=Sum('quantity'), money=Sum('amount'))
    qty = quantity + (used['qty'] or 0)
    money = amount + (used['money'] or 0)
    if qty > line.quantity or money > line.amount or (qty == line.quantity and money != line.amount):
        raise ValidationError('累计覆盖数量或金额与手录原行不符，请核对部分重合和已关联的外发单。')
    if quantity > row.quantity:
        raise ValidationError('本次覆盖数量超过外发来源数量。')


def apply_manual_reviews(row, reviews, request):
    if not _billable_source(row):
        if reviews:
            raise ValidationError('请到外发原应付查看手录核对。')
        return
    _lock_factory(row.factory_id)
    lines = {line.pk:line for line in _manual_lines(row)}
    if reviews:
        before = list(row.manual_matches.filter(manual_line_id__in=[r['id'] for r in reviews]).values(
            'manual_line_id','decision','quantity','amount','deduct_from_manual'))
    for entry in reviews or ():
        line = lines.get(entry['id'])
        if not line or (row.status == Status.WAITING_PAYMENT and line.payable.status != ManualPayable.Status.DRAFT):
            raise ValidationError('请选择当前加工厂仍可核对的手录行。')
        if entry['manual_etag'] != etag_for_instance(line.payable):
            raise PreconditionFailed('手录应付已变化，请重新读取两边明细。')
        qty, money = entry.get('quantity', 0), entry.get('amount', 0)
        if entry['decision'] == 'COVER':
            _check_share(line, row, qty, money)
        OutsourceManualMatch.objects.update_or_create(origin=row, manual_line=line, defaults=dict(
            decision=entry['decision'], quantity=qty, amount=money, deduct_from_manual=row.status == Status.WAITING_PAYMENT,
            reviewed_basis=_basis(line, row), reviewed_by_id=request.employee.pk))
    matches = row.manual_matches.filter(decision='COVER', manual_line_id__in=lines)
    total = matches.aggregate(qty=Sum('quantity'), money=Sum('amount'))
    effective = _posted_quantity(row) if row.status == Status.WAITING_PAYMENT else row.quantity
    if (total['qty'] or 0) + row.coverage_quantity > effective and (
            row.status != Status.WAITING_PAYMENT or any(r['decision'] == 'COVER' for r in reviews or ())):
        raise ValidationError('手录与旧账合计覆盖数量超过本笔外发来源。')
    if row.status != Status.WAITING_PAYMENT:
        row.manual_coverage_quantity = total['qty'] or 0
        row.manual_coverage_amount = total['money'] or 0
    if reviews:
        write_audit_log(object_type='OUTSOURCE_PAYABLE', object_id=row.pk, action='RECONCILE_MANUAL',
                        actor_employee=request.employee, request=request, before_data={'reviews':before},
                        after_data={'reviews':reviews}, context_type='PRODUCTION_TASK' if row.production_task_id else '',
                        context_id=row.production_task_id)


def _check_current(row, line, match):
    if not match or match.reviewed_basis != _basis(line, row):
        raise FinanceConflict('PAYABLE_RECONCILIATION_REQUIRED', f'请先核对外发应付 {row.number} 与手录 {line.payable.number} 第{line.line_number}行。')
    if match.decision == 'COVER' and row.value_at_price(match.quantity) != match.amount:
        raise FinanceConflict('PAYABLE_COVERAGE_DIFFERENCE', '手录重合部分的金额与外发核价不同，请先核平差额。')


def assert_outsource_reviewed(row):
    # 确认负调整也会改变本厂可付总额，与选款、抵账共用加工厂锁。
    _lock_factory(row.factory_id)
    if not _billable_source(row):
        return
    matches = {match.manual_line_id:match for match in row.manual_matches.all()}
    for line in _manual_lines(row):
        match = matches.get(line.pk)
        _check_current(row, line, match)
        if match.decision == 'COVER' and line.payable.status != ManualPayable.Status.CONFIRMED:
            raise FinanceConflict('MANUAL_PAYABLE_NOT_POSTED', '这部分已按手录扣除，请先确认关联的手录应付。')


@transaction.atomic
def review_posted(request, pk, reviews):
    row = get_object_or_404(OutsourcePayable.objects.select_for_update(), pk=pk)
    require_matching_etag(request, row)
    if row.status != Status.WAITING_PAYMENT or not _billable_source(row):
        raise FinanceConflict('PAYABLE_NOT_CONFIRMED', '已确认的外发原单可在此核对后来录入的手录草稿。')
    apply_manual_reviews(row, reviews, request)
    row.save(update_fields=['updated_at'])
    return row


def late_manual_deduction(manual):
    """若外发先入账，只从后来确认的手录扣重；手录明细始终保留原价、原数和原金额。"""
    if not manual.factory_id or not outsource_payable_enabled():
        return Decimal(0)
    _lock_factory(manual.factory_id)
    lines = {line.pk:line for line in manual.lines.all()}
    key = Q(business_date=manual.business_date) | Q(manual_matches__manual_line_id__in=lines)
    for task in {line.task_number for line in lines.values() if line.task_number}:
        key |= Q(production_task_number__iexact=task)
    if manual.document_number:
        key |= Q(source_number=manual.document_number) | Q(order_number=manual.document_number)
    rows = OutsourcePayable.objects.filter(key, factory_id=manual.factory_id, status=Status.WAITING_PAYMENT,
                                            prior_quantity=0, quantity__gt=0).distinct()
    total = Decimal(0)
    for row in rows:
        matches = {m.manual_line_id:m for m in row.manual_matches.filter(manual_line_id__in=lines)}
        for line in _manual_lines(row):
            if line.pk not in lines:
                continue
            match = matches.get(line.pk)
            _check_current(row, line, match)
            if match.decision == 'COVER' and match.deduct_from_manual:
                used = row.manual_matches.filter(decision='COVER').aggregate(qty=Sum('quantity'))['qty'] or 0
                if used + row.coverage_quantity > _posted_quantity(row):
                    raise FinanceConflict('PAYABLE_COVERAGE_CHANGED', f'外发应付 {row.number} 已有数量冲减，请重新核对重合部分。')
                total += match.amount
    return total
