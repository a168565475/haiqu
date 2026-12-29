from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.core.api.concurrency import etag_for_instance, require_matching_etag
from apps.core.audit import write_audit_log
from apps.core.daily_numbering import next_daily_business_number
from apps.inventory.models import MaterialInbound, MaterialInboundLine, MaterialInboundStatus
from apps.inventory.pipe_receipt_basis import allocated_order_kg, is_root_receipt
from apps.procurement.models import PurchaseOrder, SupplierPaymentTerm, SupplierType

from .exceptions import FinanceConflict
from .manual_payable_matching import assert_warehouse_can_confirm
from .payable_cut_off import assert_after_cut_off
from .purchase_payable_models import PurchasePayable, PurchasePayableLine, PurchasePayableStatus, PurchaseSettlementBasis
from .purchase_payable_packages import (
    NEEDS_REVIEW, READY, confirmed_package_sources, legacy_package_sources, package_purchase_line, purchase_package_receipts,
)
from .purchase_payable_quantities import ZERO, quantity_reviews, supports_quantity_review


MONEY_QUANTUM = Decimal("0.01")
EDITABLE = (PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM)


def payable_quantity(line):
    """取本批质检冻结的采购计价量，管材的结算公斤和实重分别保存。"""
    if is_root_receipt(line):
        frozen = line.calculation_snapshot.get("settlement_weight_kg")
        return Decimal(frozen) if frozen is not None else allocated_order_kg(line.purchase_order_line, line.accepted_bar_count)
    unit = (line.source_unit_text_snapshot or "").strip().upper()
    if unit in {"KG", "千克", "公斤"} and line.accepted_weight_kg is not None:
        return line.accepted_weight_kg
    return line.accepted_quantity


def line_amount(quantity, unit_price):
    return (Decimal(quantity) * Decimal(unit_price)).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def _source_snapshot(line):
    purchase_line = line.purchase_order_line
    return {
        "material_snapshot": line.material_snapshot,
        "specification_snapshot": line.specification_snapshot,
        "part_name_snapshot": line.part_name_snapshot,
        "material_attributes_snapshot": line.material_attributes_snapshot or {},
        "source_unit_text_snapshot": line.source_unit_text_snapshot,
        "accepted_quantity": payable_quantity(line),
        "accepted_weight_kg": line.accepted_weight_kg,
        "accepted_bar_count": line.accepted_bar_count,
        "reference_unit_price": purchase_line.unit_price,
        "reference_amount": purchase_line.amount,
        "currency_code_snapshot": purchase_line.purchase_order.currency_code_snapshot,
    }


def _audit_snapshot(payable):
    return {
        "number": payable.number,
        "status": payable.status,
        "amount": payable.amount,
        "material_inbound_id": str(payable.material_inbound_id),
        "set_anchor_line_id": payable.set_anchor_line_id,
        "set_snapshot": payable.set_snapshot,
        "supplier_id": str(payable.supplier_id) if payable.supplier_id else None,
        "payment_term_id": payable.payment_term_id,
        "payment_term_months": payable.payment_term_months,
        "due_month": payable.due_month,
        "tax_mode": payable.tax_mode,
        "freight_mode": payable.freight_mode,
        "lines": list(payable.lines.values(
            "id", "material_inbound_line_id", "accepted_quantity", "settlement_basis", "settlement_quantity",
            "quantity_snapshot", "batch_detail", "unit_price", "amount",
        )),
    }


def _audit(payable, *, action, actor=None, before=None, request=None):
    write_audit_log(
        object_type="PURCHASE_PAYABLE",
        object_id=payable.pk,
        action=action,
        actor_employee=actor,
        before_data=before,
        after_data=_audit_snapshot(payable),
        context_type="MATERIAL_INBOUND",
        context_id=payable.material_inbound_id,
        request=request,
    )


def _term_snapshot(term, receipt_date):
    due_month = None
    if term and term.months is not None:
        year, month = divmod(receipt_date.year * 12 + receipt_date.month - 1 + term.months, 12)
        due_month = date(year, month + 1, 1)
    return {"payment_term": term, "payment_term_months": term.months if term else None, "due_month": due_month}


