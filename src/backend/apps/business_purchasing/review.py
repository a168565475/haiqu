"""供应商盖过章的合同：采购传上来，业务员那个团队的客户经理审。换一版合同就从头来。"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict

from .contracts import contract_outdated
from .files import claim_file, order_file_ids
from .models import AttachmentUse, BizOrder, BizOrderAttachment, OrderStatus, PaymentStatus, ReviewStatus
from .notices import tell
from .orders import _audit, lock_order
from .permissions import FOLLOW_ORDER, VIEW_ORDER, reviewers_for, visible_orders
from .stages import needs_review
from .lookup import find_or_404


def version_of(order):
    """现在是第几版合同；旧合同是导进来的 Excel，没有在这里出过，算第 0 版。"""
    latest = order.contracts.first()
    return latest.version_number if latest else 0


def signed_files(order):
    """供应商在现在这一版合同上盖的章。"""
    version = version_of(order)
    return [row for row in order.attachments.all() if row.use == AttachmentUse.SIGNED and row.contract_version == version]


def may_submit(order):
    if not needs_review(order):
        return order.status in (OrderStatus.ACTIVE, OrderStatus.COMPLETED)
    return order.status == OrderStatus.ACTIVE and needs_review(order) and order.review != ReviewStatus.APPROVED and not contract_outdated(order)


def _live_payments(order):
    return order.payments.exclude(status__in=[PaymentStatus.REJECTED, PaymentStatus.WITHDRAWN]).exists()


def is_reviewer(request, order):
    return request.user.is_superuser or request.employee in reviewers_for(order)


def may_review(request, order, *, approved=None):
    """自己交的不能自己审，超级管理员除外。通过以后发现不对，还没申请付款的可以改成退回。"""
    if order.status != OrderStatus.ACTIVE or not needs_review(order) or not is_reviewer(request, order):
        return False
    if order.review_sent_by_id == request.employee.pk and not request.user.is_superuser:
        return False
    if order.review == ReviewStatus.PENDING:
        return True
    return order.review == ReviewStatus.APPROVED and approved is not True and not _live_payments(order)


def _save_pictures(request, order, file_ids):
    """这一版盖章合同的图片换成这些；返回是第几版。"""
    version, known = version_of(order), order_file_ids(order)
    # 要带进钉钉审批单，那边只收图片
    files = [claim_file(request, file_id, "盖章合同", known=known) for file_id in dict.fromkeys(file_ids)]
    if order.attachments.filter(file__in=files).exclude(use=AttachmentUse.SIGNED, contract_version=version).exists():
        raise ValidationError({"file_ids": "这张图片已经用在这张订单别的地方了，请重新拍一张。"})
    order.attachments.filter(use=AttachmentUse.SIGNED, contract_version=version).exclude(file__in=files).delete()
    for position, file in enumerate(files):
        BizOrderAttachment.objects.update_or_create(order=order, file=file, defaults={
            "use": AttachmentUse.SIGNED, "contract_version": version, "position": position})
    order.original_received_on = timezone.localdate() if files else None
    order.original_version_number = version if files else None
    return version


def _keep_old(request, order, file_ids):
    """旧合同只存盖章的图，不用审核；全删掉也行。"""
    if not may_submit(order):
        raise Conflict(f"订单{order.get_status_display()}，不能传盖章合同。")
    _save_pictures(request, order, file_ids)
    order.save()
    _audit(request, order, "SIGNED_CONTRACT", files=len(file_ids))


@transaction.atomic
def submit(request, pk, file_ids):
    """file_ids 是这一版盖章合同的全部图片，少了的就是删掉的。"""
    order = lock_order(request, pk, FOLLOW_ORDER)
    require_matching_etag(request, order)
    if order.status == OrderStatus.DRAFT:
        raise Conflict("合同还没生成，不能传盖章合同。")
    if not needs_review(order):
        return _keep_old(request, order, file_ids)
    if order.status != OrderStatus.ACTIVE:
        raise Conflict(f"订单{order.get_status_display()}，不用再传盖章合同。")
    if order.review == ReviewStatus.APPROVED:
        raise Conflict("已经审核通过了。要换盖章合同，请先让经理退回。")
    if contract_outdated(order):
        raise Conflict("合同改过了，请先重新生成，再让供应商盖章。")
    if not file_ids:
        raise ValidationError({"file_ids": "请传供应商盖过章的合同图片。"})
    reviewers = reviewers_for(order)
    if not reviewers:
        raise ValidationError("这张单的业务员还没分到团队，不知道该谁审。请在权限的“销售团队”里分好，或者在采购设置的“审批人”里选人。")
    version = _save_pictures(request, order, file_ids)
    order.review, order.review_reason = ReviewStatus.PENDING, ""
    order.review_sent_by, order.review_sent_at = request.employee, timezone.now()
    order.reviewed_by = order.reviewed_at = None
    order.save()
    _audit(request, order, "SUBMIT_REVIEW", version_number=version, files=len(file_ids))
    tell(reviewers, order, "REVIEW", f"{order.order_no} 的盖章合同等你审核", f"{request.employee.display_name} 交的，第 {version} 版", skip=request.employee)


@transaction.atomic
def decide(request, pk, *, approved, reason=""):
    find_or_404(visible_orders(request, VIEW_ORDER), "张订单", pk=pk)
    order = BizOrder.objects.select_for_update().get(pk=pk)
    require_matching_etag(request, order)
    if not may_review(request, order, approved=approved):
        if not is_reviewer(request, order):
            raise PermissionDenied("这张单不归你审核。")
        if order.review_sent_by_id == request.employee.pk and order.review == ReviewStatus.PENDING:
            raise PermissionDenied("自己交的不能自己审核。")
        raise Conflict("已经申请过付款，不能再退回。" if order.review == ReviewStatus.APPROVED and not approved else "这张订单现在不用审核，请刷新页面看看。")
    if not approved and not reason.strip():
        raise ValidationError({"reason": "请填写退回的原因。"})
    order.review = ReviewStatus.APPROVED if approved else ReviewStatus.REJECTED
    order.reviewed_by, order.reviewed_at, order.review_reason = request.employee, timezone.now(), "" if approved else reason.strip()
    order.save()
    _audit(request, order, "REVIEW_APPROVE" if approved else "REVIEW_REJECT", reason=order.review_reason)
    title = f"{order.order_no} 的盖章合同{'审核通过，可以申请付款了' if approved else '被退回了'}"
    tell([order.review_sent_by, order.purchaser], order, "REVIEWED", title, f"{request.employee.display_name}{f'：{order.review_reason}' if order.review_reason else ''}",
         skip=request.employee)
