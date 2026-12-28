"""把以前按米记的网布采购折成码：数量换算，单价不动（采购写的就是每码的价），金额重算。

收货记录、采购表、退货和还没核价的应付跟着改；库存本来就按米记，不动。打样采购不改。
一个事务里改完并自己核对，有一条不对就整笔撤回。
"""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
import uuid

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.core.audit import write_audit_log
from apps.finance.purchase_payable_models import PurchasePayable, PurchasePayableLine, PurchasePayableStatus
from apps.finance.purchase_payable_quantities import quantity_reviews
from apps.finance.purchase_payable_services import _reprice_line
from apps.inventory.direct_receipt_sources import line_key_for_snapshot
from apps.inventory.models import MaterialInboundLine
from apps.material_catalog.mesh_yards import METER, YARD, is_mesh, yards
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionTask

from .models import PurchaseGroup, PurchaseGroupLine, PurchaseOrder, PurchaseOrderLine, PurchaseReturnLine, SupplierPurchaseSheet
from .services import _money
from .set_pricing import line_set_pricing
from .task_ordering import ORDERED_STATUSES, product_sources, refresh_group
from .selectors import production_tasks_with_purchase_sources

EXPECTED = "purchase_receipt_expected_quantity"
LOCKED = (PurchaseGroup, PurchaseGroupLine, PurchaseOrder, PurchaseOrderLine, PurchaseReturnLine, SupplierPurchaseSheet,
          MaterialInboundLine, PurchasePayable, PurchasePayableLine)


class ConversionStopped(Exception):
    """没有改，或者已经整笔撤回。"""


class _Undo(Exception):
    pass


