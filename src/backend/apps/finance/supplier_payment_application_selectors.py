from collections import defaultdict
from datetime import date

from django.db.models import Exists, F, OuterRef, Prefetch, Q, Subquery, Sum, UUIDField, Value
from django.db.models.functions import Coalesce, Least

from .outsource_payable_models import outsource_settlement_enabled
from .opening_adjustment_models import PayableAdjustment
from .supplier_payment_application_holds import reserve_unmatched_payments
from .supplier_payment_application_models import SupplierPaymentApplication, SupplierPaymentApplicationLine
from .supplier_settlement_models import SupplierPayment
from .supplier_settlement_selectors import (
    ACTIVE, ZERO, active_opening_payables, application_line_balances, confirmed_manual_payables,
    outsource_payable_balances, payable_balances, payment_amounts,
)


def requestable_payables(supplier_id=None, *, factory_id=None, all_factories=False, excluding_application=None):
    factory = factory_id is not None or all_factories
    source_key = "origin_link__outsource_payable_id" if factory else "payable_id"
    if factory:
        payables = outsource_payable_balances(factory_id)
        candidate_date = "business_date"
    else:
        payables = payable_balances(supplier_id)
        candidate_date = "material_inbound__inbound_date"
    pending_payments = payment_amounts().filter(application_id=OuterRef("application_id"), status=ACTIVE, available_amount__gt=0)
    lines = application_line_balances().filter(**{source_key: OuterRef("pk")}).filter(
        Q(application__withdrawn_at__isnull=True) | Exists(pending_payments),
    )
    if excluding_application is not None:
        lines = lines.exclude(application_id=excluding_application)
    occupied = lines.order_by().values(source_key).annotate(
        total=Sum("occupied_amount"),
    ).values("total")
    candidates = payables.filter(available_amount__gt=0).annotate(
        candidate_date=F(candidate_date), payable_kind=Value("OUTSOURCE" if factory else "PURCHASE"),
        occupied_amount=Least(F("available_amount"), Coalesce(Subquery(occupied), ZERO)),
        requestable_amount=F("available_amount") - F("occupied_amount"),
    )
    if factory:
        return reserve_unmatched_payments(candidates, payables, excluding_application).filter(requestable_amount__gt=0)
    return candidates


def due_requestable_payables(through_month, supplier_id=None, *, factory_id=None, all_factories=False):
    return requestable_payables(supplier_id, factory_id=factory_id, all_factories=all_factories).filter(
        due_month__lte=through_month, requestable_amount__gt=0,
    ).order_by("due_month", "candidate_date", "number", "id")


def _annotate_extra_requestable(qs, source_key, kind, candidate_date_field, excluding_application=None):
    pending_payments = payment_amounts().filter(application_id=OuterRef("application_id"), status=ACTIVE, available_amount__gt=0)
    lines = application_line_balances().filter(**{source_key: OuterRef("pk")}).filter(
        Q(application__withdrawn_at__isnull=True) | Exists(pending_payments),
    )
    if excluding_application is not None:
        lines = lines.exclude(application_id=excluding_application)
    occupied = lines.order_by().values(source_key).annotate(total=Sum("occupied_amount")).values("total")
    return qs.filter(available_amount__gt=0).annotate(
        candidate_date=F(candidate_date_field),
        payable_kind=Value(kind),
        occupied_amount=Least(F("available_amount"), Coalesce(Subquery(occupied), ZERO)),
        requestable_amount=F("available_amount") - F("occupied_amount"),
    ).filter(requestable_amount__gt=0)


def requestable_manual_payables(supplier_id=None, *, factory_id=None, excluding_application=None):
    qs = confirmed_manual_payables(supplier_id, factory_id=factory_id)
    return _annotate_extra_requestable(qs, "manual_payable_id", "MANUAL", "business_date", excluding_application)


def requestable_opening_payables(supplier_id=None, *, factory_id=None, excluding_application=None):
    qs = active_opening_payables(supplier_id, factory_id=factory_id)
    return _annotate_extra_requestable(qs, "opening_payable_id", "OPENING", "cut_off_date", excluding_application)


def all_requestable_payables(supplier_id=None, *, factory_id=None, excluding_application=None, due_through_month=None):
    if due_through_month is not None:
        primary = list(due_requestable_payables(due_through_month, supplier_id, factory_id=factory_id))
        manuals = list(requestable_manual_payables(supplier_id, factory_id=factory_id, excluding_application=excluding_application).filter(
            due_month__lte=due_through_month,
        ))
        openings = [
            row for row in requestable_opening_payables(supplier_id, factory_id=factory_id, excluding_application=excluding_application)
            if date(row.cut_off_date.year, row.cut_off_date.month, 1) <= due_through_month
        ]
    else:
        primary = list(requestable_payables(supplier_id, factory_id=factory_id, excluding_application=excluding_application))
        manuals = list(requestable_manual_payables(supplier_id, factory_id=factory_id, excluding_application=excluding_application))
        openings = list(requestable_opening_payables(supplier_id, factory_id=factory_id, excluding_application=excluding_application))
    combined = primary + manuals + openings
    combined.sort(key=lambda item: (item.candidate_date, item.number, str(item.pk)))
    return combined