def _payable_defaults(inbound, purchase_line):
    supplier = purchase_line.supplier
    order = inbound.purchase_order
    return {
        "number": lambda: next_daily_business_number("PURCHASE_PAYABLE"),
        "supplier_number_snapshot": purchase_line.supplier_number_snapshot or supplier.supplier_number,
        "supplier_name_snapshot": purchase_line.supplier_name_snapshot or supplier.supplier_name,
        "purchase_order_number_snapshot": order.order_number,
        "inbound_number_snapshot": inbound.inbound_number,
        "currency_code_snapshot": order.currency_code_snapshot,
        "currency_name_snapshot": order.currency_name_snapshot,
    }


@transaction.atomic
def create_payables_for_inbound(*, inbound_id, actor_employee=None, request=None, on_receipt=False):
    """在采购收货或旧批次品质确认时生成应付来源。"""
    order_id = MaterialInbound.objects.filter(pk=inbound_id).values_list("purchase_order_id", flat=True).first()
    if order_id:
        PurchaseOrder.objects.select_for_update().get(pk=order_id)
    inbound = get_object_or_404(
        # 采购来源允许为空；只锁入库本表，避免 PostgreSQL 锁可空外连接时报错。
        MaterialInbound.objects.select_for_update(of=("self",)).select_related("purchase_order"), pk=inbound_id,
    )
    expected_status = MaterialInboundStatus.PENDING_QUALITY if on_receipt else MaterialInboundStatus.CONFIRMED
    if inbound.status != expected_status:
        raise FinanceConflict("INBOUND_NOT_CONFIRMED", "只有已完成品质确认的采购入库才能生成应付来源。")
    if inbound.purchase_order_id is None:
        return []

    lines = list(
        MaterialInboundLine.objects.select_for_update(of=("self",))
        .select_related("purchase_order_line", "purchase_order_line__supplier", "purchase_order_line__purchase_order")
        .filter(inbound_id=inbound.pk, purchase_order_line__isnull=False)
        .order_by("id")
    )
    grouped = {}
    for line in lines:
        if package_purchase_line(line.purchase_order_line) and line.purchase_order_line.supplier_id:
            continue
        if not on_receipt and payable_quantity(line) <= 0:
            continue
        supplier = line.purchase_order_line.supplier
        if supplier is None:
            raise FinanceConflict("SUPPLIER_REQUIRED", "采购入库明细缺少供应商，不能生成应付来源。")
        grouped.setdefault(supplier.pk, []).append(line)

    receipt_month = inbound.inbound_date.replace(day=1)
    terms = SupplierPaymentTerm.objects.filter(
        supplier_id__in=grouped, supplier__supplier_type=SupplierType.MATERIAL, effective_month__lte=receipt_month,
    ).order_by("supplier_id", "-effective_month").distinct("supplier_id")
    terms_by_supplier = {term.supplier_id: term for term in terms}
    result = []
    for group_lines in grouped.values():
        purchase_line = group_lines[0].purchase_order_line
        supplier = purchase_line.supplier
        term = terms_by_supplier.get(supplier.pk)
        payable, created = PurchasePayable.objects.select_for_update().get_or_create(
            material_inbound=inbound,
            supplier=supplier,
            set_anchor_line=None,
            defaults={
                **_payable_defaults(inbound, purchase_line),
                **_term_snapshot(term, receipt_month),
            },
        )
        if not created and payable.status not in EDITABLE:
            result.append(payable)
            continue
        added = False
        existing_purchase_lines = set(payable.lines.values_list("purchase_order_line_id", flat=True))
        for inbound_line in group_lines:
            if inbound_line.purchase_order_line_id in existing_purchase_lines:
                continue
            existing = PurchasePayableLine.objects.filter(material_inbound_line_id=inbound_line.pk).first()
            if existing is not None:
                if existing.payable_id != payable.pk:
                    raise FinanceConflict("PAYABLE_SOURCE_CONFLICT", "同一入库明细已归属其他采购应付单。")
                continue
            PurchasePayableLine.objects.create(payable=payable, material_inbound_line=inbound_line,
                                                purchase_order_line=inbound_line.purchase_order_line,
                                                **_source_snapshot(inbound_line))
            existing_purchase_lines.add(inbound_line.purchase_order_line_id)
            added = True
        if added:
            pricing_lines = _batch_pricing_lines(payable)
            reviews = quantity_reviews(pricing_lines)
            for line in pricing_lines:
                _reprice_line(line, reviews.get(line.pk))
            payable.amount = None
            payable.status = PurchasePayableStatus.WAITING_PRICE
            payable.save(update_fields=["amount", "status", "updated_at"])
            _audit(payable, action="CREATE" if created else "SOURCE_APPEND", actor=actor_employee, request=request)
        result.append(payable)
    if any(package_purchase_line(line.purchase_order_line) for line in lines):
        result.extend(refresh_package_payables(inbound.purchase_order, actor=actor_employee, request=request))
    return result


