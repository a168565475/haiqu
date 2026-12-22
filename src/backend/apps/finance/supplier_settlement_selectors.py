from collections import defaultdict
from decimal import Decimal

from django.db.models import Case, Exists, F, OuterRef, Prefetch, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Greatest, Least
from rest_framework.generics import get_object_or_404

from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier, SupplierType

from .manual_payable_models import ManualPayable
from .opening_adjustment_models import OpeningBalancePayable
from .outsource_manual_models import OutsourceManualMatch
from .outsource_payable_models import OutsourcePayable, outsource_settlement_enabled
from .payment_status_helper import manual_covered_subquery
from .purchase_payable_models import PurchasePayable, PurchasePayableStatus
from .supplier_payment_application_models import SupplierPaymentApplicationLine
from .supplier_settlement_models import SupplierAllocation, SupplierOffset, SupplierPayment, SupplierSettlementDocument


ZERO = Decimal("0.00")
ACTIVE = SupplierSettlementDocument.Status.ACTIVE
VOID = SupplierSettlementDocument.Status.VOID


def payment_suppliers():
    history = PurchasePayable.objects.filter(supplier_id=OuterRef("pk"), currency_code_snapshot="CNY")
    payments = SupplierPayment.objects.filter(supplier_id=OuterRef("pk"))
    manuals = ManualPayable.objects.filter(supplier_id=OuterRef("pk"), status=ManualPayable.Status.CONFIRMED)
    openings = OpeningBalancePayable.objects.filter(supplier_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE)
    return Supplier.objects.filter(
        Q(supplier_type=SupplierType.MATERIAL, archived_at__isnull=True)
        | Q(Exists(history)) | Q(Exists(payments)) | Q(Exists(manuals)) | Q(Exists(openings)),
    ).order_by("supplier_name", "supplier_number", "id")


def confirmed_outsource_payables():
    if not outsource_settlement_enabled():
        return OutsourcePayable.objects.none()
    return OutsourcePayable.objects.filter(
        factory_id__isnull=False, status=PurchasePayableStatus.WAITING_PAYMENT, confirmed_at__isnull=False, amount__isnull=False,
    )


def payment_factories():
    if not outsource_settlement_enabled():
        return OutsourcingFactory.objects.none()
    return OutsourcingFactory.objects.filter(
        Q(Exists(confirmed_outsource_payables().filter(factory_id=OuterRef("pk"))))
        | Q(Exists(SupplierPayment.objects.filter(factory_link__factory_id=OuterRef("pk"))))
        | Q(Exists(ManualPayable.objects.filter(factory_id=OuterRef("pk"), status=ManualPayable.Status.CONFIRMED)))
        | Q(Exists(OpeningBalancePayable.objects.filter(factory_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE))),
    )


def payment_party(data):
    if "factory_id" in data:
        return get_object_or_404(payment_factories(), pk=data["factory_id"])
    return get_object_or_404(payment_suppliers(), pk=data["supplier_id"])


def payment_party_options(suppliers=None):
    if suppliers is None:
        suppliers = payment_suppliers()
    fields = ("id", "supplier_name", "supplier_number", "party_type")
    supplier_rows = suppliers.annotate(party_type=Value("SUPPLIER")).order_by().values(*fields)
    factory_rows = payment_factories().annotate(
        supplier_name=F("name"), supplier_number=F("factory_number"), party_type=Value("FACTORY"),
    ).order_by().values(*fields)
    return supplier_rows.union(factory_rows, all=True).order_by("supplier_name", "party_type", "supplier_number", "id")


def confirmed_payables():
    return PurchasePayable.objects.filter(
        status=PurchasePayableStatus.WAITING_PAYMENT, confirmed_at__isnull=False,
        currency_code_snapshot="CNY", amount__isnull=False,
    )


def active_allocations():
    return SupplierAllocation.objects.filter(offset__status=ACTIVE, offset__payment__status=ACTIVE)


def lock_party(supplier_id, factory_id=None):
    # 只锁往来档案本身，不阻塞引用该档案的收货和回货。
    model, pk = (OutsourcingFactory, factory_id) if factory_id else (Supplier, supplier_id)
    model.objects.select_for_update(no_key=True).only("pk").get(pk=pk)