def party_payment_limit(supplier_id=None, *, factory_id=None, excluding_application=None):
    """调账按往来单位生效，不落在某张应付上；手录付清后才核对出的重合同理。可付总额以单位净额封顶。"""
    party = {"factory_id": factory_id} if factory_id else {"supplier_id": supplier_id}
    payables = all_requestable_payables(supplier_id, factory_id=factory_id, excluding_application=excluding_application)
    adjusted = PayableAdjustment.objects.filter(status=PayableAdjustment.Status.ACTIVE, **party).aggregate(
        total=Sum("amount", default=ZERO))["total"]
    overpaid = sum((max(row.covered_amount + row.allocated_amount - row.amount, ZERO)
                    for row in confirmed_manual_payables(supplier_id, factory_id=factory_id)), ZERO)
    return max(sum((row.requestable_amount for row in payables), ZERO) + adjusted - overpaid, ZERO)


def due_payables_by_supplier(through_month, supplier_id=None, *, factory_id=None):
    fields = ("supplier_id", "factory_id", "party_type", "supplier_name", "overdue_amount", "current_due_amount", "due_total")

    def group(eligible, id_field, name_field, party_type, empty_id):
        return eligible.order_by().values(id_field, supplier_name=F(name_field)).annotate(
            **{empty_id: Value(None, output_field=UUIDField())}, party_type=Value(party_type),
            overdue_amount=Sum("requestable_amount", filter=Q(due_month__lt=through_month), default=ZERO),
            current_due_amount=Sum("requestable_amount", filter=Q(due_month=through_month), default=ZERO),
            due_total=Sum("requestable_amount"),
        ).values(*fields)

    buckets = {}

    def merge_rows(rows):
        for row in rows:
            key = (row["party_type"], row["supplier_id"] or row["factory_id"])
            if key not in buckets:
                buckets[key] = dict(row)
            else:
                buckets[key]["overdue_amount"] += row["overdue_amount"]
                buckets[key]["current_due_amount"] += row["current_due_amount"]
                buckets[key]["due_total"] += row["due_total"]

    if factory_id is None:
        payables = due_requestable_payables(through_month, supplier_id).filter(supplier_id__isnull=False)
        merge_rows(group(payables, "supplier_id", "supplier__supplier_name", "SUPPLIER", "factory_id"))
        manuals = requestable_manual_payables(supplier_id).filter(supplier_id__isnull=False, due_month__lte=through_month)
        merge_rows(group(manuals, "supplier_id", "supplier__supplier_name", "SUPPLIER", "factory_id"))
        for row in requestable_opening_payables(supplier_id).filter(supplier_id__isnull=False).select_related("supplier"):
            due = date(row.cut_off_date.year, row.cut_off_date.month, 1)
            if due <= through_month:
                merge_rows([{
                    "supplier_id": row.supplier_id, "factory_id": None, "party_type": "SUPPLIER",
                    "supplier_name": row.supplier.supplier_name,
                    "overdue_amount": row.requestable_amount if due < through_month else ZERO,
                    "current_due_amount": row.requestable_amount if due == through_month else ZERO,
                    "due_total": row.requestable_amount,
                }])
    if supplier_id is None and outsource_settlement_enabled():
        payables = due_requestable_payables(through_month, factory_id=factory_id, all_factories=True)
        merge_rows(group(payables, "factory_id", "factory__name", "FACTORY", "supplier_id"))
        manuals = requestable_manual_payables(factory_id=factory_id).filter(factory_id__isnull=False, due_month__lte=through_month)
        merge_rows(group(manuals, "factory_id", "factory__name", "FACTORY", "supplier_id"))
        for row in requestable_opening_payables(factory_id=factory_id).filter(factory_id__isnull=False).select_related("factory"):
            due = date(row.cut_off_date.year, row.cut_off_date.month, 1)
            if due <= through_month:
                merge_rows([{
                    "supplier_id": None, "factory_id": row.factory_id, "party_type": "FACTORY",
                    "supplier_name": row.factory.name,
                    "overdue_amount": row.requestable_amount if due < through_month else ZERO,
                    "current_due_amount": row.requestable_amount if due == through_month else ZERO,
                    "due_total": row.requestable_amount,
                }])
    result = sorted(buckets.values(), key=lambda r: (r["supplier_name"], r["party_type"], str(r["supplier_id"] or ""), str(r["factory_id"] or "")))
    return result


def payable_months(supplier_id=None, due_through_month=None, *, factory_id=None):
    payables = all_requestable_payables(supplier_id, factory_id=factory_id, due_through_month=due_through_month)
    months = {}
    for payable in payables:
        month = payable.candidate_date.strftime("%Y-%m")
        bucket = months.setdefault(month, {
            "month": month, "current_balance": ZERO, "occupied_amount": ZERO, "requestable_amount": ZERO, "payables": [],
        })
        bucket["current_balance"] += payable.available_amount
        bucket["occupied_amount"] += payable.occupied_amount
        bucket["requestable_amount"] += payable.requestable_amount
        bucket["payables"].append(payable)
    return list(months.values())


def applications():
    queryset = SupplierPaymentApplication.objects.all()
    if outsource_settlement_enabled():
        queryset = queryset.select_related("factory_link")
    return queryset.annotate(
        paid_amount=Sum("payments__amount", filter=Q(payments__status=ACTIVE), default=ZERO),
    ).order_by("-applied_on", "-number", "-id")


def application_details():
    payment_rows = SupplierPayment.objects.filter(status=ACTIVE).order_by("-business_date", "-number")
    lines = SupplierPaymentApplicationLine.objects.all()
    if outsource_settlement_enabled():
        lines = lines.select_related("origin_link")
    return applications().prefetch_related(Prefetch("lines", queryset=lines),
                                           Prefetch("payments", queryset=payment_rows, to_attr="active_payments"))


def active_paid_amount(application):
    return application.payments.filter(status=ACTIVE).aggregate(total=Sum("amount", default=ZERO))["total"]
