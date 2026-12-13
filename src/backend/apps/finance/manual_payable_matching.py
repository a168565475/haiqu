from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.core.api.concurrency import PreconditionFailed, etag_for_instance, require_matching_etag
from apps.core.audit import write_audit_log
from apps.procurement.models import Supplier
from .exceptions import FinanceConflict
from .manual_payable_models import ManualPayable, ManualPayableCoverage, ManualPayableLine
from .purchase_payable_models import PurchasePayable, PurchasePayableStatus
from .purchase_payable_selectors import pricing_lines


COVER = ManualPayableCoverage.Decision.COVER
INDEPENDENT = ManualPayableCoverage.Decision.INDEPENDENT
ZERO = Decimal("0")


class ReconciliationDecisionSerializer(serializers.Serializer):
    manual_line_id = serializers.UUIDField()
    warehouse_line_id = serializers.UUIDField()
    warehouse_etag = serializers.CharField()
    decision = serializers.ChoiceField(choices=ManualPayableCoverage.Decision.choices)
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=ZERO, required=False)
    amount = serializers.DecimalField(max_digits=22, decimal_places=2, min_value=ZERO, required=False)

    def validate(self, attrs):
        if attrs["decision"] == COVER:
            if not attrs.get("quantity") or attrs.get("amount") is None:
                raise ValidationError("请填写本次重合的数量及金额。")
        elif attrs.get("quantity") or attrs.get("amount"):
            raise ValidationError("独立交易的重合数量和金额必须为零。")
        return attrs


class ReconciliationRowSerializer(serializers.Serializer):
    manual_id = serializers.UUIDField()
    manual_line_id = serializers.UUIDField()
    manual_etag = serializers.CharField()
    manual_number = serializers.CharField()
    manual_document_number = serializers.CharField()
    manual_task_number = serializers.CharField()
    manual_date = serializers.DateField()
    manual_status = serializers.CharField()
    manual_item = serializers.CharField()
    manual_specification = serializers.CharField()
    manual_unit = serializers.CharField()
    manual_quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    manual_amount = serializers.DecimalField(max_digits=22, decimal_places=2, allow_null=True)
    warehouse_id = serializers.UUIDField()
    warehouse_line_id = serializers.UUIDField()
    warehouse_etag = serializers.CharField()
    warehouse_number = serializers.CharField()
    warehouse_inbound_number = serializers.CharField()
    warehouse_task_number = serializers.CharField()
    warehouse_date = serializers.DateField()
    warehouse_status = serializers.CharField()
    warehouse_item = serializers.CharField()
    warehouse_specification = serializers.CharField()
    warehouse_unit = serializers.CharField()
    warehouse_quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    warehouse_amount = serializers.DecimalField(max_digits=22, decimal_places=2, allow_null=True)
    reason = serializers.CharField()
    decision = serializers.CharField(allow_blank=True)
    needs_review = serializers.BooleanField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, allow_null=True)
    amount = serializers.DecimalField(max_digits=22, decimal_places=2, allow_null=True)


class ReconciliationResponseSerializer(serializers.Serializer):
    data = ReconciliationRowSerializer(many=True)


def _warehouse_task(line):
    inbound_line = line.material_inbound_line
    if inbound_line and inbound_line.production_task_number_snapshot:
        return inbound_line.production_task_number_snapshot
    return line.purchase_order_line.purchase_order.production_task_number_snapshot


def _task_key(value):
    value = value.strip().upper()
    return value[2:] if value.startswith("HT") and value[2:3].isdigit() else value


def _task_variants(tasks):
    keys = {_task_key(s) for s in tasks if s}
    return keys | {"HT" + s for s in keys if s[:1].isdigit()}


def _warehouse_quantity(line):
    return line.settlement_quantity if line.settlement_quantity is not None else line.accepted_quantity


def _warehouse_unit(line):
    return line.price_unit_text or line.source_unit_text_snapshot


def _pricing_snapshot(manual, warehouse):
    return {"quantity": str(_warehouse_quantity(warehouse)), "amount": str(warehouse.amount),
            "unit": _warehouse_unit(warehouse), "unit_price": str(warehouse.unit_price),
            "manual_amount": str(manual.amount), "manual_unit_price": str(manual.unit_price)}


