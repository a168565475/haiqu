from decimal import Decimal

from django.db.models import Count, DecimalField, Exists, F, IntegerField, OuterRef, Q, Subquery, Sum, UUIDField, Value
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from apps.access_control import module_policy, sales_policy
from apps.inventory.selectors import visible_confirmed_material_receipts
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier
from apps.procurement.selectors import active_purchase_orders
from apps.procurement.source_access import purchase_order_access
from apps.production_tasks.selectors import accessible_production_tasks

from .manual_payable_models import ManualPayable, ManualPayableLine
from .opening_adjustment_models import OpeningBalancePayable, PayableAdjustment
from .outsource_payable_models import OutsourcePayable, outsource_settlement_enabled
from .payment_status_helper import confirmed_coverages as active_coverages
from .purchase_payable_models import PurchasePayableLine, PurchasePayableStatus
from .purchase_payable_packages import payable_status_display
from .purchase_payable_selectors import pricing_lines
from .supplier_invoice_models import SupplierInvoice
from .supplier_settlement_models import SupplierAllocation, SupplierPayment
from .supplier_settlement_selectors import ACTIVE, active_allocations, confirmed_outsource_payables


INBOUND_DATE = "payable__material_inbound__inbound_date"
CONFIRMED = Q(payable__status=PurchasePayableStatus.WAITING_PAYMENT, payable__confirmed_at__isnull=False)
ZERO = Decimal("0.00")


def ledger_payable_lines():
    return pricing_lines().filter(
        payable__currency_code_snapshot="CNY", payable__supplier__isnull=False,
        payable__status__in=[
            PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM,
            PurchasePayableStatus.WAITING_PAYMENT,
        ],
    )


def supplier_options(*, include_manual=False):
    has_records = (
        Q(Exists(ledger_payable_lines().filter(payable__supplier_id=OuterRef("pk"))))
        | Q(Exists(SupplierPayment.objects.filter(supplier_id=OuterRef("pk"))))
        | Q(Exists(OpeningBalancePayable.objects.filter(supplier_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE)))
        | Q(Exists(PayableAdjustment.objects.filter(supplier_id=OuterRef("pk"), status=PayableAdjustment.Status.ACTIVE)))
    )
    if include_manual:
        has_records |= Q(Exists(confirmed_manual().filter(supplier_id=OuterRef("pk"))))
    return Supplier.objects.filter(has_records).order_by("supplier_name", "supplier_number", "id")


def confirmed_manual():
    return ManualPayable.objects.filter(status=ManualPayable.Status.CONFIRMED)


def factory_options():
    manual = Exists(confirmed_manual().filter(factory_id=OuterRef("pk")))
    opening_or_adj = (
        Exists(OpeningBalancePayable.objects.filter(factory_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE))
        | Exists(PayableAdjustment.objects.filter(factory_id=OuterRef("pk"), status=PayableAdjustment.Status.ACTIVE))
    )
    can_settle = Value(False)
    if outsource_settlement_enabled():
        can_settle = (Exists(confirmed_outsource_payables().filter(factory_id=OuterRef("pk")))
                      | Exists(SupplierPayment.objects.filter(factory_link__factory_id=OuterRef("pk")))
                      | manual | opening_or_adj)
    return OutsourcingFactory.objects.annotate(can_settle=can_settle).filter(Q(manual) | Q(opening_or_adj) | Q(can_settle=True))


def ledger_options():
    suppliers = supplier_options(include_manual=True).annotate(party_type=Value("SUPPLIER"), can_settle=Value(True)).order_by().values(
        "id", "supplier_name", "supplier_number", "party_type", "can_settle",
    )
    factories = factory_options().annotate(
        supplier_name=F("name"), supplier_number=F("factory_number"), party_type=Value("FACTORY"),
    ).order_by().values("id", "supplier_name", "supplier_number", "party_type", "can_settle")
    return suppliers.union(factories, all=True).order_by("supplier_name", "party_type", "supplier_number", "id")


def confirmed_coverages():
    return active_coverages().annotate(coverage_day=Greatest("manual_line__payable__business_date",
                                     "warehouse_line__payable__material_inbound__inbound_date"))


