from collections import defaultdict, deque

from django.db.models import Case, F, Value, When
from django.db.models.functions import Coalesce

from .supplier_settlement_selectors import (
    ACTIVE, ZERO, active_opening_payables, application_line_balances, confirmed_manual_payables, payment_amounts,
)


def unmatched_paid_amount(pending, source_balances, lines):
    # 一份申请可选多单，多份申请也可共用一单。沿原选择重新分配占用，才能只算实际无处抵的部分。
    network = defaultdict(dict)
    start, end = "实付", "原单余额"

    def connect(left, right, amount):
        network[left][right] = amount
        network[right][left] = ZERO

    for application_id, amount in pending.items():
        connect(start, ("申请", application_id), amount)
    for application_id, source_id, amount in lines:
        if amount > 0 and source_balances.get(source_id, ZERO) > 0:
            source = ("应付", source_id)
            connect(("申请", application_id), source, amount)
            connect(source, end, source_balances[source_id])
    remaining = sum(pending.values(), ZERO)
    while remaining > 0:
        previous = {start: None}
        queue = deque([start])
        while queue and end not in previous:
            node = queue.popleft()
            for neighbour, capacity in network[node].items():
                if capacity > 0 and neighbour not in previous:
                    previous[neighbour] = node
                    queue.append(neighbour)
        if end not in previous:
            break
        path = []
        node = end
        while node != start:
            parent = previous[node]
            path.append((parent, node))
            node = parent
        used = min(network[left][right] for left, right in path)
        for left, right in path:
            network[left][right] -= used
            network[right][left] += used
        remaining -= used
    return remaining


def reserve_unmatched_payments(candidates, balances, excluding_application):
    corrected = balances.filter(amount__lt=0).order_by().values("factory_id")
    payments = payment_amounts().filter(status=ACTIVE, application_id__isnull=False, available_amount__gt=0,
                                        factory_link__factory_id__in=corrected)
    if excluding_application:
        payments = payments.exclude(application_id=excluding_application)
    pending = defaultdict(lambda: defaultdict(lambda: ZERO))
    for factory, application, amount in payments.values_list("factory_link__factory_id", "application_id", "available_amount"):
        pending[factory][application] += amount
    if not pending:
        return candidates
    lines = defaultdict(list)
    application_ids = [pk for applications in pending.values() for pk in applications]
    for factory, application, source, amount in application_line_balances().filter(application_id__in=application_ids).values_list(
        "application__factory_link__factory_id", "application_id",
        Coalesce("origin_link__outsource_payable_id", "manual_payable_id", "opening_payable_id"), "occupied_amount",
    ):
        lines[factory].append((application, source, amount))
    source_balances = dict(balances.filter(factory_id__in=pending, available_amount__gt=0).values_list("pk", "available_amount"))
    for rows in (confirmed_manual_payables(), active_opening_payables()):
        source_balances.update(rows.filter(factory_id__in=pending, available_amount__gt=0).values_list("pk", "available_amount"))
    excess = {factory: unmatched_paid_amount(data, source_balances, lines[factory]) for factory, data in pending.items()}
    holds = []
    rows = candidates.filter(factory_id__in=[pk for pk, amount in excess.items() if amount > 0], requestable_amount__gt=0)
    for pk, factory, amount in rows.order_by("business_date", "revision", "number", "pk").values_list("pk", "factory_id", "requestable_amount"):
        used = min(excess[factory], amount)
        if used:
            holds.append(When(pk=pk, then=Value(used)))
            excess[factory] -= used
    if not holds:
        return candidates
    return candidates.annotate(occupied_amount=F("occupied_amount") + Case(*holds, default=Value(ZERO)),
                               requestable_amount=F("available_amount") - F("occupied_amount"))