def _update_payable_amount(payable, lines):
    if not lines or any(line.unit_price is None or line.amount is None for line in lines):
        payable.status = PurchasePayableStatus.WAITING_PRICE
        payable.amount = None
    else:
        payable.status = PurchasePayableStatus.WAITING_FINANCE_CONFIRM
        payable.amount = sum((line.amount for line in lines), Decimal("0.00"))


def _batch_pricing_lines(payable):
    # 既有待核单可能一库位一行，保留原行及核价记录，由同采购行的一条记录承担金额。
    primary = {}
    all_lines = payable.lines.filter(batch_detail=False).select_related("material_inbound_line", "purchase_order_line")
    for line in all_lines.order_by("id"):
        line.payable = payable
        key = line.purchase_order_line_id if supports_quantity_review(line) else line.pk
        if key not in primary:
            primary[key] = line
            continue
        first = primary[key]
        if not first.quantity_snapshot and line.unit_price != first.unit_price:
            first.unit_price = None
        line.batch_detail = True
        line.save(update_fields=["batch_detail", "updated_at"])
    return list(primary.values())


def settlement_selection(line, review, item=None):
    values = review.values
    usable = values["accepted_option"]
    if usable == ZERO:
        return "", ZERO
    if not values["quantity_known"]:
        if item and item.get("settlement_basis"):
            raise FinanceConflict("QUANTITY_SOURCE_UNVERIFIED", "本批原应收量待核实。")
        return "", None
    if not values["selection_required"]:
        if item and item.get("settlement_basis") and item.get("selection_quantity") != usable:
            raise FinanceConflict("QUANTITY_OPTIONS_CHANGED", "本批结算数量已变化，请刷新后核价。")
        return PurchaseSettlementBasis.ACCEPTED if review.actual_weight else PurchaseSettlementBasis.MATCHED, usable

    options = {PurchaseSettlementBasis.ORDER: values["order_limit"], PurchaseSettlementBasis.ACCEPTED: usable}
    if item and "settlement_basis" in item:
        basis, quantity = item["settlement_basis"], item.get("selection_quantity")
        if not basis:
            return "", None
        if basis in options and quantity != options[basis]:
            raise FinanceConflict("QUANTITY_OPTIONS_CHANGED", "本批结算数量已变化，请刷新后核价。")
        if values["receipt_unit"] == "根" and quantity != quantity.to_integral_value():
            raise ValidationError({"selection_quantity": "按根结算须填写整数。"})
        return basis, quantity

    saved = line.quantity_snapshot.get("selection_quantity")
    if saved is None:
        return "", None
    quantity = Decimal(saved)
    basis = line.settlement_basis
    if basis in options and options[basis] == quantity:
        return basis, quantity
    if basis == PurchaseSettlementBasis.AGREED:
        previous = line.quantity_snapshot.get("accepted_option")
        if previous is not None and usable >= min(quantity, Decimal(previous)):
            return basis, quantity
    return "", None


def _reprice_line(line, review, item=None):
    sources = review.batch.sources if review else [line.material_inbound_line]
    line.accepted_quantity = sum((payable_quantity(source) for source in sources), ZERO)
    for field in ("accepted_weight_kg", "accepted_bar_count"):
        parts = [getattr(source, field) for source in sources]
        setattr(line, field, sum(parts) if None not in parts else None)
    quantity = line.accepted_quantity
    if review is not None:
        basis, chosen = settlement_selection(line, review, item)
        line.settlement_basis = basis
        line.settlement_quantity = quantity = review.charge_quantity(line.purchase_order_line, chosen)
        line.quantity_snapshot = {
            key: str(value) if isinstance(value, Decimal) else value
            for key, value in {
                **review.values, "selection_quantity": chosen,
                "order_quantity_used": min(chosen, review.values["order_limit"])
                if chosen is not None and review.values["order_limit"] is not None else None,
            }.items()
        }
    elif item and item.get("settlement_basis"):
        raise FinanceConflict("QUANTITY_SOURCE_UNVERIFIED", "本批结算数量依据待核实。")
    line.amount = (Decimal("0.00") if line.accepted_quantity == ZERO else
                   line_amount(quantity, line.unit_price) if quantity is not None and line.unit_price is not None else None)
    _save_pricing_line(line)


