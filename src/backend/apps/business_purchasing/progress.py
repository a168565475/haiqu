"""一张订单的七步各到哪了，详情页的流程和工作台的“卡在哪一步”照这个算。

done 办完了；now 现在该办；part 办了一部分、还没轮到下一次；todo 没轮到；none 不用办或者以前没记，不下结论。
"""
from django.utils import timezone

from .contracts import contract_outdated
from .ledger import ledger
from .models import DeliveryKind, OrderStatus, ReviewStatus

STEPS = ("supplier", "contract", "signed", "review", "pay", "ship", "invoice")


def _step(state, note="", percent=None, late=False):
    return {"state": state, "note": note, "percent": percent, "late": late}


def _waited(on, today):
    if not on:
        return ""
    days = (today - timezone.localdate(on)).days
    return f"等 {days} 天" if days > 0 else ""


def _percent(part, whole):
    """做了一点就不写 0，没做完就不写 100。"""
    return min(max(int(part * 100 / whole), 1), 99) if whole > 0 and part > 0 else 0


def _paper(order, today):
    """合同办到哪了：选供应商、出合同、盖章、审核，前一步没好后面的都算没轮到。"""
    if order.imported_from:
        return [_step("done")] * 4
    # 生成合同以后又动过的才去比内容，不逐张比
    outdated = bool(order.contract_at) and (order.updated_at - order.contract_at).total_seconds() > 1 and contract_outdated(order)
    steps = [
        (bool(order.supplier_id), _waited(order.created_at, today) if order.purchaser_id else "草稿"),
        (order.status != OrderStatus.DRAFT and not outdated, "改过，要重出" if outdated else ""),
        (order.review in (ReviewStatus.PENDING, ReviewStatus.APPROVED),
         "审核退回" if order.review == ReviewStatus.REJECTED else _waited(order.contract_at, today)),
        (order.review == ReviewStatus.APPROVED, _waited(order.review_sent_at, today)),
    ]
    found, waiting = [], False
    for done, note in steps:
        found.append(_step("todo") if waiting else _step("done") if done else _step("now", note, late=note == "审核退回"))
        waiting = waiting or not done
    return found


def _pay(order, book):
    percent = _percent(book.paid, book.payable)
    if order.imported_from and not book.paid and not book.in_flight:
        return _step("none")  # 以前付过多少没记进来
    if book.payable > 0 and book.owing <= 0:
        return _step("done")
    if book.in_flight > 0:
        return _step("now", "申请中", percent)
    if not book.paid and book.planned_deposit > 0:
        return _step("now", "付定金")
    if book.shipped:
        return _step("now", "付尾款", percent)
    return _step("part", f"付了 {percent}%", percent) if percent else _step("todo")


def _ship(book, delivery_on, today):
    if book.fully_shipped:
        return _step("done")
    percent = _percent(book.shipped, book.quantity)
    return _step("now", f"出了 {percent}%" if percent else "", percent, late=bool(delivery_on) and delivery_on < today)


def _invoice(book):
    if book.invoice in ("UNTAXED", "RECEIVED"):
        return _step("done" if book.invoice == "RECEIVED" else "none")
    part = book.invoice == "PART"
    percent = _percent(book.invoiced, book.payable)
    if not book.shipped:
        return _step("part", f"收了 {percent}%", percent) if part else _step("todo")
    return _step("now", f"收了 {percent}%" if part else "没收到", percent)


def progress(order, book, delivery_on, today):
    """order 要先挂上 contract_at；delivery_on 是还没出完的那一批的交期。"""
    paper = _paper(order, today)
    ready = paper[-1]["state"] == "done"
    # 合同没办好以前就付过、出过的照样画出来，只是不催
    rest = [_pay(order, book), _ship(book, delivery_on, today), _invoice(book)]
    if not ready:
        rest = [step if step["state"] in ("done", "none") else _step("part" if step["percent"] else "todo", percent=step["percent"]) for step in rest]
    return dict(zip(STEPS, [*paper, *rest]))


def _next_delivery(order, book):
    """看哪天的交期：分批的看最早没出完的那一批。"""
    if order.delivery_kind != DeliveryKind.BATCHES or book.fully_shipped:
        return order.delivery_on
    shipped = {}
    for shipment in order.shipments.all():
        shipped[shipment.batch_id] = shipped.get(shipment.batch_id, 0) + shipment.quantity
    left = [batch.delivery_on for batch in order.batches.all() if batch.delivery_on
            and sum(row.quantity for row in batch.quantities.all()) > shipped.get(batch.pk, 0)]
    return min(left, default=order.delivery_on)


def steps_of(order, today):
    book = ledger(order)
    steps = progress(order, book, _next_delivery(order, book), today)
    if order.status in (OrderStatus.DRAFT, OrderStatus.ACTIVE):
        return steps
    # 已完成、已取消的不再催，没办的就是没办
    return {name: step if step["state"] in ("done", "none") else _step("part" if step["percent"] else "none", step["note"] if step["percent"] else "", step["percent"])
            for name, step in steps.items()}