def supplier_total(queryset, supplier_field, amount_field="amount"):
    grouped = queryset.order_by().values(supplier_field).annotate(total=Sum(amount_field)).values("total")
    return Coalesce(Subquery(grouped), ZERO, output_field=DecimalField(max_digits=30, decimal_places=2))


SUMMARY_FIELDS = (
    "supplier_id", "factory_id", "party_type", "supplier_name", "supplier_number", "opening_amount",
    "current_amount", "paid_amount", "offset_amount", "closing_amount", "unused_prepayment",
    "invoiced_amount", "pending_invoice_amount", "pending_count",
)


HAS_BALANCE = ~Q(closing_amount=ZERO) | ~Q(unused_prepayment=ZERO)


def factory_month_summary(start, end, factory_id=None):
    manual = confirmed_manual().filter(factory_id=OuterRef("pk"))
    opening_pay = OpeningBalancePayable.objects.filter(
        factory_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE, direction=OpeningBalancePayable.Direction.PAYABLE,
    )
    opening_pre = OpeningBalancePayable.objects.filter(
        factory_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE, direction=OpeningBalancePayable.Direction.PREPAYMENT,
    )
    adj = PayableAdjustment.objects.filter(factory_id=OuterRef("pk"), status=PayableAdjustment.Status.ACTIVE)
    factories = OutsourcingFactory.objects.all()
    if factory_id is not None:
        factories = factories.filter(pk=factory_id)
    current = manual.filter(business_date__range=(start, end))
    opening = (
        supplier_total(manual.filter(business_date__lt=start), "factory_id")
        + supplier_total(opening_pay.filter(cut_off_date__lt=start), "factory_id")
        + supplier_total(adj.filter(business_date__lt=start), "factory_id")
    )
    additions = (
        supplier_total(current, "factory_id")
        + supplier_total(opening_pay.filter(cut_off_date__range=(start, end)), "factory_id")
        + supplier_total(adj.filter(business_date__range=(start, end)), "factory_id")
    )
    activity = (
        Q(Exists(current))
        | Q(Exists(opening_pay.filter(cut_off_date__range=(start, end))))
        | Q(Exists(adj.filter(business_date__range=(start, end))))
    )
    paid = offset = Value(ZERO)
    prepaid = supplier_total(opening_pre.filter(cut_off_date__lte=end), "factory_id")
    invoiced = pending_invoice = Value(ZERO, output_field=DecimalField(max_digits=30, decimal_places=2))
    if outsource_settlement_enabled():
        fees = confirmed_outsource_payables().filter(factory_id=OuterRef("pk"))
        payments = SupplierPayment.objects.filter(factory_link__factory_id=OuterRef("pk"))
        offsets = SupplierAllocation.objects.filter(offset__payment__factory_link__factory_id=OuterRef("pk"))
        active = offsets.filter(offset__status=ACTIVE, offset__payment__status=ACTIVE)
        paid_rows = payments.filter(business_date__range=(start, end))
        offset_rows = offsets.filter(offset__business_date__range=(start, end))
        fee_rows = fees.filter(business_date__range=(start, end))
        opening += supplier_total(fees.filter(business_date__lt=start), "factory_id") - supplier_total(
            active.filter(offset__business_date__lt=start), "offset__payment__factory_link__factory_id")
        additions += supplier_total(fee_rows, "factory_id")
        paid = supplier_total(paid_rows.filter(status=ACTIVE), "factory_link__factory_id")
        offset = supplier_total(active.filter(offset__business_date__range=(start, end)), "offset__payment__factory_link__factory_id")
        prepaid = prepaid + supplier_total(payments.filter(status=ACTIVE, nature=SupplierPayment.Nature.PREPAYMENT,
                                                 business_date__lte=end), "factory_link__factory_id") - supplier_total(
            active.filter(offset__payment__nature=SupplierPayment.Nature.PREPAYMENT, offset__business_date__lte=end),
            "offset__payment__factory_link__factory_id")
        activity |= Q(Exists(fee_rows)) | Q(Exists(paid_rows)) | Q(Exists(offset_rows))
        invoices = SupplierInvoice.objects.filter(factory_id=OuterRef("pk"), status=SupplierInvoice.Status.ACTIVE)
        received = invoices.filter(record_kind=SupplierInvoice.RecordKind.INVOICE)
        invoiced = supplier_total(received.filter(invoice_date__range=(start, end)), "factory_id")
        pending_invoice = (
            supplier_total(invoices.filter(record_kind=SupplierInvoice.RecordKind.OPENING_PENDING, invoice_date__lte=end), "factory_id")
            + supplier_total(payments.filter(status=ACTIVE, business_date__lte=end), "factory_link__factory_id")
            - supplier_total(received.filter(invoice_date__lte=end), "factory_id")
        )
        activity |= Q(Exists(invoices.filter(invoice_date__lte=end)))
    return factories.annotate(
        supplier_id=Value(None, output_field=UUIDField()), factory_id=F("pk"), party_type=Value("FACTORY"),
        supplier_name=F("name"), supplier_number=F("factory_number"),
        opening_amount=opening, current_amount=additions, paid_amount=paid, offset_amount=offset,
        unused_prepayment=prepaid, invoiced_amount=invoiced, pending_invoice_amount=pending_invoice, pending_count=Value(0),
    ).annotate(closing_amount=F("opening_amount") + F("current_amount") - F("offset_amount")).filter(
        activity | ~Q(opening_amount=ZERO) | Q(unused_prepayment__gt=ZERO),
    ).order_by().values(*SUMMARY_FIELDS)