def _save_pricing_line(line, *extra_fields):
    line.save(update_fields=[
        "accepted_quantity", "accepted_weight_kg", "accepted_bar_count",
        "settlement_basis", "settlement_quantity", "quantity_snapshot", "unit_price", "price_unit_text",
        "price_source", "price_confirmed_by_name", "price_remark", "tax_mode", "freight_mode",
        "price_confirmed_at", "amount", "updated_at", *extra_fields,
    ])


def _package_source(order, payable):
    package = next((item for item in purchase_package_receipts(order)
                    if item.anchor.pk == payable.set_anchor_line_id), None)
    if package is None:
        raise FinanceConflict("PACKAGE_SOURCE_NOT_FOUND", "原采购套餐待核实。")
    return package


def _package_selection(line, package, full, short, item, signature):
    count = Decimal(package.data["order_quantity"]) if package.data["order_quantity"] else None
    if package.data.get("whole_order"):
        return _whole_order_selection(line, full, short, item, signature, count)
    submitted = item is not None and "settlement_basis" in item
    basis = item["settlement_basis"] if submitted else line.settlement_basis
    quantity = item.get("selection_quantity") if submitted else line.settlement_quantity
    if submitted and basis:
        if not (full or short):
            raise FinanceConflict("PACKAGE_NOT_READY", "套餐待齐套或缺少终交依据。")
        if basis == PurchaseSettlementBasis.ORDER and full and quantity == count:
            return basis, quantity
        if basis != PurchaseSettlementBasis.AGREED or (full and not package.data["has_difference"]):
            raise FinanceConflict("PACKAGE_SETTLEMENT_BASIS", "请按套餐订单套数或已约定的结算套数核价。")
        if quantity != quantity.to_integral_value():
            raise ValidationError({"selection_quantity": "结算套数须填写整数。"})
        return basis, quantity
    if full and not package.data["has_difference"]:
        return PurchaseSettlementBasis.ORDER, count
    if full and basis == PurchaseSettlementBasis.ORDER and quantity == count:
        return basis, quantity
    if (full or short) and basis == PurchaseSettlementBasis.AGREED and line.quantity_snapshot.get("package_basis") == signature:
        return basis, quantity
    return "", None


def _whole_order_selection(line, full, short, item, signature, count):
    """整单一口价：到齐就是一笔，多送不加钱；没到齐又完成采购的，按谈好的金额结一笔。"""
    if full:
        return PurchaseSettlementBasis.ORDER, count
    if item is not None and "settlement_basis" in item:
        basis, quantity = item["settlement_basis"], item.get("selection_quantity")
        if not basis:
            return "", None
        if not short:
            raise FinanceConflict("PACKAGE_NOT_READY", "包材还没到齐，或缺少终交依据。")
        if basis != PurchaseSettlementBasis.AGREED or quantity != count:
            raise FinanceConflict("PACKAGE_SETTLEMENT_BASIS", "整单计价没到齐的，请直接填谈好的金额。")
        return basis, quantity
    if short and line.settlement_basis == PurchaseSettlementBasis.AGREED and line.quantity_snapshot.get("package_basis") == signature:
        return line.settlement_basis, line.settlement_quantity
    return "", None


