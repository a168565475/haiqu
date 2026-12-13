from django.db.models import Exists, F, OuterRef, Prefetch, Q, Subquery, Sum, UUIDField, Value
from django.db.models.functions import Coalesce, Least

from .outsource_payable_models import outsource_settlement_enabled
from .supplier_payment_application_holds import reserve_unmatched_payments
from .supplier_payment_application_models import SupplierPaymentApplication, SupplierPaymentApplicationLine
from .supplier_settlement_models import SupplierPayment
from .supplier_settlement_selectors import (
    ACTIVE, ZERO, application_line_balances, outsource_payable_balances, payable_balances, payment_amounts,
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


def due_payables_by_supplier(through_month, supplier_id=None, *, factory_id=None):
    fields = ("supplier_id", "factory_id", "party_type", "supplier_name", "overdue_amount", "current_due_amount", "due_total")

    def group(eligible, id_field, name_field, party_type, empty_id):
        return eligible.order_by().values(id_field, supplier_name=F(name_field)).annotate(
            **{empty_id: Value(None, output_field=UUIDField())}, party_type=Value(party_type),
            overdue_amount=Sum("requestable_amount", filter=Q(due_month__lt=through_month), default=ZERO),
            current_due_amount=Sum("requestable_amount", filter=Q(due_month=through_month), default=ZERO),
            due_total=Sum("requestable_amount"),
        ).values(*fields)

    if factory_id is None:
        payables = due_requestable_payables(through_month, supplier_id).filter(supplier_id__isnull=False)
        purchases = group(payables, "supplier_id", "supplier__supplier_name", "SUPPLIER", "factory_id")
    if supplier_id is None and outsource_settlement_enabled():
        payables = due_requestable_payables(through_month, factory_id=factory_id, all_factories=True)
        factories = group(payables, "factory_id", "factory__name", "FACTORY", "supplier_id")
        if factory_id:
            return factories.order_by("supplier_name", "factory_id")
        return purchases.union(factories, all=True).order_by("supplier_name", "party_type", "supplier_id", "factory_id")
    return [] if factory_id else purchases.order_by("supplier_name", "supplier_id")


def payable_months(supplier_id=None, due_through_month=None, *, factory_id=None):
    if due_through_month is None:
        payables = requestable_payables(supplier_id, factory_id=factory_id)
    else:
        payables = due_requestable_payables(due_through_month, supplier_id, factory_id=factory_id)
    months = {}
    for payable in payables.order_by("candidate_date", "number", "id"):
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