def _text(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def _group_lines():
    lines = PurchaseGroupLine.objects.filter(source_unit_text=METER).select_related("purchase_group").order_by("pk")
    return [line for line in lines if is_mesh(line.source_snapshot.get("material_selection_snapshot"))]


def _order_lines():
    lines = PurchaseOrderLine.objects.filter(source_unit_text=METER, purchase_order__source_type="PRODUCTION").select_related(
        "purchase_order").order_by("purchase_order__created_at", "purchase_order_id", "line_number")
    return [line for line in lines if is_mesh(line.material_selection_snapshot)]


def _receipts(line_ids):
    return list(MaterialInboundLine.objects.filter(purchase_order_line_id__in=line_ids).select_related("inbound").order_by(
        "inbound__created_at", "pk"))


def _payables(line_ids):
    """作废的应付保留当时的样子。"""
    return list(PurchasePayableLine.objects.filter(purchase_order_line_id__in=line_ids).exclude(
        payable__status=PurchasePayableStatus.VOID).select_related("payable").order_by("pk"))


def _need(snapshot):
    """需求快照和里面每一款的来源一起换。多款合并的，总数等于各款换算后相加，和重新从 BOM 算出来的一致。"""
    result = deepcopy(snapshot)
    for key in ("source_contributions", "external_source_snapshots"):
        if result.get(key):
            result[key] = [_need(row) for row in result[key]]
    if result.get("source_snapshot"):
        result["source_snapshot"] = _need(result["source_snapshot"])
    if result.get("source_unit_text") != METER:
        return result
    result["source_unit_text"] = YARD
    parts = result.get("source_contributions") or []
    if len(parts) > 1:
        total = sum(Decimal(row["required_quantity"]) for row in parts)
        result.update(required_quantity=format(total, "f"), source_quantity_text=format(total, "f"))
    elif result.get("required_quantity") is not None:
        result["required_quantity"] = str(yards(result["required_quantity"]))
    return result


def _split(values, whole_before, whole_after):
    """几笔分别换算。原来正好凑成一整笔的，换完也要正好，差的尾数放最后一笔。"""
    result = [yards(value) for value in values]
    if values and whole_before is not None and sum(values) == whole_before:
        result[-1] += whole_after - sum(result)
    return result


def _line_required(line):
    rows = (line.calculation_snapshot or {}).get("group_source_contributions")
    if line.required_quantity is None:
        return None
    if rows:
        return sum(yards(row["required_quantity"]) for row in rows).quantize(Decimal("0.0001"))
    return yards(line.required_quantity)


def _ordered(lines, groups):
    """每条采购行换算后的数量。"""
    result, by_group = {}, {}
    for line in lines:
        if line.actual_purchase_quantity is None:
            result[line.pk] = None
        elif line.purchase_group_line_id in groups and line.purchase_order.status in ORDERED_STATUSES and not line.purchase_order.archived_at:
            by_group.setdefault(line.purchase_group_line_id, []).append(line)
        else:
            result[line.pk], = _split([line.actual_purchase_quantity], line.required_quantity, _line_required(line))
    for key, rows in by_group.items():
        group = groups[key]
        after = Decimal(_need(group.source_snapshot)["required_quantity"]).quantize(Decimal("0.0001"))
        quantities = _split([row.actual_purchase_quantity for row in rows], group.required_quantity, after)
        result.update({row.pk: quantity for row, quantity in zip(rows, quantities)})
    return result


def _amount(line, quantity):
    if line_set_pricing(line) or line.amount is None or line.unit_price is None or quantity is None:
        return line.amount
    return _money(quantity * line.unit_price)


def _received(line, receipts, quantity):
    rows = [row for row in receipts if row.purchase_order_line_id == line.pk]
    return dict(zip([row.pk for row in rows], _split([row.received_quantity for row in rows], line.actual_purchase_quantity, quantity)))


def _problems(line, receipts, payables):
    found = []
    received = [row for row in receipts if row.purchase_order_line_id == line.pk]
    if any(row.unit_price is not None or row.payable.status == PurchasePayableStatus.WAITING_PAYMENT
           for row in payables if row.purchase_order_line_id == line.pk):
        found.append("财务已经核过价")
    if any(row.source_unit_text_snapshot != METER for row in received):
        found.append("收货记录的单位不是米")
    if received and line_set_pricing(line):
        found.append("按套计价而且已经收货")
    return "、".join(found)


def build_plan():
    lines, group_lines = _order_lines(), _group_lines()
    groups = {line.pk: line for line in group_lines}
    ids = [line.pk for line in lines]
    receipts, payables = _receipts(ids), _payables(ids)
    ordered = _ordered(lines, groups)
    rows = []
    for line in lines:
        quantity, order = ordered[line.pk], line.purchase_order
        rows.append({
            "kind": "采购单", "id": str(line.pk), "number": order.order_number, "task": order.production_task_number_snapshot,
            "date": order.created_at.date().isoformat(), "status": order.get_status_display(), "supplier": line.supplier_name_snapshot,
            "name": line.part_name_snapshot, "specification": line.specification_snapshot,
            "meters": _text(line.actual_purchase_quantity), "yards": _text(quantity), "unit_price": _text(line.unit_price),
            "amount_before": _text(line.amount), "amount_after": _text(_amount(line, quantity)),
            "received_meters": _text(sum((row.received_quantity for row in receipts if row.purchase_order_line_id == line.pk), Decimal(0))),
            "payables": sum(row.purchase_order_line_id == line.pk for row in payables),
            "problem": _problems(line, receipts, payables),
        })
    for line in group_lines:
        snapshot = line.source_snapshot
        terms = line.order_terms or {}
        rows.append({
            "kind": "待采购需求", "id": str(line.pk), "number": line.purchase_group.group_number,
            "task": line.purchase_group.production_task_number_snapshot, "date": line.purchase_group.created_at.date().isoformat(),
            "status": "已填未下单" if terms else "", "supplier": "", "name": snapshot.get("part_name_snapshot", ""),
            "specification": snapshot.get("specification_snapshot", ""), "meters": _text(line.required_quantity),
            "yards": _text(_need(snapshot)["required_quantity"]), "unit_price": terms.get("unit_price"),
            "amount_before": None, "amount_after": None, "received_meters": "0", "payables": 0, "problem": "",
        })
    encoded = json.dumps(rows, ensure_ascii=False, sort_keys=True)
    return {"rows": rows, "fingerprint": sha256(encoded.encode()).hexdigest()[:16]}


def _convert_groups(group_lines):
    for line in group_lines:
        required, terms = line.required_quantity, dict(line.order_terms or {})
        line.source_snapshot = _need(line.source_snapshot)
        line.required_quantity = Decimal(line.source_snapshot["required_quantity"])
        line.source_unit_text = YARD
        if quantity := terms.get("actual_purchase_quantity"):
            converted, = _split([Decimal(quantity)], required, line.required_quantity)
            line.order_terms = {**terms, "actual_purchase_quantity": _text(converted)}
        line.save()


def _convert_sheets(lines):
    by_id = {str(line.pk): line for line in lines}
    for sheet in SupplierPurchaseSheet.objects.filter(purchase_order_id__in={line.purchase_order_id for line in lines}):
        content, touched = deepcopy(sheet.content_snapshot), False
        for item in content.get("lines") or []:
            line = by_id.get(str(item.get("source_purchase_order_line_id")))
            if line is None:
                continue
            touched = True
            quantity = format(line.actual_purchase_quantity, "f")
            if item.get("physical_unit") == METER:
                item.update(physical_quantity=quantity, physical_unit=YARD)
            if item.get("unit") == METER:
                item.update(quantity=quantity, unit=YARD)
                if not item.get("set_pricing"):
                    item["amount"] = format(line.amount, "f") if line.amount is not None else ""
        if not touched:
            continue
        if content.get("total_amount") is not None:
            total = _money(sum((Decimal(item["amount"]) for item in content["lines"] if item.get("amount")), Decimal(0)))
            content["total_amount"], sheet.total_amount = format(total, "f"), total
        sheet.content_snapshot = content
        sheet.save(update_fields=["content_snapshot", "total_amount", "updated_at"])


def _convert_receipts(line, receipts, before, received):
    for row in receipts:
        if row.purchase_order_line_id != line.pk:
            continue
        returned = yards(row.return_quantity) if row.accepted_quantity else received[row.pk]
        row.received_quantity, row.return_quantity = received[row.pk], returned
        row.accepted_quantity = row.received_quantity - returned
        row.source_unit_text_snapshot = YARD
        if row.purchased_quantity_snapshot is not None:
            row.purchased_quantity_snapshot = (line.actual_purchase_quantity if row.purchased_quantity_snapshot == before
                                               else yards(row.purchased_quantity_snapshot))
        snapshot = row.calculation_snapshot or {}
        if snapshot.get(EXPECTED) is not None:
            expected = Decimal(snapshot[EXPECTED])
            row.calculation_snapshot = {**snapshot, EXPECTED: str(line.actual_purchase_quantity if expected == before else yards(expected))}
        row.save()
        PurchaseReturnLine.objects.filter(inbound_line=row).update(quantity=returned)


def _convert_lines(lines, groups, receipts, payables):
    ordered = _ordered(lines, groups)
    required = {line.pk: _line_required(line) for line in lines}
    changed = {}
    for line in lines:
        before, quantity = line.actual_purchase_quantity, ordered[line.pk]
        received = _received(line, receipts, quantity)
        amount = _amount(line, quantity)
        if amount != line.amount:
            changed[line.purchase_order_id] = changed.get(line.purchase_order_id, Decimal(0)) + amount - line.amount
        snapshot = deepcopy(line.calculation_snapshot or {})
        if snapshot.get("group_source_contributions"):
            snapshot["group_source_contributions"] = [_need(row) for row in snapshot["group_source_contributions"]]
        old_key = snapshot.get("direct_line_key")
        same_key = old_key and old_key == line_key_for_snapshot(vars(line))
        line.required_quantity, line.actual_purchase_quantity, line.amount = required[line.pk], quantity, amount
        line.source_unit_text, line.calculation_snapshot = YARD, snapshot
        if old_key:
            if not same_key:
                raise ConversionStopped(f"先收货的单 {line.purchase_order.order_number} 对不上原来的料，要先人工核对。")
            snapshot["direct_line_key"] = line_key_for_snapshot(vars(line))
        line.save()
        _convert_receipts(line, receipts, before, received)
    for order in PurchaseOrder.objects.filter(pk__in={line.purchase_order_id for line in lines}):
        if order.total_amount is not None:
            order.total_amount += changed.get(order.pk, Decimal(0))
        order.save(update_fields=["total_amount", "updated_at"])
    rows, purchases = {row.pk: row for row in receipts}, {line.pk: line for line in lines}
    for item in payables:
        purchase = purchases[item.purchase_order_line_id]
        item.accepted_quantity = rows[item.material_inbound_line_id].accepted_quantity
        item.source_unit_text_snapshot, item.reference_amount = YARD, purchase.amount
        item.save()
    # 应付里另存了应收、实收的核对数，用财务自己的规则按新数量重算一遍。
    reviewed = [item for item in payables if item.quantity_snapshot and not item.batch_detail]
    for item in reviewed:
        item.purchase_order_line = purchases[item.purchase_order_line_id]
    reviews = quantity_reviews(reviewed)
    for item in reviewed:
        _reprice_line(item, reviews.get(item.pk))
    PurchasePayable.objects.filter(pk__in={item.payable_id for item in payables}).update(updated_at=timezone.now())


def _stock_quantities():
    from apps.inventory.models import MaterialStockBalance, PublicStockBalance
    return [model.objects.aggregate(count=Sum("quantity"))["count"] for model in (MaterialStockBalance, PublicStockBalance)]


def _check(group_lines, lines, stock, operator):
    if _group_lines() or _order_lines():
        raise ConversionStopped("还有没折算到的网布。")
    if _stock_quantities() != stock:
        raise ConversionStopped("库存数量变了，折算不该动库存。")
    for order in PurchaseOrder.objects.filter(pk__in={line.purchase_order_id for line in lines}, total_amount__isnull=False).prefetch_related("lines"):
        if order.total_amount != sum((line.amount or Decimal(0) for line in order.lines.all()), Decimal(0)):
            raise ConversionStopped(f"采购单 {order.order_number} 的合计和明细对不上。")
    converted = {line.pk: line.required_quantity for line in group_lines}
    groups = PurchaseGroup.objects.filter(pk__in={line.purchase_group_id for line in group_lines}, archived_at__isnull=True,
                                          manual_completed_at__isnull=True, combined_into_sources__isnull=True)
    for group in groups:
        # 按最新 BOM 重新对一遍再撤回：折算过的行不能被当成换了料，也不能多出一行要重新买。
        before = {pk for pk in group.lines.values_list("pk", flat=True)}
        try:
            with transaction.atomic():
                task = production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk=group.production_task_id)).get()
                refresh_group(group, task, product_sources(task), actor_employee=operator, request=None)
                after = dict(group.lines.values_list("pk", "required_quantity"))
                raise _Undo
        except _Undo:
            pass
        except (APIException, ValueError, KeyError) as error:
            raise ConversionStopped(f"采购单 {group.group_number} 折算后和 BOM 对不上：{error}") from error
        lost = [pk for pk in before if pk in converted and after.get(pk) != converted[pk]]
        if lost or set(after) - before:
            raise ConversionStopped(f"采购单 {group.group_number} 折算后会被当成换了料。")