def lock_payables(ids, *, factory_id=None):
    id_list = [pk for pk in ids if pk]
    if not id_list:
        return
    if factory_id is not None:
        # 与来源同步及财务确认一致：先按来源、行和版本顺序锁单据，再锁本厂净额。
        selected = OutsourcePayable.objects.filter(factory_id=factory_id, pk__in=id_list).order_by(
            "source_kind", "source_id", "source_line_id", "revision",
        )
        list(selected.select_for_update(no_key=True).values_list("pk", flat=True))
        list(ManualPayable.objects.filter(factory_id=factory_id, pk__in=id_list).order_by("pk").select_for_update().values_list("pk", flat=True))
        list(OpeningBalancePayable.objects.filter(factory_id=factory_id, pk__in=id_list).order_by("pk").select_for_update().values_list("pk", flat=True))
        OutsourcingFactory.objects.select_for_update(no_key=True).only("pk").get(pk=factory_id)
        return
    list(PurchasePayable.objects.filter(pk__in=id_list).order_by("pk").select_for_update().values_list("pk", flat=True))
    list(ManualPayable.objects.filter(pk__in=id_list).order_by("pk").select_for_update().values_list("pk", flat=True))
    list(OpeningBalancePayable.objects.filter(pk__in=id_list).order_by("pk").select_for_update().values_list("pk", flat=True))


def application_line_balances(lines=None):
    if lines is None:
        lines = SupplierPaymentApplicationLine.objects.all()
    source = (
        Q(payable_id__isnull=False, payable_id=OuterRef("payable_id"))
        | Q(manual_payable_id__isnull=False, manual_payable_id=OuterRef("manual_payable_id"))
        | Q(opening_payable_id__isnull=False, opening_payable_id=OuterRef("opening_payable_id"))
    )
    if outsource_settlement_enabled():
        source |= Q(origin_link__outsource_payable_id__isnull=False, origin_link__outsource_payable_id=OuterRef("origin_link__outsource_payable_id"))
    linked_offsets = active_allocations().filter(
        source,
        offset__payment__application_id=OuterRef("application_id"),
    ).order_by().values("offset__payment__application_id").annotate(total=Sum("amount")).values("total")
    return lines.annotate(
        linked_offset_amount=Coalesce(Subquery(linked_offsets), ZERO),
        occupied_amount=Greatest(F("amount") - F("released_amount") - F("linked_offset_amount"), ZERO),
    )


def payment_amounts():
    return SupplierPayment.objects.annotate(
        allocated_amount=Sum("offsets__allocations__amount", filter=Q(offsets__status=ACTIVE), default=ZERO),
        available_amount=F("amount") - F("allocated_amount"),
    )


