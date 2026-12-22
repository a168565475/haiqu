from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.core.api.concurrency import PreconditionRequired, require_matching_etag
from apps.core.audit import write_audit_log
from apps.core.daily_numbering import next_daily_business_number

from .exceptions import FinanceConflict
from .payable_cut_off import assert_after_cut_off
from .receipt_common import lock_receipt_accounts, receipt_account_snapshot
from .services import mutation_result
from .supplier_payment_application_models import SupplierPaymentApplication
from .supplier_payment_application_services import application_for_payment
from .supplier_settlement_models import SupplierAllocation, SupplierAllocationOrigin, SupplierOffset, SupplierPayment, SupplierPaymentFactory
from .supplier_settlement_selectors import (
    ACTIVE, VOID, ZERO, active_allocations, application_line_balances,
    eligible_payables_map, lock_payables, payment_party,
)
from .supplier_settlement_serializers import (
    SupplierOffsetCreateSerializer, SupplierPaymentCreateSerializer, SupplierPaymentRegistrationSerializer,
)


def checked_replacement(model, previous_id):
    if previous_id is None:
        return None
    previous = get_object_or_404(model.objects.select_for_update(), pk=previous_id)
    if previous.status != VOID or model.objects.filter(replaces_id=previous_id).exists():
        raise FinanceConflict("REPLACEMENT_UNAVAILABLE", "请选择尚未重新登记的已更正原单。")
    return previous


def audit_document(document, request, kind, payment, action, amounts):
    write_audit_log(
        object_type=kind, object_id=document.pk, action=action,
        actor_employee=request.employee, request=request,
        context_type=payment.party_type, context_id=payment.factory_id or payment.supplier_id,
        after_data={"number": document.number, "status": document.status,
                    "business_date": document.business_date.isoformat(), "amounts": amounts,
                    "replaces_id": str(document.replaces_id) if document.replaces_id else None,
                    "void_reason": document.void_reason},
    )


@transaction.atomic
def create_payment(request, *, allow_application=False):
    if not allow_application and "application_id" in request.data:
        raise ValidationError({"application_id": "请在供应商付款页关联付款申请。"})
    mutation, result = mutation_result(request, "CREATE_SUPPLIER_PAYMENT", SupplierPayment)
    if result is not None:
        return result, True
    serializer_class = SupplierPaymentRegistrationSerializer if allow_application else SupplierPaymentCreateSerializer
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    assert_after_cut_off(data["paid_on"])
    party = payment_party(data)
    factory_id = data.get("factory_id")
    supplier_id = data.get("supplier_id")
    account_id = data["account_id"]
    if not request.headers.get("If-Match"):
        raise PreconditionRequired()
    # 复用收款账户锁序和快照，选择器与入账共用人民币账户边界。
    account = lock_receipt_accounts([{"account_id": account_id, "account_etag": request.headers.get("If-Match")}])[account_id]
    previous = checked_replacement(SupplierPayment, data.get("replaces_id"))
    application_id = data.get("application_id")
    if previous and previous.application_id:
        if application_id and application_id != previous.application_id:
            raise FinanceConflict("APPLICATION_REPLACEMENT_MISMATCH", "重新登记须保留原付款关联的申请。")
        application_id = previous.application_id
    application = application_for_payment(
        application_id, supplier_id, data["nature"], data["amount"], previous, factory_id=factory_id,
    ) if application_id else None
    payment = SupplierPayment.objects.create(
        pk=mutation.resource_id, number=next_daily_business_number("SUPPLIER_PAYMENT"),
        business_date=data["paid_on"], recorded_by=request.employee, replaces=previous,
        supplier_id=supplier_id, supplier_name_snapshot=party.name if factory_id else party.supplier_name,
        nature=data["nature"], application=application,
        account=account, account_snapshot=receipt_account_snapshot(account),
        payee=data["payee"], amount=data["amount"], voucher=data["voucher"],
    )
    if factory_id:
        SupplierPaymentFactory.objects.create(payment=payment, factory=party)
    if application is not None:
        application.save(update_fields=["updated_at"])
        if data.get("auto_offset"):
            _auto_offset_for_application_payment(request, payment, application)
    audit_document(payment, request, "SUPPLIER_PAYMENT", payment, "CREATE", {"amount": str(payment.amount)})
    return payment, False


def _create_allocations(offset, items):
    """items: list of (payable_kind, payable_id, amount)"""
    allocations = SupplierAllocation.objects.bulk_create([
        SupplierAllocation(
            offset=offset,
            amount=amount,
            payable_id=payable_id if kind == "PURCHASE" else None,
            manual_payable_id=payable_id if kind == "MANUAL" else None,
            opening_payable_id=payable_id if kind == "OPENING" else None,
        )
        for kind, payable_id, amount in items
    ])
    origins = [
        SupplierAllocationOrigin(allocation=allocation, outsource_payable_id=payable_id)
        for allocation, (kind, payable_id, _) in zip(allocations, items, strict=True)
        if kind == "OUTSOURCE"
    ]
    if origins:
        SupplierAllocationOrigin.objects.bulk_create(origins)
    return allocations