def _reprice_package(payable, line, package, *, item=None, reference=None):
    details = package.data
    full = details["state"] == READY
    saved_reference = payable.set_snapshot.get("short_delivery_reference", "")
    short_reference = saved_reference if reference is None else reference
    if reference and not details["can_close_short"]:
        raise FinanceConflict("PACKAGE_NOT_READY", "采购完成后才能登记套餐少交的终交依据。")
    short = bool(details["can_close_short"] and short_reference)
    signature = [details["order_quantity"], short_reference if short else "", details["purchase_completion"],
                 [[row[key] for key in ("id", "order_quantity", "received_quantity", "return_quantity", "accepted_quantity")]
                  for row in details["components"]]]
    if short and reference is None and line.quantity_snapshot.get("package_basis") != signature:
        short, short_reference = False, ""
    basis, quantity = _package_selection(line, package, full, short, item, signature)
    effective = package.full_inbound if full else package.last_qualified_inbound if short and quantity is not None else None
    old_date = payable.set_snapshot.get("completed_receipt_date")
    new_date = effective.inbound_date.isoformat() if effective else None
    tracks_terms = payable.set_snapshot.get("tracks_payment_terms", False)
    if tracks_terms and new_date != old_date:
        term = None
        if effective:
            term = SupplierPaymentTerm.objects.filter(
                supplier_id=payable.supplier_id, supplier__supplier_type=SupplierType.MATERIAL,
                effective_month__lte=effective.inbound_date.replace(day=1),
            ).order_by("-effective_month").first()
        for field, value in _term_snapshot(term, effective.inbound_date if effective else None).items():
            setattr(payable, field, value)

    count = details["order_quantity"]
    line.accepted_quantity = Decimal(count) if full else ZERO
    line.settlement_basis = basis
    line.settlement_quantity = quantity
    line.quantity_snapshot = {
        "order_quantity": count, "expected_quantity": count, "received_quantity": None, "return_quantity": None,
        "accepted_quantity": count if full else None, "accepted_option": count if full else None,
        "previously_settled_quantity": None, "order_limit": count if full else None, "difference_quantity": None,
        "selection_quantity": str(quantity) if quantity is not None else None,
        "receipt_unit": "整单" if details.get("whole_order") else "套", "by_roots": False, "multiple_batches": False, "quantity_known": count is not None,
        "selection_required": (full and details["has_difference"] and not details.get("whole_order")) or details["can_close_short"],
        "package_basis": signature if quantity is not None else None,
    }
    line.amount = line_amount(quantity, line.unit_price) if quantity is not None and line.unit_price is not None else None
    if package.data["reference_unit_price"] is not None:
        line.reference_unit_price = Decimal(package.data["reference_unit_price"])
        line.reference_amount = line_amount(Decimal(count), line.reference_unit_price)
    _save_pricing_line(line, "reference_unit_price", "reference_amount")
    payable.material_inbound = effective or package.first_inbound
    payable.inbound_number_snapshot = payable.material_inbound.inbound_number
    payable.set_snapshot = {
        **details, **({"tracks_payment_terms": True} if tracks_terms else {}),
        "state": READY if effective else details["state"], "completed_receipt_date": new_date,
        "settlement_month": new_date[:7] if new_date else None,
        "short_delivery_reference": short_reference if short else "",
        "full_order_received": full,
    }
    _update_payable_amount(payable, [line] if effective else [])
    return line


def _save_package_payable(payable):
    payable.save(update_fields=[
        "material_inbound", "inbound_number_snapshot", "set_snapshot", "payment_term", "payment_term_months",
        "due_month", "status", "amount", "tax_mode", "freight_mode", "updated_at",
    ])


def _legacy_package_lines(payable):
    return payable.lines.filter(batch_detail=False).filter(
        Q(purchase_order_line__calculation_snapshot__has_key="set_pricing")
        | Q(purchase_order_line__calculation_snapshot__has_key="set_pricing_review")
    )


def _check_package_history(package):
    if confirmed_package_sources(package.member_ids).exists():
        package.full_inbound = None
        package.data.update(state=NEEDS_REVIEW, can_close_short=False, purchase_completion=None, historical_payable=True)


def refresh_package_payables(order, *, actor=None, request=None):
    return [_refresh_package_payable(package, actor=actor, request=request)
            for package in purchase_package_receipts(order) if package.anchor.supplier_id]


def _refresh_package_payable(package, *, actor, request):
    _check_package_history(package)
    payable, created = PurchasePayable.objects.select_for_update().get_or_create(
        set_anchor_line=package.anchor,
        defaults={**_payable_defaults(package.first_inbound, package.anchor), "set_snapshot": {"tracks_payment_terms": True},
                  "material_inbound": package.first_inbound, "supplier": package.anchor.supplier},
    )
    if payable.status not in EDITABLE:
        return payable
    if created:
        whole_order = package.data.get("whole_order")
        name = package.anchor.part_name_snapshot or package.anchor.material_snapshot
        PurchasePayableLine.objects.create(
            payable=payable, purchase_order_line=package.anchor, accepted_quantity=ZERO,
            part_name_snapshot=name if whole_order else f"{name}套餐"[:300],
            source_unit_text_snapshot="整单" if whole_order else "套", currency_code_snapshot=payable.currency_code_snapshot,
        )
    before = _audit_snapshot(payable)
    _reprice_package(payable, payable.lines.get(), package)
    if created or before["set_snapshot"] != payable.set_snapshot or before["amount"] != payable.amount:
        _save_package_payable(payable)
        _audit(payable, action="CREATE" if created else "PACKAGE_SOURCE_UPDATED", actor=actor, before=before, request=request)

    sources = legacy_package_sources(package.member_ids)
    legacy_headers = sources.filter(payable__status__in=EDITABLE).values("payable_id")
    for legacy in PurchasePayable.objects.select_for_update().filter(pk__in=legacy_headers).order_by("id"):
        old = _audit_snapshot(legacy)
        sources.filter(payable=legacy).update(batch_detail=True)
        remaining = [line for line in _batch_pricing_lines(legacy) if line.accepted_quantity > ZERO]
        _update_payable_amount(legacy, remaining)
        legacy.save(update_fields=["status", "amount", "updated_at"])
        _audit(legacy, action="PACKAGE_SOURCE_GROUPED", actor=actor, before=old, request=request)
    return payable


