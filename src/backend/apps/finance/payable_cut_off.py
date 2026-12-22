"""切账日及以前的往来已经算在期初余额里，ERP 不能再记一次。"""
from django.conf import settings
from django.db import transaction
from django.db.models import Max

from .exceptions import FinanceConflict
from .manual_payable_models import ManualPayable
from .opening_adjustment_models import OpeningBalancePayable, PayableAdjustment
from .outsource_payable_models import OutsourcePayable
from .purchase_payable_models import PurchasePayable, PurchasePayableStatus
from .purchase_payable_packages import package_purchase_line, purchase_package_receipts_for_orders
from .supplier_settlement_models import SupplierPayment, SupplierSettlementDocument

PENDING = (PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM)


def cut_off_date():
    """约定的切账日。期初录入后，以已录入的最晚切账日兜底。"""
    recorded = OpeningBalancePayable.objects.filter(status=OpeningBalancePayable.Status.ACTIVE).aggregate(
        day=Max("cut_off_date"))["day"]
    return max((day for day in (settings.FINANCE_PAYABLE_CUT_OFF_DATE, recorded) if day), default=None)


def assert_after_cut_off(business_date):
    cut_off = cut_off_date()
    if cut_off and business_date <= cut_off:
        raise FinanceConflict(
            "COVERED_BY_OPENING", f"切账日（{cut_off}）及以前的往来已计入期初余额，不能重复记账。漏记的请用切账日以后的日期记补差。",
        )


def is_incomplete_package(payable):
    # 套餐按到齐那天归属，未到齐前还不知道算在切账日前还是后。
    return bool(payable.set_anchor_line_id and not payable.set_snapshot.get("completed_receipt_date"))


def package_complete_by(package, cut_off):
    return bool(package and package.full_inbound and package.full_inbound.inbound_date <= cut_off)


def covered_by_opening(payable, cut_off):
    return bool(cut_off and payable.status in PENDING and not is_incomplete_package(payable)
                and payable.material_inbound.inbound_date <= cut_off)


def counted_records(cut_off, **party):
    """切账日及以前、已经计入 ERP 往来的单据：[(类型, 单号, 往来单位, 日期, 金额)]。"""
    confirmed = PurchasePayableStatus.WAITING_PAYMENT
    active = SupplierSettlementDocument.Status.ACTIVE
    payment_party = {"factory_link__factory" if key == "factory" else key: value for key, value in party.items()}
    sources = [
        ("手录应付", ManualPayable.objects.filter(status=ManualPayable.Status.CONFIRMED, business_date__lte=cut_off, **party),
         "party_name", "business_date"),
        ("调账", PayableAdjustment.objects.filter(status=PayableAdjustment.Status.ACTIVE, business_date__lte=cut_off, **party),
         "party_name", "business_date"),
        ("付款", SupplierPayment.objects.filter(status=active, business_date__lte=cut_off, **payment_party),
         "supplier_name_snapshot", "business_date"),
    ]
    if "factory" not in party:
        sources.append(("采购应付", PurchasePayable.objects.filter(
            status=confirmed, material_inbound__inbound_date__lte=cut_off, **party,
        ), "supplier_name_snapshot", "material_inbound__inbound_date"))
    if "supplier" not in party:
        sources.append(("外发应付", OutsourcePayable.objects.filter(
            status=confirmed, business_date__lte=cut_off, **party,
        ).exclude(amount=0), "factory_name", "business_date"))
    return [(kind, *row) for kind, rows, name, day in sources
            for row in rows.order_by(day, "number").values_list("number", name, day, "amount")]


def assert_opening_not_counted(cut_off, **party):
    if records := counted_records(cut_off, **party):
        numbers = "、".join(f"{kind} {number}" for kind, number, *_ in records[:5])
        raise FinanceConflict("OLDER_RECORDS_COUNTED",
                              f"该单位在切账日及以前已有 {len(records)} 笔往来记在 ERP（{numbers}），再录期初会重复计算，请先核对。")


def pending_payables(cut_off):
    """切账日及以前收货、尚未确认的采购应付：（可归档, 切账日未到齐的套餐）。"""
    rows = list(PurchasePayable.objects.filter(
        status__in=PENDING, material_inbound__inbound_date__lte=cut_off,
    ).select_related("material_inbound__purchase_order").prefetch_related("lines__purchase_order_line").order_by(
        "material_inbound__inbound_date", "number",
    ))
    # 尚未归并的历史套餐按部件逐行挂在收货单上，要回到原采购单看是否到齐。
    members = {row.pk: {line.purchase_order_line_id for line in row.lines.all()
                        if not line.batch_detail and package_purchase_line(line.purchase_order_line)}
               for row in rows if not row.set_anchor_line_id}
    orders = {row.material_inbound.purchase_order_id: row.material_inbound.purchase_order for row in rows if members.get(row.pk)}
    complete = {member for package in purchase_package_receipts_for_orders(list(orders.values()))
                if package_complete_by(package, cut_off) for member in package.member_ids}
    closable, incomplete = [], []
    for row in rows:
        waiting = is_incomplete_package(row) or not members.get(row.pk, set()) <= complete
        (incomplete if waiting else closable).append(row)
    return closable, incomplete


@transaction.atomic
def close_covered_payables(cut_off, employee):
    from .outsource_payable_services import void_pending
    from .purchase_payable_services import void_pending_payable

    reason = f"切账日（{cut_off}）及以前收货，货款已计入期初余额。"
    closable, _ = pending_payables(cut_off)
    for payable in PurchasePayable.objects.select_for_update().filter(
        pk__in=[row.pk for row in closable], status__in=PENDING,
    ).order_by("pk"):
        void_pending_payable(payable, employee, reason)
    for row in OutsourcePayable.objects.select_for_update().filter(status__in=PENDING, business_date__lte=cut_off).order_by("pk"):
        void_pending(row, employee, None)
    return len(closable)