def month_summary(start, end, supplier_id=None, factory_id=None, *, party_type=None, with_balance=False):
    if factory_id is not None or party_type == "FACTORY":
        factories = factory_month_summary(start, end, factory_id)
        if supplier_id is not None:
            factories = factories.none()
        return (factories.filter(HAS_BALANCE) if with_balance else factories).order_by("supplier_name", "factory_id")
    manual = confirmed_manual().filter(supplier_id=OuterRef("pk"))
    opening_pay = OpeningBalancePayable.objects.filter(
        supplier_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE, direction=OpeningBalancePayable.Direction.PAYABLE,
    )
    opening_pre = OpeningBalancePayable.objects.filter(
        supplier_id=OuterRef("pk"), status=OpeningBalancePayable.Status.ACTIVE, direction=OpeningBalancePayable.Direction.PREPAYMENT,
    )
    adj = PayableAdjustment.objects.filter(supplier_id=OuterRef("pk"), status=PayableAdjustment.Status.ACTIVE)
    cover = confirmed_coverages().filter(manual_line__payable__supplier_id=OuterRef("pk"))
    party_field = "manual_line__payable__supplier_id"
    manual_before = manual.filter(business_date__lt=start)
    manual_current = manual.filter(business_date__range=(start, end))
    cover_current = cover.filter(coverage_day__range=(start, end))
    before = Q(**{f"{INBOUND_DATE}__lt": start})
    current = Q(**{f"{INBOUND_DATE}__range": (start, end)})
    lines = ledger_payable_lines().filter(payable__supplier_id=OuterRef("pk"))
    payments = SupplierPayment.objects.filter(supplier_id=OuterRef("pk"))
    active_payments = payments.filter(status=ACTIVE)
    allocations = SupplierAllocation.objects.filter(offset__payment__supplier_id=OuterRef("pk"))
    active = active_allocations().filter(offset__payment__supplier_id=OuterRef("pk"))
    prepaid = active_payments.filter(nature=SupplierPayment.Nature.PREPAYMENT, business_date__lte=end)
    prepaid_allocations = active.filter(
        offset__payment__nature=SupplierPayment.Nature.PREPAYMENT, offset__business_date__lte=end,
    )
    pending = lines.filter(current, payable__status=PurchasePayableStatus.WAITING_PRICE).order_by().values(
        "payable__supplier_id",
    ).annotate(count=Count("payable_id", distinct=True)).values("count")
    rows = Supplier.objects.all()
    if supplier_id is not None:
        rows = rows.filter(pk=supplier_id)
    invoices = SupplierInvoice.objects.filter(supplier_id=OuterRef("pk"), status=SupplierInvoice.Status.ACTIVE)
    received = invoices.filter(record_kind=SupplierInvoice.RecordKind.INVOICE)
    has_invoice = Q(Exists(invoices.filter(invoice_date__lte=end)))
    rows = rows.filter(
        Q(Exists(manual.filter(business_date__lte=end)))
        | Q(Exists(opening_pay.filter(cut_off_date__lte=end)))
        | Q(Exists(opening_pre.filter(cut_off_date__lte=end)))
        | Q(Exists(adj.filter(business_date__lte=end)))
        | has_invoice
        | Q(Exists(lines.filter(current)))
        | Q(Exists(lines.filter(before, CONFIRMED)))
        | Q(Exists(payments.filter(business_date__range=(start, end))))
        | Q(Exists(allocations.filter(offset__business_date__range=(start, end))))
        | Q(Exists(prepaid)),
    ).annotate(
        supplier_id=F("pk"), factory_id=Value(None, output_field=UUIDField()), party_type=Value("SUPPLIER"),
        opening_amount=supplier_total(lines.filter(before, CONFIRMED), "payable__supplier_id")
        - supplier_total(active.filter(offset__business_date__lt=start), "offset__payment__supplier_id")
        + supplier_total(manual_before, "supplier_id") - supplier_total(cover.filter(coverage_day__lt=start), party_field)
        + supplier_total(opening_pay.filter(cut_off_date__lt=start), "supplier_id")
        + supplier_total(adj.filter(business_date__lt=start), "supplier_id"),
        current_amount=supplier_total(lines.filter(current, CONFIRMED), "payable__supplier_id")
        + supplier_total(manual_current, "supplier_id") - supplier_total(cover_current, party_field)
        + supplier_total(opening_pay.filter(cut_off_date__range=(start, end)), "supplier_id")
        + supplier_total(adj.filter(business_date__range=(start, end)), "supplier_id"),
        paid_amount=supplier_total(active_payments.filter(business_date__range=(start, end)), "supplier_id"),
        offset_amount=supplier_total(active.filter(offset__business_date__range=(start, end)), "offset__payment__supplier_id"),
        unused_prepayment=supplier_total(prepaid, "supplier_id")
        + supplier_total(opening_pre.filter(cut_off_date__lte=end), "supplier_id")
        - supplier_total(prepaid_allocations, "offset__payment__supplier_id"),
        invoiced_amount=supplier_total(received.filter(invoice_date__range=(start, end)), "supplier_id"),
        pending_invoice_amount=supplier_total(
            invoices.filter(record_kind=SupplierInvoice.RecordKind.OPENING_PENDING, invoice_date__lte=end), "supplier_id")
        + supplier_total(active_payments.filter(business_date__lte=end), "supplier_id")
        - supplier_total(received.filter(invoice_date__lte=end), "supplier_id"),
        pending_count=Coalesce(Subquery(pending), 0, output_field=IntegerField()),
    ).annotate(
        closing_amount=F("opening_amount") + F("current_amount") - F("offset_amount"),
    ).filter(
        Q(Exists(manual_current)) | Q(Exists(cover_current)) | Q(Exists(lines.filter(current)))
        | Q(Exists(opening_pay.filter(cut_off_date__range=(start, end))))
        | Q(Exists(adj.filter(business_date__range=(start, end))))
        | has_invoice
        | Q(Exists(payments.filter(business_date__range=(start, end))))
        | Q(Exists(allocations.filter(offset__business_date__range=(start, end))))
        | ~Q(opening_amount=ZERO) | ~Q(closing_amount=ZERO) | Q(unused_prepayment__gt=ZERO),
    ).order_by().values(*SUMMARY_FIELDS)
    if with_balance:
        rows = rows.filter(HAS_BALANCE)
    if supplier_id is None and party_type is None:
        factories = factory_month_summary(start, end)
        rows = rows.union(factories.filter(HAS_BALANCE) if with_balance else factories, all=True)
    return rows.order_by("supplier_name", "supplier_number", "party_type", "supplier_id", "factory_id")