def _lock_payable(payable_id):
    # 与收货、质检共用采购单锁，确认不同批次时也串行核对可结量。
    target = get_object_or_404(PurchasePayable.objects.select_related("material_inbound"), pk=payable_id)
    order_id = target.material_inbound.purchase_order_id
    if order_id:
        PurchaseOrder.objects.select_for_update().get(pk=order_id)
    return get_object_or_404(
        PurchasePayable.objects.select_for_update(of=("self",)).select_related("material_inbound"), pk=payable_id,
    )


def reconcile_receipt_payables(*, inbound, actor_employee, request):
    if inbound.purchase_order_id and inbound.lines.filter(
        Q(purchase_order_line__calculation_snapshot__has_key="set_pricing")
        | Q(purchase_order_line__calculation_snapshot__has_key="set_pricing_review")
    ).exists():
        refresh_package_payables(inbound.purchase_order, actor=actor_employee, request=request)
    returned_purchase_lines = inbound.lines.filter(
        Q(return_quantity__gt=0) | Q(return_weight_kg__gt=0) | Q(return_bar_count__gt=0),
    ).values("purchase_order_line_id")
    related = PurchasePayableLine.objects.filter(purchase_order_line_id__in=returned_purchase_lines).values("payable_id")
    payables = PurchasePayable.objects.select_for_update().filter(set_anchor_line__isnull=True).filter(
        Q(material_inbound=inbound) | Q(
            pk__in=related, status__in=[PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM],
        ),
    ).order_by("id")
    for payable in payables:
        if payable.status == PurchasePayableStatus.VOID:
            continue
        if payable.status == PurchasePayableStatus.WAITING_PAYMENT:
            raise FinanceConflict("PAYABLE_ALREADY_CONFIRMED", "该批应付已确认，请核对后再办理品质确认。")
        before = _audit_snapshot(payable)
        lines = _batch_pricing_lines(payable)
        if not lines:
            continue
        reviews = quantity_reviews(lines)
        for line in lines:
            _reprice_line(line, reviews.get(line.pk))
        billable = [line for line in lines if line.accepted_quantity > ZERO]
        fields = ["status", "amount", "updated_at"]
        if billable:
            _update_payable_amount(payable, billable)
        else:
            payable.status = PurchasePayableStatus.VOID
            payable.amount = Decimal("0.00")
            payable.voided_by_employee = actor_employee
            payable.voided_at = timezone.now()
            payable.void_reason = "本批质检后无可结算数量。"
            fields.extend(["voided_by_employee", "voided_at", "void_reason"])
        payable.save(update_fields=fields)
        _audit(payable, action="QUALITY_RECONCILED", actor=actor_employee, before=before, request=request)


def _editable_payable(request, payable_id):
    payable = _lock_payable(payable_id)
    require_matching_etag(request, payable)
    if payable.status not in {PurchasePayableStatus.WAITING_PRICE, PurchasePayableStatus.WAITING_FINANCE_CONFIRM}:
        raise FinanceConflict("PAYABLE_NOT_EDITABLE", "当前应付状态不能修改价格。")
    return payable


