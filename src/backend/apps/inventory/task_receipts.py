"""按任务登记一次到货。仓管不选采购批次，原采购结算和质检仍保留各自的凭证。"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import CharField, Count, F, Max
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce

from apps.procurement.models import PurchaseOrder, PurchaseOrderLine

from .direct_receipt_totals import _identity
from .models import MaterialInboundStatus
from .pipe_receipt_basis import root_receipt_line_ids
from .purchase_receiving_sections import open_receiving_orders, with_receiving_section
from .selectors import material_received_totals


def plan_task_receipt(task, section, items):
    """同物料、同供应商、同一计量口径按采购顺序使用剩余量，超出部分仍允许直收。"""
    orders = PurchaseOrder.objects.filter(
        open_receiving_orders(), production_task=task, source_type="PRODUCTION", archived_at__isnull=True,
    )
    order_ids = list(orders.select_for_update(of=("self",)).order_by("pk").values_list("pk", flat=True))
    rows = with_receiving_section(PurchaseOrderLine.objects.filter(
        purchase_order_id__in=order_ids, actual_purchase_quantity__gt=0,
        supplier_id__in={item["supplier_id"] for item in items},
    )).filter(receiving_section=section).select_related("purchase_order").order_by(
        "purchase_order__created_at", "purchase_order_id", "line_number",
    )
    by_material = defaultdict(list)
    keys = {item["line_key"] for item in items}
    for line in rows:
        key = _identity(line)
        if key in keys:
            by_material[key, line.supplier_id].append(line)
    lines = [line for group in by_material.values() for line in group]
    roots = root_receipt_line_ids(lines)
    recorded = material_received_totals([line.pk for line in lines]) if lines else {}
    groups = defaultdict(list)
    extra = []
    for item in items:
        field = next(key for key in ("received_quantity", "received_bar_count", "received_weight_kg") if key in item)
        remaining = item[field]
        for line in by_material[item["line_key"], item["supplier_id"]]:
            if (field == "received_bar_count") != (line.pk in roots):
                continue
            ordered = line.actual_bar_count if line.pk in roots else line.actual_purchase_quantity
            available = ordered - recorded.get(line.pk, 0)
            if available <= 0:
                continue
            used = min(available, remaining)
            row = {k: v for k, v in item.items() if k not in ("line_key", "supplier_id")}
            row.update(purchase_order_line_id=line.pk, expected_remaining_quantity=available)
            row[field] = int(used) if line.pk in roots else used
            groups[line.purchase_order_id].append(row)
            remaining -= used
            if not remaining:
                break
        if remaining:
            extra.append({**item, field: int(remaining) if field == "received_bar_count" else remaining})
    return list(groups.values()), extra


def task_receipt_activity(visible_lines, order_ids):
    # 同次提交按仓库动作计一次。待质检计数仍取实际需要品质处理的凭证数。
    submission = Coalesce(KeyTextTransform("task_receipt_id", "calculation_snapshot"),
                          Cast(F("inbound_id"), CharField()), output_field=CharField())
    rows = visible_lines.filter(inbound__purchase_order_id__in=order_ids).order_by().values(
        task_id=F("inbound__purchase_order__production_task_id"),
    ).annotate(latest=Max("inbound__updated_at"), count=Count(submission, distinct=True))
    return {row["task_id"]: row for row in rows}


def _warehouse_materials(lines, sources):
    """同一填报行可能拆到几张凭证。按原材料归并，同一材料不同质检结果分别展示。"""
    grouped = defaultdict(list)
    materials = set()
    for line in lines:
        source = sources.get(str(line["purchase_order_line_id"]))
        key = _identity(source) if source else None
        material = (key, source.supplier_id) if key else line["id"]
        materials.add(material)
        grouped[material, line["inbound_status"], line["quality_remark"],
                line["warehouse_name"], line["zone_name"], line["location_number"]].append(line)
    rows = []
    for parts in grouped.values():
        row = dict(parts[0])
        if len(parts) > 1:
            row["inbound_number"] = "、".join(dict.fromkeys(part["inbound_number"] for part in parts))
            for kind in ("received", "accepted", "return"):
                for unit in ("quantity", "weight_kg", "bar_count", "piece_count"):
                    field = f"{kind}_{unit}"
                    values = [part[field] for part in parts]
                    if None in values:
                        row[field] = None
                    else:
                        total = sum(map(Decimal, values))
                        row[field] = int(total) if unit == "bar_count" else format(total, "f")
        rows.append(row)
    return rows, len(materials)


def task_receipt_history(receipts, purchase_lines):
    """只在仓库任务视图归并同一次提交，保留所有入库单号和逐行质检状态。"""
    from apps.procurement.api.read_details import ReadInboundSerializer

    groups = defaultdict(list)
    for receipt in ReadInboundSerializer(receipts, many=True).data:
        lines = receipt["lines"]
        key = (lines[0]["calculation_snapshot"] or {}).get("task_receipt_id") if lines else None
        groups[key or receipt["id"]].append(receipt)
    sources = {str(line.pk): line for line in purchase_lines}
    history = []
    for parts in groups.values():
        if len(parts) == 1:
            history.append(parts[0])
            continue
        batches = sorted(parts, key=lambda row: (row["created_at"], row["inbound_number"]))
        row = dict(batches[0])
        row["inbound_number"] = "、".join(part["inbound_number"] for part in batches)
        row["lines"] = [
            {**line, "inbound_status": part["status"], "inbound_number": part["inbound_number"]}
            for part in batches for line in part["lines"]
        ]
        row["material_lines"], row["material_count"] = _warehouse_materials(row["lines"], sources)
        # 一车货可以跨几类材料，分区写全，不只写第一张入库单的
        sections = dict.fromkeys(part["material_section_display"] for part in batches if part["material_section_display"])
        row["material_section_display"] = "、".join(sections)
        inspectors = dict.fromkeys(part["quality_confirmed_by_name"] for part in batches if part["quality_confirmed_by_name"])
        row["quality_confirmed_by_name"] = "、".join(inspectors)
        row["quality_confirmed_at"] = max((p["quality_confirmed_at"] for p in batches if p["quality_confirmed_at"]), default=None)
        if len({part["status"] for part in batches}) > 1:
            row.update(status=MaterialInboundStatus.PENDING_QUALITY, status_display="部分已检", quality_confirmed_at=None)
        elif row["status"] == MaterialInboundStatus.CONFIRMED:
            row["status_display"] = "全部退货" if all(p["status_display"] == "全部退货" for p in batches) else "已入库"
        history.append(row)
    return history
