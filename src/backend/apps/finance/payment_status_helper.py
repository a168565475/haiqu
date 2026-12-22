from decimal import Decimal

from django.db.models import Case, CharField, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Greatest

from .manual_payable_models import ManualPayable, ManualPayableCoverage
from .purchase_payable_models import PurchasePayableStatus
from .supplier_settlement_models import SupplierAllocation, SupplierSettlementDocument

ZERO = Decimal("0.00")
ACTIVE = SupplierSettlementDocument.Status.ACTIVE

PAYMENT_STATUS_CHOICES = (
    ("WAITING_PRICE", "待核对"),
    ("WAITING_FINANCE_CONFIRM", "待财务确认"),
    ("WAITING_PAYMENT", "待付款"),
    ("PARTIALLY_PAID", "部分已付"),
    ("PAID", "已结清"),
    ("VOID", "已作废"),
)
PAYMENT_STATUS_VALUES = tuple(code for code, _ in PAYMENT_STATUS_CHOICES)


def confirmed_coverages():
    """两边均已记账、核对为同一笔的重合部分，只能付一次。"""
    return ManualPayableCoverage.objects.filter(
        decision=ManualPayableCoverage.Decision.COVER, amount__isnull=False,
        manual_line__payable__status=ManualPayable.Status.CONFIRMED,
        warehouse_line__payable__status=PurchasePayableStatus.WAITING_PAYMENT,
        warehouse_line__payable__confirmed_at__isnull=False,
        warehouse_line__payable__currency_code_snapshot="CNY",
        manual_line__payable__supplier_id=F("warehouse_line__payable__supplier_id"),
    )


def manual_covered_subquery(outer_ref="pk"):
    return Coalesce(
        Subquery(
            confirmed_coverages().filter(manual_line__payable_id=OuterRef(outer_ref)).order_by()
            .values("manual_line__payable_id").annotate(total=Sum("amount")).values("total")
        ),
        ZERO,
    )


def active_allocation_subquery(fk_field, outer_ref="pk"):
    return Coalesce(
        Subquery(
            SupplierAllocation.objects.filter(
                **{fk_field: OuterRef(outer_ref)},
                offset__status=ACTIVE,
                offset__payment__status=ACTIVE,
            ).order_by().values(fk_field).annotate(total=Sum("amount")).values("total")
        ),
        ZERO,
    )


def annotate_payable_payment_progress(queryset, *, fk_field, confirmed_status=PurchasePayableStatus.WAITING_PAYMENT,
                                      amount_field="amount", status_field="status", outer_ref="pk", covered=None):
    """为应付查询集附加 paid_amount、remaining_amount、payment_status 三个实时字段。"""
    queryset = queryset.annotate(paid_amount=active_allocation_subquery(fk_field, outer_ref=outer_ref))
    settled = "paid_amount"
    # 不能把 paid_amount 原样再输出一列：列表按窗口去重时，Django 会合并相同的列，使后面的字段错位。
    if covered is not None:
        settled = "settled_amount"
        queryset = queryset.alias(settled_amount=F("paid_amount") + covered)
    return queryset.annotate(
        remaining_amount=Case(
            When(
                **{status_field: confirmed_status, f"{amount_field}__gt": ZERO},
                then=Greatest(F(amount_field) - F(settled), ZERO),
            ),
            default=Value(ZERO),
        ),
        payment_status=Case(
            When(
                **{status_field: confirmed_status, f"{amount_field}__gt": ZERO, f"{settled}__gte": F(amount_field)},
                then=Value("PAID"),
            ),
            When(
                **{status_field: confirmed_status, f"{amount_field}__gt": ZERO, f"{settled}__gt": ZERO},
                then=Value("PARTIALLY_PAID"),
            ),
            When(
                **{status_field: confirmed_status},
                then=Value("WAITING_PAYMENT"),
            ),
            default=F(status_field),
            output_field=CharField(),
        ),
    )


def compute_payment_status(raw_status, amount, paid_amount, *, confirmed_status=PurchasePayableStatus.WAITING_PAYMENT):
    paid = paid_amount or ZERO
    if raw_status == confirmed_status:
        if amount is not None and amount > ZERO:
            if paid >= amount:
                return "PAID"
            if paid > ZERO:
                return "PARTIALLY_PAID"
        return "WAITING_PAYMENT"
    return raw_status