def outsource_payable_balances(factory_id=None):
    rows = confirmed_outsource_payables()
    if factory_id is not None:
        rows = rows.filter(factory_id=factory_id)
    allocations = active_allocations().filter(origin_link__outsource_payable_id=OuterRef("pk")).order_by().values(
        "origin_link__outsource_payable_id",
    ).annotate(total=Sum("amount")).values("total")
    balances = rows.annotate(allocated_amount=Coalesce(Subquery(allocations), ZERO))
    # 优先冲回原业务月、原来源的未抵余额。若原单已结，尚未冲完的部分限制本厂其他单据的可付额。
    # 只对存在负调整的厂计算分摊，不改原单或历史实付、抵账。
    negative_factories = rows.filter(amount__lt=0).order_by().values("factory_id")
    affected = balances.filter(factory_id__in=negative_factories).order_by(
        "business_date", "revision", "number", "pk",
    )
    month_credit, source_credit, factory_credit = defaultdict(Decimal), defaultdict(Decimal), defaultdict(Decimal)
    month_net = defaultdict(Decimal)
    positives = []
    for pk, factory, source_kind, source_id, month, amount, allocated in affected.values_list(
        "pk", "factory_id", "source_kind", "source_line_id", "business_month", "amount", "allocated_amount",
    ):
        source = (factory, source_kind, source_id)
        month_net[source, month] += amount
        if amount < 0:
            month_credit[source, month] -= amount
        elif amount > allocated:
            positives.append((pk, source, month, amount - allocated))
    if any(total < 0 for total in month_net.values()):
        # 撤回按原加工费全额冲减。先确认的手录份额仍在该月来源往来中，最多抵消一次，
        # 不占用无关外发单的可付额。后确认手录已扣过重合部分，外部凭证也没有本账手录记录。
        matches = OutsourceManualMatch.objects.filter(
            origin__factory_id__in=negative_factories, origin__status=PurchasePayableStatus.WAITING_PAYMENT,
            decision="COVER", deduct_from_manual=False, manual_line__payable__status=ManualPayable.Status.CONFIRMED,
        ).values_list("origin__factory_id", "origin__source_kind", "origin__source_line_id", "origin__business_month").annotate(
            covered=Sum("amount"),
        )
        for factory, kind, line_id, month, covered in matches:
            key = ((factory, kind, line_id), month)
            month_credit[key] -= min(covered, max(ZERO, -month_net[key]))
    deductions = defaultdict(Decimal)

    def apply_credit(bucket, key, pk, balance):
        used = min(bucket.get(key, ZERO), balance - deductions[pk])
        if used:
            deductions[pk] += used
            bucket[key] -= used

    for pk, source, month, balance in positives:
        apply_credit(month_credit, (source, month), pk, balance)
    for (source, month), amount in month_credit.items():
        source_credit[source] += amount
    for pk, source, month, balance in positives:
        apply_credit(source_credit, source, pk, balance)
    for source, amount in source_credit.items():
        factory_credit[source[0]] += amount
    for pk, source, month, balance in positives:
        apply_credit(factory_credit, source[0], pk, balance)
    deductions_by_id = [When(pk=pk, then=Value(amount)) for pk, amount in deductions.items() if amount]
    return balances.annotate(available_amount=Greatest(
        F("amount") - F("allocated_amount") - Case(*deductions_by_id, default=Value(ZERO)), ZERO,
    )).order_by("business_date", "number", "id")


def payable_balances(supplier_id=None, *, factory_id=None):
    if factory_id is not None:
        return outsource_payable_balances(factory_id)
    payables = confirmed_payables()
    if supplier_id is not None:
        payables = payables.filter(supplier_id=supplier_id)
    allocations = active_allocations().filter(payable_id=OuterRef("pk")).order_by().values("payable_id").annotate(
        total=Sum("amount"),
    ).values("total")
    return payables.select_related("material_inbound").annotate(
        allocated_amount=Coalesce(Subquery(allocations), ZERO),
        available_amount=F("amount") - F("allocated_amount"),
    ).order_by("material_inbound__inbound_date", "number", "id")


def pending_payment_holds(excluding_application, source_field):
    paid = SupplierPayment.objects.filter(application_id=OuterRef("application_id"), status=ACTIVE).order_by().values(
        "application_id",
    ).annotate(total=Sum("amount")).values("total")
    offset = active_allocations().filter(offset__payment__application_id=OuterRef("application_id")).order_by().values(
        "offset__payment__application_id",
    ).annotate(total=Sum("amount")).values("total")
    lines = application_line_balances().filter(**{source_field: OuterRef("pk")})
    if excluding_application:
        lines = lines.exclude(application_id=excluding_application)
    # 实付尚未分配时，保留每张可能用来抵账的原单额度，待分配后按实际金额重算。
    return lines.annotate(
        pending=Greatest(Coalesce(Subquery(paid), ZERO) - Coalesce(Subquery(offset), ZERO), ZERO),
        held=Least(F("occupied_amount"), F("pending")),
    ).order_by().values(source_field).annotate(total=Sum("held")).values("total")


def eligible_payables(payment):
    source_field = "origin_link__outsource_payable_id" if payment.factory_id else "payable_id"
    payables = payable_balances(payment.supplier_id, factory_id=payment.factory_id).annotate(available_amount=Greatest(
        F("available_amount") - Coalesce(Subquery(pending_payment_holds(payment.application_id, source_field)), ZERO), ZERO,
    ))
    if payment.application_id:
        capacity = application_line_balances().filter(
            application_id=payment.application_id, **{source_field: OuterRef("pk")},
        ).order_by().values("occupied_amount")
        payables = payables.annotate(available_amount=Least(F("available_amount"), Coalesce(Subquery(capacity), ZERO)))
    return payables.filter(available_amount__gt=0)