def _reason(manual, warehouse):
    bill = warehouse.payable
    same_document = manual.payable.document_number and manual.payable.document_number in (
        bill.inbound_number_snapshot, bill.purchase_order_number_snapshot, bill.number,
    )
    mt, wt = _task_key(manual.task_number), _task_key(_warehouse_task(warehouse))
    if mt and wt and mt != wt:
        return ""
    item = manual.item_name.strip().casefold()
    warehouse_names = {name.strip().casefold() for name in (warehouse.material_snapshot, warehouse.part_name_snapshot) if name}
    same_item = item and item in warehouse_names
    same_spec = manual.specification and manual.specification.strip().casefold() == warehouse.specification_snapshot.strip().casefold()
    same_qty = manual.quantity == _warehouse_quantity(warehouse)
    if same_document and (same_item or same_spec or same_qty or not warehouse_names):
        return "同一往来档案，原单号和行信息相符"
    if mt and mt == wt and (same_item or same_spec or same_qty):
        return "同一往来档案，生产单号和行信息相符"
    if manual.payable.business_date == bill.material_inbound.inbound_date and (same_item or same_spec):
        return "同一往来档案、日期及品名或规格"
    return ""


def _pairs(*, manual_id=None, warehouse_id=None):
    manual = ManualPayableLine.objects.select_related("payable")
    warehouse = pricing_lines().filter(payable__currency_code_snapshot="CNY").exclude(
        payable__status=PurchasePayableStatus.VOID,
    ).select_related("payable__material_inbound", "purchase_order_line__purchase_order", "material_inbound_line")
    decisions = ManualPayableCoverage.objects.all()
    if manual_id is not None:
        manual = list(manual.filter(payable_id=manual_id))
        if not manual or not manual[0].payable.supplier_id:
            return []
        bill = manual[0].payable
        decisions = decisions.filter(manual_line__payable=bill)
        tasks = _task_variants(line.task_number for line in manual)
        candidates = (Q(payable__material_inbound__inbound_date=bill.business_date)
                      | Q(material_inbound_line__production_task_number_snapshot__in=tasks)
                      | Q(purchase_order_line__purchase_order__production_task_number_snapshot__in=tasks)
                      | Q(pk__in=decisions.values("warehouse_line_id")))
        if bill.document_number:
            candidates |= (Q(payable__inbound_number_snapshot=bill.document_number)
                           | Q(payable__purchase_order_number_snapshot=bill.document_number)
                           | Q(payable__number=bill.document_number))
        warehouse = warehouse.filter(candidates, payable__supplier_id=bill.supplier_id)
    else:
        warehouse = list(warehouse.filter(payable_id=warehouse_id))
        if not warehouse or not warehouse[0].payable.supplier_id:
            return []
        bill = warehouse[0].payable
        decisions = decisions.filter(warehouse_line__payable=bill)
        tasks = _task_variants(_warehouse_task(line) for line in warehouse)
        documents = {doc for doc in (bill.inbound_number_snapshot, bill.purchase_order_number_snapshot, bill.number) if doc}
        manual = manual.filter(
            Q(payable__business_date=bill.material_inbound.inbound_date) | Q(payable__document_number__in=documents)
            | Q(task_number__in=tasks) | Q(pk__in=decisions.values("manual_line_id")), payable__supplier_id=bill.supplier_id,
        )

    by_pair = {(d.manual_line_id, d.warehouse_line_id): d for d in decisions}
    result = []
    for m in manual:
        for w in warehouse:
            decision = by_pair.get((m.pk, w.pk))
            reason = _reason(m, w)
            if reason or decision:
                result.append((m, w, decision, reason or "已保存的财务核对"))
    return result


def _stale(decision, manual, warehouse):
    return bool(decision and decision.decision == COVER and decision.warehouse_snapshot != _pricing_snapshot(manual, warehouse))


def reconciliation_rows(*, manual_id=None, warehouse_id=None):
    rows = []
    for m, w, d, reason in _pairs(manual_id=manual_id, warehouse_id=warehouse_id):
        bill = w.payable
        rows.append({
            "manual_id": m.payable_id, "manual_line_id": m.pk, "manual_etag": etag_for_instance(m.payable),
            "manual_number": m.payable.number, "manual_document_number": m.payable.document_number,
            "manual_task_number": m.task_number, "manual_date": m.payable.business_date,
            "manual_status": m.payable.status, "manual_item": m.item_name, "manual_specification": m.specification,
            "manual_unit": m.unit, "manual_quantity": m.quantity, "manual_amount": m.amount,
            "warehouse_id": bill.pk, "warehouse_line_id": w.pk, "warehouse_etag": etag_for_instance(bill),
            "warehouse_number": bill.number, "warehouse_inbound_number": bill.inbound_number_snapshot,
            "warehouse_task_number": _warehouse_task(w), "warehouse_date": bill.material_inbound.inbound_date,
            "warehouse_status": bill.status, "warehouse_item": w.part_name_snapshot or w.material_snapshot,
            "warehouse_specification": w.specification_snapshot, "warehouse_unit": _warehouse_unit(w),
            "warehouse_quantity": _warehouse_quantity(w), "warehouse_amount": w.amount,
            "reason": reason, "decision": d.decision if d else "", "needs_review": not d or _stale(d, m, w),
            "quantity": d.quantity if d else None, "amount": d.amount if d else None,
        })
    return ReconciliationRowSerializer(rows, many=True).data


