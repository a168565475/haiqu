"""一张订单走到哪一步了。列表的标签和筛选、工作台、详情都用这里的，不各说各的。

业务员建单 → 采购选供应商 → 出合同 → 供应商盖章，传上来 → 业务部经理审核 → 申请付款。
"""
from django.db.models import F, Q

from .models import OrderStatus, ReviewStatus

OLD = ~Q(imported_from="")  # 导进来的旧合同没有这些步骤，重新打开也不用补
_RUNNING = Q(status=OrderStatus.ACTIVE)
_NEW = _RUNNING & ~OLD
_LEFT = Q(sum_owing__gt=F("sum_in_flight"))
# 键: (页面上写什么, 怎么筛)；PAYABLE、RUNNING 要先挂上 with_ledger
STAGES = {
    "DRAFT": ("草稿", Q(status=OrderStatus.DRAFT, supplier__isnull=True, purchaser__isnull=True)),
    "NO_SUPPLIER": ("待选供应商", Q(status=OrderStatus.DRAFT, supplier__isnull=True, purchaser__isnull=False)),
    "NO_CONTRACT": ("待出合同", Q(status=OrderStatus.DRAFT, supplier__isnull=False)),
    "TO_SIGN": ("待盖章", _NEW & Q(review=ReviewStatus.NONE)),
    "TO_REVIEW": ("待审核", _NEW & Q(review=ReviewStatus.PENDING)),
    "REJECTED": ("审核退回", _NEW & Q(review=ReviewStatus.REJECTED)),
    "PAYABLE": ("可以付款", _NEW & Q(review=ReviewStatus.APPROVED) & _LEFT),
    # 旧合同以前付过多少系统里没有，不说“可以付款”
    "RUNNING": ("进行中", _RUNNING & (OLD | (Q(review=ReviewStatus.APPROVED) & ~_LEFT))),
    "COMPLETED": ("已完成", Q(status=OrderStatus.COMPLETED)),
    "CANCELLED": ("已取消", Q(status=OrderStatus.CANCELLED)),
}


def needs_review(order):
    return not order.imported_from


def reviewed(order):
    return not needs_review(order) or order.review == ReviewStatus.APPROVED


def stage(order, book):
    """book 是这张订单的账（ledger）。"""
    if order.status == OrderStatus.DRAFT:
        return "NO_CONTRACT" if order.supplier_id else "NO_SUPPLIER" if order.purchaser_id else "DRAFT"
    if order.status != OrderStatus.ACTIVE:
        return order.status
    if not reviewed(order):
        return {ReviewStatus.PENDING: "TO_REVIEW", ReviewStatus.REJECTED: "REJECTED"}.get(order.review, "TO_SIGN")
    return "PAYABLE" if book.available > 0 and needs_review(order) else "RUNNING"