def entry_index(queryset, kind, date_field, number_field):
    return queryset.order_by().values(
        row_id=F("pk"), business_day=F(date_field), doc_number=F(number_field), entry_kind=Value(kind),
    )


def month_entries(start, end, supplier_id=None, factory_id=None):
    party = {"payable__factory_id": factory_id} if factory_id is not None else {"payable__supplier_id": supplier_id}
    manual = entry_index(ManualPayableLine.objects.filter(
        payable__status=ManualPayable.Status.CONFIRMED, payable__business_date__range=(start, end), **party,
    ), "MANUAL", "payable__business_date", "payable__number")
    direct = {"factory_id": factory_id} if factory_id is not None else {"supplier_id": supplier_id}
    opening = entry_index(OpeningBalancePayable.objects.filter(
        status=OpeningBalancePayable.Status.ACTIVE, cut_off_date__range=(start, end), **direct,
    ), "OPENING", "cut_off_date", "number")
    adjusted = entry_index(PayableAdjustment.objects.filter(
        status=PayableAdjustment.Status.ACTIVE, business_date__range=(start, end), **direct,
    ), "ADJUSTMENT", "business_date", "number")
    sort_fields = ("business_day", "entry_kind", "doc_number", "row_id")
    if factory_id is not None:
        if not outsource_settlement_enabled():
            return manual.union(opening, adjusted, all=True).order_by(*sort_fields)
        fees = entry_index(confirmed_outsource_payables().filter(factory_id=factory_id, business_date__range=(start, end)),
                           "OUTSOURCE", "business_date", "number")
        payments = entry_index(SupplierPayment.objects.filter(factory_link__factory_id=factory_id, business_date__range=(start, end)),
                               "PAYMENT", "business_date", "number")
        offsets = entry_index(SupplierAllocation.objects.filter(
            offset__payment__factory_link__factory_id=factory_id, offset__business_date__range=(start, end)),
            "OFFSET", "offset__business_date", "offset__number")
        return manual.union(fees, payments, offsets, opening, adjusted, all=True).order_by(*sort_fields)
    coverage = entry_index(confirmed_coverages().filter(
        manual_line__payable__supplier_id=supplier_id, coverage_day__range=(start, end),
    ), "COVERAGE", "coverage_day", "manual_line__payable__number")
    payable_index = entry_index(ledger_payable_lines().filter(
        payable__supplier_id=supplier_id, **{f"{INBOUND_DATE}__range": (start, end)},
    ), "PAYABLE", INBOUND_DATE, "payable__number")
    payments = entry_index(SupplierPayment.objects.filter(
        supplier_id=supplier_id, business_date__range=(start, end),
    ), "PAYMENT", "business_date", "number")
    offsets = entry_index(SupplierAllocation.objects.filter(
        offset__payment__supplier_id=supplier_id, offset__business_date__range=(start, end),
    ), "OFFSET", "offset__business_date", "offset__number")
    return payable_index.union(payments, offsets, manual, coverage, opening, adjusted, all=True).order_by(*sort_fields)


