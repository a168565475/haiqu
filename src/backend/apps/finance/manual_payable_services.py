import hashlib
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.core.api.concurrency import require_matching_etag
from apps.core.audit import write_audit_log
from apps.core.daily_numbering import next_daily_business_number
from apps.core.payment_terms import PaymentCycle
from apps.outsourcing.models import FactoryStatus, OutsourcingFactory
from apps.procurement.models import Supplier, SupplierPaymentTerm, SupplierType
from .exceptions import FinanceConflict
from .manual_payable_models import ManualPayable, ManualPayableLine
from .payable_cut_off import assert_after_cut_off
from .settlement_totals import CENT, MAX_AMOUNT


def material_suppliers():
    return Supplier.objects.filter(archived_at__isnull=True, is_disabled=False, supplier_type=SupplierType.MATERIAL)


def active_factories():
    return OutsourcingFactory.objects.filter(status=FactoryStatus.ACTIVE)


def line_amount(quantity, price, original):
    if original is not None or price is None:
        return original
    with localcontext() as context:
        context.prec = 64
        amount = (quantity * price).quantize(CENT, rounding=ROUND_HALF_UP)
    if amount > MAX_AMOUNT:
        raise ValidationError({"lines": "该行数量乘单价后金额超出允许范围。"})
    return amount


def total_amount(amounts):
    known = [value for value in amounts if value is not None]
    total = sum(known, Decimal("0.00"))
    if total > MAX_AMOUNT:
        raise ValidationError({"lines": "应付单合计超出允许金额范围。"})
    return total if len(known) == len(amounts) else None


def term_snapshot(party, business_date):
    month = business_date.replace(day=1)
    if month < date(2026, 12, 1):
        return None, None
    if isinstance(party, Supplier):
        months = SupplierPaymentTerm.objects.filter(supplier=party, effective_month__lte=month).order_by(
            "-effective_month").values_list("months", flat=True).first()
    else:
        months = PaymentCycle.months_for(party.payment_cycle)
    if months is None:
        return None, None
    year, month_index = divmod(month.year * 12 + month.month - 1 + months, 12)
    return months, date(year, month_index + 1, 1)


def audit(request, payable, action, *, before=None):
    write_audit_log(object_type="MANUAL_PAYABLE", object_id=payable.pk, action=action, actor_employee=request.employee,
                    before_data=before, after_data={"number": payable.number, "status": payable.status,
                    "amount": payable.amount, "lines": list(payable.lines.values("id", "unit_price", "amount"))},
                    request=request)


def replay(payable, fingerprint):
    if payable.request_hash != fingerprint:
        raise FinanceConflict("IDEMPOTENCY_CONFLICT", "同一提交标识已经用于其他录入内容，请刷新核对。")
    return payable, False


@transaction.atomic
def create_manual(request, data):
    fingerprint = hashlib.sha256(json.dumps(data, cls=DjangoJSONEncoder, sort_keys=True, ensure_ascii=False,
                                             separators=(",", ":")).encode()).hexdigest()
    identity = {"recorded_by": request.employee, "request_key": data["request_key"]}
    existing = ManualPayable.objects.filter(**identity).first()
    if existing:
        return replay(existing, fingerprint)
    assert_after_cut_off(data["business_date"])
    supplier_id, factory_id = data.get("supplier_id"), data.get("factory_id")
    queryset = material_suppliers() if supplier_id else active_factories()
    party = get_object_or_404(queryset.select_for_update(), pk=supplier_id or factory_id)
    party_name = party.supplier_name if supplier_id else party.name
    months, due = term_snapshot(party, data["business_date"])
    lines = [dict(line, amount=line_amount(line["quantity"], line.get("unit_price"), line.get("amount")))
             for line in data["lines"]]
    payable, created = ManualPayable.objects.get_or_create(**identity, defaults={
        "number": lambda: next_daily_business_number("PURCHASE_PAYABLE"), "request_hash": fingerprint,
        "supplier_id": supplier_id,
        "factory_id": factory_id, "party_name": party_name, "business_date": data["business_date"],
        "document_number": data["document_number"], "note": data["note"], "payment_term_months": months,
        "due_month": due, "amount": total_amount([line["amount"] for line in lines]),
        "recorded_by_name": request.employee.display_name,
    })
    if not created:
        return replay(payable, fingerprint)
    ManualPayableLine.objects.bulk_create([ManualPayableLine(payable=payable, **line) for line in lines])
    audit(request, payable, "CREATE")
    return payable, True


def lock_draft(request, pk):
    payable = get_object_or_404(ManualPayable.objects.select_for_update(), pk=pk)
    require_matching_etag(request, payable)
    if payable.status != ManualPayable.Status.DRAFT:
        raise FinanceConflict("MANUAL_PAYABLE_CONFIRMED", "这张手录应付已确认。")
    return payable


@transaction.atomic
def price_manual(request, pk, changes):
    payable = lock_draft(request, pk)
    lines = {line.pk: line for line in payable.lines.select_for_update()}
    before = {"amount": payable.amount, "lines": [{"id": line.pk, "unit_price": line.unit_price, "amount": line.amount}
                                                 for line in lines.values()]}
    for change in changes:
        line = lines.get(change["id"])
        if line is None:
            raise ValidationError({"lines": "所选明细不属于这张应付单。"})
        price = change.get("unit_price", line.unit_price)
        line.amount = line_amount(line.quantity, price, change.get("amount"))
        line.unit_price = price
        line.save(update_fields=["unit_price", "amount", "updated_at"])
    payable.amount = total_amount([line.amount for line in lines.values()])
    payable.save(update_fields=["amount", "updated_at"])
    audit(request, payable, "UPDATE", before=before)
    return payable


@transaction.atomic
def confirm_manual(request, pk):
    from .manual_payable_matching import assert_manual_can_confirm

    payable = lock_draft(request, pk)
    if payable.amount is None:
        raise FinanceConflict("PRICE_REQUIRED", "请先核定所有明细的货款金额。")
    assert_after_cut_off(payable.business_date)
    assert_manual_can_confirm(payable)
    if payable.factory_id:
        from .outsource_payable_matching import late_manual_deduction
        payable.amount -= late_manual_deduction(payable)
    payable.status = ManualPayable.Status.CONFIRMED
    payable.confirmed_at = timezone.now()
    payable.confirmed_by = request.employee
    payable.confirmed_by_name = request.employee.display_name
    payable.save(update_fields=["status", "amount", "confirmed_at", "confirmed_by", "confirmed_by_name", "updated_at"])
    audit(request, payable, "CONFIRM", before={"status": ManualPayable.Status.DRAFT})
    return payable