def payment_documents():
    rows = payment_amounts().select_related("recorded_by", "voided_by", "replaces", "replacement")
    return rows.select_related("factory_link") if outsource_settlement_enabled() else rows


def confirmed_manual_payables(supplier_id=None, *, factory_id=None):
    qs = ManualPayable.objects.filter(status=ManualPayable.Status.CONFIRMED, amount__gt=ZERO)
    if factory_id is not None:
        qs = qs.filter(factory_id=factory_id)
    elif supplier_id is not None:
        qs = qs.filter(supplier_id=supplier_id)
    allocations = active_allocations().filter(manual_payable_id=OuterRef("pk")).order_by().values("manual_payable_id").annotate(
        total=Sum("amount"),
    ).values("total")
    return qs.annotate(
        allocated_amount=Coalesce(Subquery(allocations), ZERO),
        covered_amount=manual_covered_subquery(),
        available_amount=Greatest(F("amount") - F("covered_amount") - F("allocated_amount"), ZERO),
    ).order_by("business_date", "number", "id")


def active_opening_payables(supplier_id=None, *, factory_id=None):
    qs = OpeningBalancePayable.objects.filter(
        status=OpeningBalancePayable.Status.ACTIVE,
        direction=OpeningBalancePayable.Direction.PAYABLE,
        amount__gt=ZERO,
    )
    if factory_id is not None:
        qs = qs.filter(factory_id=factory_id)
    elif supplier_id is not None:
        qs = qs.filter(supplier_id=supplier_id)
    allocations = active_allocations().filter(opening_payable_id=OuterRef("pk")).order_by().values("opening_payable_id").annotate(
        total=Sum("amount"),
    ).values("total")
    return qs.annotate(
        allocated_amount=Coalesce(Subquery(allocations), ZERO),
        available_amount=Greatest(F("amount") - F("allocated_amount"), ZERO),
    ).order_by("cut_off_date", "number", "id")


def eligible_payables_map(payment):
    """返回本次付款可抵账的全部应付（含采购/外发 + 手录 + 期初）映射: {payable_id: (kind, obj, available_amount)}。"""
    result = {}
    primary_kind = "OUTSOURCE" if payment.factory_id else "PURCHASE"
    for row in eligible_payables(payment):
        result[row.pk] = (primary_kind, row, row.available_amount)
    for kind, qs, source_field in (
        ("MANUAL", confirmed_manual_payables(payment.supplier_id, factory_id=payment.factory_id), "manual_payable_id"),
        ("OPENING", active_opening_payables(payment.supplier_id, factory_id=payment.factory_id), "opening_payable_id"),
    ):
        scoped = qs.annotate(
            available_amount=Greatest(
                F("available_amount") - Coalesce(Subquery(pending_payment_holds(payment.application_id, source_field)), ZERO),
                ZERO,
            ),
        )
        if payment.application_id:
            capacity = application_line_balances().filter(
                application_id=payment.application_id, **{source_field: OuterRef("pk")},
            ).order_by().values("occupied_amount")
            scoped = scoped.annotate(available_amount=Least(F("available_amount"), Coalesce(Subquery(capacity), ZERO)))
        for row in scoped.filter(available_amount__gt=0):
            result[row.pk] = (kind, row, row.available_amount)
    return result


def offset_documents():
    allocations = SupplierAllocation.objects.select_related("payable", "manual_payable", "opening_payable")
    if outsource_settlement_enabled():
        allocations = allocations.select_related("origin_link__outsource_payable")
    return SupplierOffset.objects.select_related(
        "payment", "recorded_by", "voided_by", "replaces", "replacement",
    ).prefetch_related(Prefetch("allocations", queryset=allocations))


def factory_linked_payment_capacity(factory_id):
    balance = outsource_payable_balances(factory_id).aggregate(total=Sum("available_amount", default=ZERO))["total"]
    paid = SupplierPayment.objects.filter(
        factory_link__factory_id=factory_id, status=ACTIVE, application__isnull=False,
    ).aggregate(total=Sum("amount", default=ZERO))["total"]
    settled = active_allocations().filter(
        offset__payment__factory_link__factory_id=factory_id, offset__payment__application__isnull=False,
    ).aggregate(total=Sum("amount", default=ZERO))["total"]
    return max(ZERO, balance - (paid - settled))