def _source_permissions(request, rows):
    has_permission = module_policy.has_permission if module_policy.enabled() else sales_policy.has_permission
    if not rows:
        return set(), set(), set(), False
    inbounds = [line.payable.material_inbound for line in rows]
    orders = [inbound.purchase_order for inbound in inbounds if inbound.purchase_order_id]
    purchase_ids, receipt_ids, task_ids = set(), set(), set()
    purchase_permission = "procurement.view_purchaseorder"
    if has_permission(request, purchase_permission):
        allowed_tasks = accessible_production_tasks(request, permission=purchase_permission).filter(
            archived_at__isnull=True,
        ).order_by().values("pk")
        purchase_ids = set(active_purchase_orders().filter(
            purchase_order_access(allowed_tasks, request, permission=purchase_permission),
            pk__in={order.pk for order in orders},
        ).order_by().values_list("pk", flat=True))
    if has_permission(request, "inventory.view_material_receipt"):
        receipt_ids = set(visible_confirmed_material_receipts(request).filter(
            pk__in={inbound.pk for inbound in inbounds},
        ).order_by().values_list("pk", flat=True))
    task_permission = "production_tasks.view_productiontask"
    if has_permission(request, task_permission):
        task_ids = set(accessible_production_tasks(request, permission=task_permission).filter(
            archived_at__isnull=True, pk__in={order.production_task_id for order in orders if order.production_task_id},
        ).order_by().values_list("pk", flat=True))
    return purchase_ids, receipt_ids, task_ids, has_permission(request, "finance.view_purchasepayable")


