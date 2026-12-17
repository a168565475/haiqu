"""采购入库的任务详情。材料沿用首页的合并结果，批次仍按实际收货单追溯。"""
from collections import defaultdict
from decimal import Decimal

from apps.procurement.models import PurchaseOrder, PurchaseOrderStatus

from .hardware_receipts import KG_UNITS, is_hardware_weight
from .models import MaterialInboundStatus
from .task_receipts import task_receipt_history


def _quantity(value):
    return format(Decimal(value), "f") if value is not None else None


def _total(records, kind, roots, by_weight):
    total = Decimal(0)
    for record in records:
        if roots:
            field = "bar_count"
        elif by_weight and (record.measurement_kind == "PIPE" or is_hardware_weight(record)):
            field = "weight_kg"
        else:
            field = "quantity"
        value = getattr(record, f"{kind}_{field}")
        # 旧单缺失根数或实重时，不能拿米数或参考件数代替。
        if value is None:
            return None
        total += value
    return total


def _material_row(item, number, by_line):
    lines = item["lines"]
    snapshot = item["source"] or vars(lines[0])
    roots = item["roots"]
    unit = snapshot["source_unit_text"]
    by_weight = not roots and unit in KG_UNITS
    suppliers = {line.supplier_id: line for line in lines if line.supplier_id}
    supplier = next(iter(suppliers.values())) if len(suppliers) == 1 else None
    row = {key: snapshot.get(key + "_snapshot", "") for key in (
        "bom_number", "product_line_id", "product_number", "product_code", "product_name",
        "product_specification", "section_type", "section_title", "category", "material", "part_name",
        "specification", "raw_material", "color",
    )}
    row.update({key: snapshot.get(key) for key in (
        "bom_id", "bom_line_id", "source_bom_line_id_snapshot", "material_catalog_id",
        "material_attributes_snapshot", "material_selection_snapshot", "calculation_snapshot",
        "source_quantity_field", "source_quantity_text", "quantity_parse_status",
    )})
    row.update({
        "id": item["key"], "line_number": number, "receiving_section": item["section"],
        "supplier_id": supplier.supplier_id if supplier else None,
        "supplier_number": supplier.supplier_number_snapshot if supplier else "",
        "supplier_type": supplier.supplier_type_snapshot if supplier else "",
        "supplier_categories": supplier.supplier_categories_snapshot if supplier else [],
        "supplier_name": "、".join(dict.fromkeys(line.supplier_name_snapshot for line in lines if line.supplier_name_snapshot)),
        "delivery_date": max((line.delivery_date for line in lines if line.delivery_date), default=None),
        "source_unit_text": unit, "quantity_unit": "根" if roots else "kg" if by_weight else unit,
        "required_quantity": _quantity(snapshot.get("required_quantity")),
        "demand_quantity": _quantity(item["demand"]), "actual_purchase_quantity": _quantity(item["purchased"]),
        "receipt_quantity_mode": "ROOTS" if roots else None,
        "raw_bar_length_m": _quantity(snapshot.get("raw_bar_length_m")),
        "raw_bar_weight_kg": _quantity(snapshot.get("raw_bar_weight_kg")),
        "suggested_bar_count": int(item["demand"]) if roots and item["demand"] is not None else None,
        "actual_bar_count": int(item["purchased"]) if roots and item["purchased"] is not None else None,
        "actual_purchase_weight_kg": _quantity(item["purchased"]) if by_weight else None,
        "unit_price": None, "amount": None,
    })
    # 后补采购仅增加采购量。直收在采购批次上的分摊不是新的收货，按原始入库行只计一次。
    records = [record for line in lines for record in by_line[line.pk]]
    confirmed = [record for record in records if record.inbound.status == MaterialInboundStatus.CONFIRMED]
    for kind, rows in (("received", records), ("accepted", confirmed), ("return", confirmed)):
        total = _total(rows, kind, roots, by_weight)
        row[f"{kind}_quantity"] = _quantity(total)
        row[f"{kind}_bar_count"] = int(total) if roots and total is not None else None
        row[f"{kind}_weight_kg"] = _quantity(total) if by_weight else None
    return row


def task_detail(task, orders, sections, summary):
    from apps.procurement.api.read_details import with_read_detail_records
    from apps.procurement.api.return_views import PurchaseReturnSerializer

    lines = [line for order in orders for line in order.lines.all()]
    visible_ids = {line.purchase_order_id for line in lines}
    purchases = with_read_detail_records(
        PurchaseOrder.objects.filter(production_task=task, pk__in=visible_ids).select_related("created_by_employee"),
        receiving_sections=sections,
    ).order_by("created_at", "pk")
    formal = [order for order in purchases if order.status != PurchaseOrderStatus.RECEIPT_ONLY]
    inbounds = [receipt for order in purchases for receipt in order.material_inbounds.all()]
    returns = [record for order in purchases for record in order.returns.all()]
    inbounds.sort(key=lambda receipt: (receipt.created_at, receipt.pk), reverse=True)
    returns.sort(key=lambda record: (record.created_at, record.pk), reverse=True)
    by_line = defaultdict(list)
    for receipt in inbounds:
        for record in receipt.lines.all():
            by_line[record.purchase_order_line_id].append(record)

    materials = [_material_row(item, number, by_line) for number, item in enumerate(summary["materials"], 1)]
    numbers = {str(line.supplier_id): line.supplier_number_snapshot for line in lines if line.supplier_id}
    suppliers = [
        {**supplier, "id": supplier["supplier_id"], "supplier_number": numbers.get(str(supplier["supplier_id"]), "")}
        for supplier in summary["supplier_summary"]
    ]
    status = next((order.status for order in formal if order.status != PurchaseOrderStatus.COMPLETED),
                  PurchaseOrderStatus.COMPLETED if formal else PurchaseOrderStatus.RECEIPT_ONLY)
    return {
        "id": str(task.pk), "task_receipts": True, "production_task_id": str(task.pk),
        "production_task_number": task.task_number, "sales_order_number": task.order_number,
        "is_historical_unlinked": task.sales_order_id is None, "source_type": "PRODUCTION",
        "source_number": task.task_number,
        "source_type_display": ("采购入库" if formal and len(formal) == len(purchases)
                                else "采购及直接入库" if formal else "直接入库"),
        "order_number": summary["order_number"], "purchase_group_id": None,
        "warnings": summary.get("warnings", []),
        "order_date": task.order_date, "delivery_date": task.delivery_date,
        "delivery_dates": sorted({line.delivery_date.isoformat() for line in lines if line.delivery_date}),
        "customer_name": purchases[0].customer_name_snapshot if purchases else "",
        "line_count": len(materials), "supplier_count": len(suppliers),
        "supplier_summary": suppliers, "product_summary": summary["product_summary"],
        "currency_code": summary["currency_code"], "currency_id": None, "currency_symbol": "", "total_amount": None,
        "status": status, "display_status": status, "status_display": summary["workflow_status_display"],
        "receiving_status": summary["receiving_status"],
        "created_by_name": "、".join(dict.fromkeys(
            order.created_by_employee.display_name if order.created_by_employee_id else "系统" for order in formal
        )),
        "created_at": formal[0].created_at if formal else None, "updated_at": summary["updated_at"],
        "completed_at": None, "completed_by_name": "", "completion_remark": "",
        "lines": materials, "inbound_colors": {str(line.pk): line.color_snapshot for line in lines},
        "inbounds": task_receipt_history(inbounds, lines),
        "returns": [{**row, "order_number": ""} for row in PurchaseReturnSerializer(returns, many=True).data],
    }