def _lock_supplier(supplier_id):
    # 两边可能同时确认；仅锁共用的往来档案，不阻塞引用该档案的正常收货。
    if supplier_id:
        Supplier.objects.select_for_update(no_key=True).only("pk").get(pk=supplier_id)


def _assert_reviewed(pairs, manual_confirming):
    for manual, warehouse, decision, _ in pairs:
        posted = (warehouse.payable.status == PurchasePayableStatus.WAITING_PAYMENT if manual_confirming
                  else manual.payable.status == ManualPayable.Status.CONFIRMED)
        if posted and (not decision or _stale(decision, manual, warehouse)):
            raise FinanceConflict("PAYABLE_RECONCILIATION_REQUIRED", "已记账的另一来源有相符明细，请先完成重复核对。",
                                  meta={"manual_id": str(manual.payable_id), "warehouse_id": str(warehouse.payable_id)})


def assert_manual_can_confirm(manual):
    _lock_supplier(manual.supplier_id)
    _assert_reviewed(_pairs(manual_id=manual.pk), manual_confirming=True)


def assert_warehouse_can_confirm(warehouse):
    _lock_supplier(warehouse.supplier_id)
    _assert_reviewed(_pairs(warehouse_id=warehouse.pk), manual_confirming=False)


def _validate_coverage(m, w, quantity, amount):
    if m.unit.strip().casefold() != _warehouse_unit(w).strip().casefold():
        raise ValidationError("两边的结算单位不同，请先核对单位。")
    existing = ManualPayableCoverage.objects.filter(decision=COVER).exclude(manual_line=m, warehouse_line=w).exclude(
        warehouse_line__payable__status=PurchasePayableStatus.VOID,
    )
    for qs, max_quantity, max_amount in (
        (existing.filter(manual_line=m), m.quantity, m.amount),
        (existing.filter(warehouse_line=w), _warehouse_quantity(w), w.amount),
    ):
        if max_amount is None:
            raise ValidationError("请先补齐两边的核价金额，再确认重合部分。")
        used = qs.aggregate(quantity=Sum("quantity"), amount=Sum("amount"))
        total_quantity = (used["quantity"] or ZERO) + quantity
        total_amount = (used["amount"] or ZERO) + amount
        if total_quantity > max_quantity or total_amount > max_amount:
            raise ValidationError("累计重合数量或金额超过了来源行。")
        if total_quantity == max_quantity and total_amount != max_amount:
            raise ValidationError("整行数量均已覆盖，累计重合金额须与原行金额核平。")


@transaction.atomic
def set_decision(request, manual_id, data):
    bill = get_object_or_404(ManualPayable.objects.select_for_update(), pk=manual_id)
    require_matching_etag(request, bill)
    warehouse = get_object_or_404(PurchasePayable.objects.select_for_update(of=("self",)), lines__id=data["warehouse_line_id"])
    if etag_for_instance(warehouse) != data["warehouse_etag"]:
        raise PreconditionFailed("仓库应付已变化，请刷新后重新核对。")
    _lock_supplier(bill.supplier_id)
    pair = next(((m, w, d) for m, w, d, _ in _pairs(manual_id=bill.pk)
                 if m.pk == data["manual_line_id"] and w.pk == data["warehouse_line_id"]), None)
    if not pair:
        raise ValidationError("请选择当前单据同一往来档案的候选明细。")
    m, w, previous = pair
    quantity, amount = data.get("quantity", ZERO), data.get("amount", ZERO)
    if (previous and previous.decision == data["decision"] and previous.quantity == quantity
            and previous.amount == amount and not _stale(previous, m, w)):
        return reconciliation_rows(manual_id=bill.pk)
    if bill.status == ManualPayable.Status.CONFIRMED and warehouse.status == PurchasePayableStatus.WAITING_PAYMENT:
        raise FinanceConflict("PAYABLE_RECONCILIATION_LOCKED", "两边均已记账，核对结论已锁定。")
    if data["decision"] == COVER:
        _validate_coverage(m, w, quantity, amount)
    decision, _ = ManualPayableCoverage.objects.update_or_create(
        manual_line=m, warehouse_line=w, defaults={
            "decision": data["decision"], "quantity": quantity, "amount": amount,
            "warehouse_snapshot": _pricing_snapshot(m, w), "decided_by_employee": request.employee,
        })
    bill.save(update_fields=["updated_at"])
    before = {"decision": previous.decision, "quantity": previous.quantity, "amount": previous.amount} if previous else {}
    write_audit_log(object_type="MANUAL_PAYABLE", object_id=bill.pk, action="RECONCILE", actor_employee=request.employee,
                    before_data=before, after_data={"id": decision.pk, **data},
                    context_type="PURCHASE_PAYABLE", context_id=warehouse.pk, request=request)
    return reconciliation_rows(manual_id=bill.pk)