def payable_entry_rows(request, lines):
    purchase_ids, receipt_ids, task_ids, can_view_payable = _source_permissions(request, lines)
    for line in lines:
        payable = line.payable
        inbound = payable.material_inbound
        order = inbound.purchase_order
        confirmed = payable.status == PurchasePayableStatus.WAITING_PAYMENT and payable.confirmed_at is not None
        yield {
            "id": line.pk,
            "entry_kind": "PAYABLE",
            "type_display": "采购应付",
            "business_date": inbound.inbound_date,
            "payable_id": payable.pk if can_view_payable else None,
            "number": payable.number,
            "status": payable.status,
            "status_display": payable_status_display(payable),
            "amount": line.amount if confirmed else None,
            "inbound_date": inbound.inbound_date,
            "confirmed_date": timezone.localdate(payable.confirmed_at) if confirmed else None,
            "confirmed_by": payable.confirmed_by_employee.display_name if payable.confirmed_by_employee_id else "",
            "purchase_order_id": order.pk if order and order.pk in purchase_ids else None,
            "purchase_order_number": payable.purchase_order_number_snapshot,
            "inbound_id": inbound.pk if inbound.pk in receipt_ids else None,
            "inbound_number": payable.inbound_number_snapshot,
            "production_task_id": order.production_task_id if order and order.production_task_id in task_ids else None,
            "production_task_number": order.production_task_number_snapshot if order else "",
            "material": line.part_name_snapshot if payable.set_anchor_line_id else line.material_snapshot,
            "specification": line.specification_snapshot,
            "quantity": line.settlement_quantity if line.settlement_quantity is not None else line.accepted_quantity,
            "unit": line.price_unit_text or line.source_unit_text_snapshot,
            "unit_price": line.unit_price,
        }


