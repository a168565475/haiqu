"""等着本人审的合同、批的付款，给“我的待办”用。能不能审、轮没轮到，用的就是点按钮时的那个判断。"""
from .models import PaymentStatus
from .payments import loaded, may_decide, visible_payments
from .permissions import VIEW_ORDER, can, is_approver, visible_orders
from .review import may_review
from .stages import STAGES


def may_look(request):
    return can(request, VIEW_ORDER)


def may_approve(request):
    return is_approver(request)


def contracts_to_review(request):
    waiting = visible_orders(request).filter(STAGES["TO_REVIEW"][1]).select_related("salesperson", "created_by").order_by("review_sent_at", "pk")
    return [order for order in waiting if may_review(request, order)]


def payments_to_approve(request):
    waiting = loaded(visible_payments(request).filter(status=PaymentStatus.PENDING)).order_by("created_at", "pk")
    return [payment for payment in waiting if may_decide(request, payment)]