def _auto_offset_for_application_payment(request, payment, application):
    """关联付款申请登记实付时，按申请明细顺序自动生成抵账单并扣减应付欠款。"""
    eligible_map = eligible_payables_map(payment)
    lines = list(application_line_balances(application.lines.select_related("origin_link")).order_by("inbound_date", "payable_number", "id"))
    remaining = payment.amount
    # 补登以前的付款时，抵账日同样不早于应付确认日。
    offset_on = payment.business_date
    plan = []
    for line in lines:
        if remaining <= ZERO:
            break
        pid = line.original_payable_id
        entry = eligible_map.get(pid)
        if not entry:
            continue
        kind, row, available = entry
        cap = min(remaining, line.occupied_amount, available)
        if cap > ZERO:
            plan.append((kind, pid, cap))
            offset_on = max(offset_on, timezone.localdate(row.confirmed_at))
            remaining -= cap
    if not plan:
        return None
    offset = SupplierOffset.objects.create(
        number=next_daily_business_number("SUPPLIER_OFFSET"),
        business_date=offset_on,
        recorded_by=request.employee,
        payment=payment,
    )
    _create_allocations(offset, plan)
    audit_document(offset, request, "SUPPLIER_OFFSET", payment, "CREATE", {str(pid): str(amt) for _, pid, amt in plan})
    return offset


def offset_amounts(offset):
    return {str(row.original_payable_id): str(row.amount) for row in offset.allocations.all()}


@transaction.atomic
def create_offset(request):
    mutation, result = mutation_result(request, "CREATE_SUPPLIER_OFFSET", SupplierOffset)
    if result is not None:
        return result, True
    serializer = SupplierOffsetCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    # 先锁付款，再按主键排序锁应付。不同付款抵同一应付时仍使用共同的应付锁。
    payment = get_object_or_404(SupplierPayment.objects.select_for_update(), pk=data["payment_id"])
    require_matching_etag(request, payment)
    if payment.status != ACTIVE or data["offset_on"] < payment.business_date:
        raise FinanceConflict("PAYMENT_UNAVAILABLE", "请选择有效付款，抵账日期不得早于付款日期。")
    amounts = {row["payable_id"]: row["amount"] for row in data["allocations"]}
    lock_payables(amounts, factory_id=payment.factory_id)
    eligible_map = eligible_payables_map(payment)
    missing = [pid for pid in amounts if pid not in eligible_map]
    if missing:
        raise FinanceConflict("PAYABLE_UNAVAILABLE", "请选择同一往来单位已确认的人民币应付。")
    for pid, amount in amounts.items():
        _, row, available = eligible_map[pid]
        if row.confirmed_at and data["offset_on"] < timezone.localdate(row.confirmed_at):
            raise FinanceConflict("OFFSET_DATE_INVALID", "抵账日期不得早于应付确认日期。")
        if amount > available:
            raise FinanceConflict("PAYABLE_AMOUNT_EXCEEDED", "所选应付的可抵账金额不足，请刷新选项。")
    used = active_allocations().filter(offset__payment=payment).aggregate(total=Sum("amount", default=ZERO))["total"]
    if sum(amounts.values(), ZERO) > payment.amount - used:
        raise FinanceConflict("PAYMENT_AMOUNT_EXCEEDED", "抵账金额超出付款可用额。")
    previous = checked_replacement(SupplierOffset, data.get("replaces_id"))
    offset = SupplierOffset.objects.create(
        pk=mutation.resource_id, number=next_daily_business_number("SUPPLIER_OFFSET"),
        business_date=data["offset_on"], recorded_by=request.employee, payment=payment, replaces=previous,
    )
    items = [(eligible_map[pid][0], pid, amount) for pid, amount in amounts.items()]
    _create_allocations(offset, items)
    payment.save(update_fields=["updated_at"])
    audit_document(offset, request, "SUPPLIER_OFFSET", payment, "CREATE", offset_amounts(offset))
    return offset, False


def mark_void(document, request, reason):
    document.status = VOID
    document.void_reason = reason
    document.voided_at = timezone.now()
    document.voided_by = request.employee
    document.save(update_fields=["status", "void_reason", "voided_at", "voided_by", "updated_at"])


@transaction.atomic
def void_payment(request, pk, reason):
    payment = get_object_or_404(SupplierPayment.objects.select_for_update(), pk=pk)
    require_matching_etag(request, payment)
    if payment.status != ACTIVE:
        raise FinanceConflict("PAYMENT_VOID", "付款单已更正。")
    if payment.offsets.filter(status=ACTIVE).exists():
        raise FinanceConflict("ACTIVE_OFFSETS", "请先更正该付款的全部有效抵账。")
    mark_void(payment, request, reason)
    if payment.application_id:
        SupplierPaymentApplication.objects.filter(pk=payment.application_id).update(updated_at=timezone.now())
    audit_document(payment, request, "SUPPLIER_PAYMENT", payment, "VOID", {"amount": str(payment.amount)})
    return payment


@transaction.atomic
def void_offset(request, pk, reason):
    target = get_object_or_404(SupplierOffset.objects.only("payment_id"), pk=pk)
    payment = SupplierPayment.objects.select_for_update().get(pk=target.payment_id)
    alloc_rows = list(target.allocations.select_related("origin_link"))
    lock_payables([row.original_payable_id for row in alloc_rows], factory_id=payment.factory_id)
    offset = SupplierOffset.objects.select_for_update().get(pk=pk)
    require_matching_etag(request, offset)
    if offset.status != ACTIVE:
        raise FinanceConflict("OFFSET_VOID", "抵账单已更正。")
    mark_void(offset, request, reason)
    payment.save(update_fields=["updated_at"])
    audit_document(offset, request, "SUPPLIER_OFFSET", payment, "VOID", offset_amounts(offset))
    return offset