@transaction.atomic
def update_payable_pricing(request, payable_id, data):
    payable = _editable_payable(request, payable_id)
    if data.get("sync_packages"):
        legacy_ids = {str(pk) for pk in _legacy_package_lines(payable).values_list("purchase_order_line_id", flat=True)}
        if not legacy_ids or payable.set_anchor_line_id:
            raise FinanceConflict("PACKAGE_SYNC_NOT_REQUIRED", "该单没有需要归并的历史套餐。")
        packages = refresh_package_payables(payable.material_inbound.purchase_order, actor=request.employee, request=request)
        if payable.lines.filter(batch_detail=False).exists():
            return payable
        return next((record for record in packages
                     if legacy_ids.intersection(row["id"] for row in record.set_snapshot.get("components", []))), payable)
    if payable.set_anchor_line_id:
        return _update_package_pricing(payable, data, request)
    if _legacy_package_lines(payable).exists():
        raise FinanceConflict("PACKAGE_SYNC_REQUIRED", "请先归并历史套餐。")
    if data.get("short_delivery_reference"):
        raise ValidationError({"short_delivery_reference": "终交依据只用于套餐少交结清。"})
    before = _audit_snapshot(payable)
    lines = _batch_pricing_lines(payable)
    items = {str(item.get("id") or item.get("line_id")): item for item in data["lines"]}
    if items.keys() - {str(line.pk) for line in lines}:
        raise ValidationError({"lines": "价格明细不属于当前应付单。"})
    reviews = quantity_reviews(lines)
    for line in lines:
        item = items.get(str(line.pk))
        if item is not None:
            _set_line_price(line, item, request.employee)
        _reprice_line(line, reviews.get(line.pk), item)

    current_lines = [line for line in lines if line.accepted_quantity > ZERO]
    tax_modes = {line.tax_mode for line in current_lines if line.tax_mode not in (None, "")}
    freight_modes = {line.freight_mode for line in current_lines if line.freight_mode not in (None, "")}
    payable.tax_mode = data.get("tax_mode") if "tax_mode" in data else (
        tax_modes.pop() if len(tax_modes) == 1 and len(tax_modes) == len(current_lines) else None
    )
    payable.freight_mode = data.get("freight_mode") if "freight_mode" in data else (
        freight_modes.pop() if len(freight_modes) == 1 and len(freight_modes) == len(current_lines) else None
    )
    _update_payable_amount(payable, current_lines)
    payable.save(update_fields=["status", "amount", "tax_mode", "freight_mode", "updated_at"])
    _audit(payable, action="PRICE_UPDATE", actor=request.employee, before=before, request=request)
    return payable


def _set_line_price(line, item, employee):
    price_unit = (item.get("price_unit") or item.get("price_unit_text") or "").strip()
    source_unit = line.source_unit_text_snapshot.strip()
    if source_unit and price_unit.upper() != source_unit.upper():
        raise FinanceConflict("PRICE_UNIT_MISMATCH", "计价单位必须与入库来源单位一致。")
    line.unit_price = item["unit_price"]
    line.price_unit_text = price_unit
    line.price_source = item.get("price_source", "").strip()
    line.price_confirmed_by_name = employee.display_name
    line.price_remark = (item.get("price_confirmation_remark") or item.get("price_remark") or "").strip()
    line.tax_mode = item.get("tax_mode")
    line.freight_mode = item.get("freight_mode")
    line.price_confirmed_at = timezone.now()


@transaction.atomic
def price_legacy_package(request, payable_id, data):
    payable = _editable_payable(request, payable_id)
    item, = data["lines"]
    anchor = data["package_anchor_id"]
    package = next((candidate for candidate in purchase_package_receipts(payable.material_inbound.purchase_order)
                    if candidate.anchor.pk == anchor and candidate.anchor.supplier_id == payable.supplier_id), None)
    if not package or not _legacy_package_lines(payable).filter(
        pk=item.get("id") or item.get("line_id"), purchase_order_line_id__in=package.member_ids,
    ).exists():
        raise FinanceConflict("PACKAGE_SOURCE_NOT_FOUND", "所选明细已变更，请刷新后重新核对套餐。")
    _check_package_history(package)
    if package.data["state"] == NEEDS_REVIEW:
        raise FinanceConflict("PACKAGE_SOURCE_NOT_FOUND", "原采购套餐待核实，暂不能录价。")
    if PurchasePayable.objects.filter(set_anchor_line_id=anchor).exists():
        raise FinanceConflict("PACKAGE_ALREADY_GROUPED", "已生成整套应付，请刷新后在整套应付上核价。")
    grouped = _refresh_package_payable(package, actor=request.employee, request=request)
    price = {key: value for key, value in item.items() if key != "id"}
    price["line_id"] = grouped.lines.get().pk
    priced = _update_package_pricing(grouped, {**data, "lines": [price]}, request, package=package)
    payable.refresh_from_db(fields=["updated_at"])
    return priced, etag_for_instance(payable)