def entry_rows(request, index):
    ids = {kind: [row["row_id"] for row in index if row["entry_kind"] == kind]
           for kind in ("PAYABLE", "OUTSOURCE", "PAYMENT", "OFFSET", "MANUAL", "COVERAGE", "OPENING", "ADJUSTMENT")}
    payables = PurchasePayableLine.objects.filter(pk__in=ids["PAYABLE"]).select_related(
        "payable__material_inbound__purchase_order", "payable__confirmed_by_employee",
    )
    rows = {("PAYABLE", row["id"]): row for row in payable_entry_rows(request, list(payables))}
    has_permission = module_policy.has_permission if module_policy.enabled() else sales_policy.has_permission
    can_open = has_permission(request, "finance.view_purchasepayable")
    from .outsource_payable_models import outsource_payable_enabled
    from .outsource_manual_models import OutsourceManualMatch
    deductions = {}
    if ids["MANUAL"] and outsource_payable_enabled():
        deductions = dict(OutsourceManualMatch.objects.filter(manual_line_id__in=ids["MANUAL"],
            decision="COVER", deduct_from_manual=True).values("manual_line_id").annotate(net=Sum("amount"))
            .values_list("manual_line_id", "net"))
    can_open_outsource = has_permission(request, "finance.view_outsourcepayable")
    for fee in OutsourcePayable.objects.filter(pk__in=ids["OUTSOURCE"]).select_related("confirmed_by_employee"):
        rows["OUTSOURCE", fee.pk] = {
            "id": fee.pk, "entry_kind": "OUTSOURCE", "type_display": "外发应付调整" if fee.adjustment_of_id else "外发应付",
            "business_date": fee.business_date, "outsource_payable_id": fee.pk if can_open_outsource else None,
            "number": fee.number, "source_number": fee.source_number, "order_number": fee.order_number,
            "status": fee.status, "status_display": fee.get_status_display(), "amount": fee.amount,
            "confirmed_date": timezone.localdate(fee.confirmed_at),
            "confirmed_by": fee.confirmed_by_employee.display_name if fee.confirmed_by_employee_id else "",
            "production_task_number": fee.production_task_number, "material": fee.part_name or fee.product_name,
            "specification": fee.craft_name, "quantity": fee.settlement_quantity,
            "unit": "平方米" if fee.price_unit == "SQUARE_METER" else fee.unit, "unit_price": fee.unit_price,
        }
    for line in ManualPayableLine.objects.filter(pk__in=ids["MANUAL"]).select_related("payable"):
        doc = line.payable
        rows["MANUAL", line.pk] = {
            "id": line.pk, "entry_kind": "MANUAL", "type_display": "手录应付", "business_date": doc.business_date,
            "manual_id": doc.pk if can_open else None, "number": doc.number, "source_number": doc.document_number,
            "amount": line.amount - deductions.get(line.pk, 0), "status": doc.status, "status_display": doc.get_status_display(),
            "confirmed_date": timezone.localdate(doc.confirmed_at), "confirmed_by": doc.confirmed_by_name,
            "production_task_number": line.task_number, "material": line.item_name, "specification": line.specification,
            "quantity": line.quantity, "unit": line.unit, "unit_price": line.unit_price,
        }
    for coverage in confirmed_coverages().filter(pk__in=ids["COVERAGE"]).select_related(
        "manual_line__payable", "warehouse_line__payable",
    ):
        line = coverage.manual_line
        doc = line.payable
        rows["COVERAGE", coverage.pk] = {
            "id": coverage.pk, "entry_kind": "COVERAGE", "type_display": "重复应付扣减",
            "business_date": coverage.coverage_day, "amount": -coverage.amount,
            "manual_id": doc.pk if can_open else None, "number": doc.number,
            "source_number": coverage.warehouse_line.payable.number,
            "status": "CONFIRMED", "status_display": "已确认同笔", "material": line.item_name,
            "production_task_number": line.task_number, "specification": line.specification,
            "quantity": coverage.quantity, "unit": line.unit,
        }
    for row in OpeningBalancePayable.objects.filter(pk__in=ids["OPENING"]):
        owed = row.direction == OpeningBalancePayable.Direction.PAYABLE
        rows["OPENING", row.pk] = {
            "id": row.pk, "entry_kind": "OPENING", "type_display": row.get_direction_display(),
            "business_date": row.cut_off_date, "number": row.number, "source_number": row.source_code,
            "status": row.status, "status_display": row.get_status_display(),
            # 期初预付计入未抵预付，不增加本期应付，金额写在说明里。
            "amount": row.amount if owed else None,
            "material": row.note if owed else f"期初预付 {row.amount:,.2f} 元",
        }
    for row in PayableAdjustment.objects.filter(pk__in=ids["ADJUSTMENT"]):
        rows["ADJUSTMENT", row.pk] = {
            "id": row.pk, "entry_kind": "ADJUSTMENT", "type_display": row.get_reason_kind_display(),
            "business_date": row.business_date, "number": row.number, "amount": row.amount,
            "status": row.status, "status_display": row.get_status_display(), "material": row.reason,
        }
    for payment in SupplierPayment.objects.filter(pk__in=ids["PAYMENT"]):
        rows["PAYMENT", payment.pk] = {
            "id": payment.pk, "document_id": payment.pk, "entry_kind": "PAYMENT",
            "type_display": payment.get_nature_display(), "business_date": payment.business_date,
            "number": payment.number, "status": payment.status, "status_display": payment.get_status_display(),
            "paid_amount": payment.amount if payment.status == ACTIVE else None,
        }
    allocations = SupplierAllocation.objects.filter(pk__in=ids["OFFSET"]).select_related("offset", "payable", "manual_payable", "opening_payable")
    if ids["OFFSET"] and outsource_settlement_enabled():
        allocations = allocations.select_related("origin_link__outsource_payable")
    for allocation in allocations:
        offset = allocation.offset
        rows["OFFSET", allocation.pk] = {
            "id": allocation.pk, "document_id": offset.pk, "entry_kind": "OFFSET",
            "outsource_payable_id": allocation.outsource_payable_id if can_open_outsource else None,
            "source_number": "" if allocation.payable_id else allocation.original_payable.number,
            "type_display": "抵账", "business_date": offset.business_date,
            "number": offset.number, "status": offset.status, "status_display": offset.get_status_display(),
            "offset_amount": allocation.amount if offset.status == ACTIVE else None,
        }
    return [rows[row["entry_kind"], row["row_id"]] for row in index]