@transaction.atomic
def convert_purchases(*, fingerprint, operator_code):
    """没有要改的返回 None。"""
    operator = Employee.objects.filter(employee_code=operator_code).first()
    if operator is None:
        raise ConversionStopped("找不到这个经办人。")
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '10s'")
        # 别人照常能看，只是这几秒里存不进去。
        cursor.execute(f"LOCK TABLE {', '.join(model._meta.db_table for model in LOCKED)} IN SHARE ROW EXCLUSIVE MODE")
    plan = build_plan()
    if not plan["rows"]:
        return None
    if plan["fingerprint"] != fingerprint:
        raise ConversionStopped("出清单以后数据又变过，指纹对不上。请重新出清单、核对再执行。")
    if stuck := [f"{row['number']}：{row['problem']}" for row in plan["rows"] if row["problem"]]:
        raise ConversionStopped("这些要先人工处理：" + "；".join(stuck))
    stock = _stock_quantities()
    lines, group_lines = _order_lines(), _group_lines()
    ids = [line.pk for line in lines]
    receipts, payables = _receipts(ids), _payables(ids)
    _convert_lines(lines, {line.pk: line for line in group_lines}, receipts, payables)
    _convert_sheets(lines)
    _convert_groups(group_lines)
    for group in PurchaseGroup.objects.filter(pk__in={line.purchase_group_id for line in group_lines}):
        group.save(update_fields=["updated_at"])
    _check(group_lines, lines, stock, operator)
    write_audit_log(object_type="MESH_PURCHASE_UNIT", object_id=uuid.uuid5(uuid.NAMESPACE_OID, fingerprint), action="CONVERTED_TO_YARDS",
                    actor_employee=operator, before_data={"fingerprint": fingerprint, "rows": plan["rows"]},
                    after_data={"receipts": [str(row.pk) for row in receipts], "payables": [str(row.pk) for row in payables]})
    return {"purchase_lines": len(lines), "waiting_lines": len(group_lines), "receipts": len(receipts), "payables": len(payables)}