def _update_package_pricing(payable, data, request, *, package=None):
    package = package or _package_source(payable.material_inbound.purchase_order, payable)
    _check_package_history(package)
    if package.data["state"] == NEEDS_REVIEW:
        raise FinanceConflict("PACKAGE_SOURCE_NOT_FOUND", "原采购套餐待核实。")
    line = payable.lines.get()
    if len(data["lines"]) != 1:
        raise ValidationError({"lines": "套餐只接受一条套价明细。"})
    item = data["lines"][0]
    if str(item.get("id") or item.get("line_id")) != str(line.pk):
        raise ValidationError({"lines": "价格明细不属于当前套餐。"})
    before = _audit_snapshot(payable)
    _set_line_price(line, item, request.employee)
    _reprice_package(payable, line, package, item=item, reference=data.get("short_delivery_reference"))
    payable.tax_mode = data.get("tax_mode", item.get("tax_mode"))
    payable.freight_mode = data.get("freight_mode", item.get("freight_mode"))
    _save_package_payable(payable)
    _audit(payable, action="PRICE_UPDATE", actor=request.employee, before=before, request=request)
    return payable


@transaction.atomic
def confirm_payable(request, payable_id):
    payable = _lock_payable(payable_id)
    require_matching_etag(request, payable)
    if payable.material_inbound.status != MaterialInboundStatus.CONFIRMED:
        raise FinanceConflict("INBOUND_QUALITY_PENDING", "本批入库仍待质检，完成品质确认后才能确认应付。")
    if payable.status != PurchasePayableStatus.WAITING_FINANCE_CONFIRM:
        raise FinanceConflict("PAYABLE_NOT_READY", "应付单尚未完成核价，不能确认。")
    before = _audit_snapshot(payable)
    if payable.set_anchor_line_id:
        package = _package_source(payable.material_inbound.purchase_order, payable)
        _check_package_history(package)
        line = _reprice_package(payable, payable.lines.get(), package)
        if not payable.set_snapshot["completed_receipt_date"] or line.settlement_quantity is None:
            raise FinanceConflict("PACKAGE_NOT_READY", "套餐到货或终交依据已变化，请重新核对。")
        _save_package_payable(payable)
        billable = [line]
    else:
        if _legacy_package_lines(payable).exists():
            raise FinanceConflict("PACKAGE_SYNC_REQUIRED", "请先归并历史套餐。")
        lines = _batch_pricing_lines(payable)
        reviews = quantity_reviews(lines)
        for line in lines:
            _reprice_line(line, reviews.get(line.pk))
        billable = [line for line in lines if line.accepted_quantity > ZERO]
        if any(line.pk in reviews and line.settlement_quantity is None for line in billable):
            raise FinanceConflict("SETTLEMENT_QUANTITY_REQUIRED", "请刷新并核对本批结算数量。")
    if not billable or any(line.unit_price is None or line.amount is None for line in billable):
        raise FinanceConflict("PRICE_REQUIRED", "请先完成全部明细核价。")
    assert_after_cut_off(payable.material_inbound.inbound_date)
    assert_warehouse_can_confirm(payable)
    payable.amount = sum((line.amount for line in billable), Decimal("0.00"))
    payable.status = PurchasePayableStatus.WAITING_PAYMENT
    payable.confirmed_by_employee = request.employee
    payable.confirmed_at = timezone.now()
    payable.save(update_fields=["amount", "status", "confirmed_by_employee", "confirmed_at", "updated_at"])
    _audit(payable, action="CONFIRM", actor=request.employee, before=before, request=request)
    return payable


@transaction.atomic
def void_payable(request, payable_id, reason):
    payable = get_object_or_404(PurchasePayable.objects.select_for_update(), pk=payable_id)
    require_matching_etag(request, payable)
    if payable.status == PurchasePayableStatus.VOID:
        return payable
    if payable.status == PurchasePayableStatus.WAITING_PAYMENT:
        raise FinanceConflict("PAYABLE_NOT_VOIDABLE", "待付款采购应付不能再作废。")
    return void_pending_payable(payable, request.employee, reason.strip(), request)


def void_pending_payable(payable, employee, reason, request=None):
    before = _audit_snapshot(payable)
    payable.status = PurchasePayableStatus.VOID
    payable.void_reason = reason
    payable.voided_by_employee = employee
    payable.voided_at = timezone.now()
    payable.save(update_fields=["status", "void_reason", "voided_by_employee", "voided_at", "updated_at"])
    _audit(payable, action="VOID", actor=employee, before=before, request=request)
    return payable
