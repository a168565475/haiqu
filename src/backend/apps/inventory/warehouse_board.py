"""仓库看板只读汇总。库存与“材料库存”同源，出入库与“材料收发记录”同源、同权限。

半成品出入库由接口层按“半成品出入库记录”的范围传入。材料的单位有支、米、kg、片，不能相加，
所以汇总一律数品种和笔数，数量只在明细里带单位显示。
"""
from collections import Counter
from datetime import timedelta

from django.db.models import CharField, Count, F
from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone

from .material_stock_records import (
    MOVEMENT_LABELS, PAGE_FIELDS, _material_description, _populate_details, _record_query, _source_value, _sources,
)
from .models import MaterialStockMovement, PublicStockMovement
from .public_inventory_queries import public_raw_inventory_page, public_semi_inventory_page
from .public_stock_mode import public_flow_enabled
from .purchase_receiving_sections import assigned_receiving_sections


STOCK_LIMIT = 40
RECENT_LIMIT = 30
RANKING_LIMIT = 10
STOCK_READ_SIZE = 5000
SEMI_LABELS = {
    "INTERNAL_SEMI_RECEIPT": "车间半成品入库", "TUBE_OUTSOURCING_RETURN": "外发回货",
    "MATERIAL_ISSUE": "车间实发", "TUBE_OUTSOURCING_DISPATCH": "委外发料",
}
AGE_BUCKETS = ((30, "0–30 天"), (60, "31–60 天"), (90, "61–90 天"), (None, "90 天以上"))


def number(value):
    return None if value is None else int(value) if value == int(value) else float(value)


def quantity_with_unit(quantity, unit, weight=None):
    """五金不足一件时参考数为零，仍有实称重量，改用重量显示。"""
    if not quantity and weight:
        return {"quantity": number(weight), "unit": "kg"}
    return {"quantity": number(quantity), "unit": unit}


def stock_rows():
    legacy = not public_flow_enabled()
    _, raw = public_raw_inventory_page(page=1, page_size=STOCK_READ_SIZE, legacy=legacy)
    semi = public_semi_inventory_page(page=1, page_size=STOCK_READ_SIZE, legacy=legacy)["results"]
    rows = [{
        "kind": "RAW", "key": (row["raw_material_id"], row.get("identity_key"), row["unit__unit_name"]), "name": row["raw_material__material_name"], "specification": row["raw_material__specification"],
        "category": row["raw_material__category__category_name"], "warehouse": row["zone__warehouse__warehouse_name"],
        "inbound_at": row["latest_inbound_time"],
        **quantity_with_unit(row["inventory_quantity"], row["unit__unit_name"], row.get("weight_quantity")),
    } for row in raw]
    rows.extend({
        "kind": "SEMI", "key": row["identity_key"], "name": row["part_name"], "specification": row["specification"],
        "category": f"半成品 · {row['processing_status_label']}", "warehouse": row["warehouse_name"],
        "inbound_at": row["latest_inbound_time"], **quantity_with_unit(row["inventory_quantity"], row["unit"]),
    } for row in semi)
    rows.sort(key=lambda row: row["inbound_at"].isoformat() if row["inbound_at"] else "", reverse=True)
    return rows


def stock_data(today):
    rows = stock_rows()
    # 同一材料放在几个库区只算一种；行已按最近入库时间倒序，取最近一次入库计算库龄。
    materials = {}
    for row in rows:
        materials.setdefault((row["kind"], row["key"]), row)
    ages = Counter()
    for row in materials.values():
        if row["inbound_at"] is None:
            ages["没有入库日期"] += 1
            continue
        age = (today - timezone.localtime(row["inbound_at"]).date()).days
        ages[next(label for limit, label in AGE_BUCKETS if limit is None or age <= limit)] += 1
    kinds = Counter(kind for kind, _ in materials)
    labels = [label for _, label in AGE_BUCKETS] + ["没有入库日期"] * bool(ages["没有入库日期"])
    return {
        "raw_count": kinds["RAW"], "semi_count": kinds["SEMI"],
        "ages": [{"name": label, "count": ages[label]} for label in labels] if rows else [],
        "items": [{**{key: row[key] for key in ("name", "specification", "category", "warehouse", "quantity", "unit")},
                   "inbound_date": timezone.localtime(row["inbound_at"]).date() if row["inbound_at"] else None}
                  for row in rows[:STOCK_LIMIT]],
    }


def material_movements(request, direction, allowed, start, end):
    """原材料流水：两套库存台账各一个查询，附看板用的业务类型和品名。"""
    sources = _sources(request, direction, allowed)
    assigned = assigned_receiving_sections(request) if direction == "IN" else None
    filters = {"direction": direction, "task_number": "", "q": "", "end_date": end}

    def query(model, **extra):
        return _record_query(model, sources, {**filters, **extra}, assigned).order_by()

    month = []
    for model in (MaterialStockMovement, PublicStockMovement):
        description = _material_description(model is PublicStockMovement)
        month.append(query(model, start_date=start).annotate(
            board_kind=_source_value(sources, "record_kind", F("source_type"), CharField()),
            board_name=_source_value(sources, "item_name", description["item_name"], CharField()),
        ))
    latest = [row for model in (MaterialStockMovement, PublicStockMovement) for row in query(model).order_by(
        "-business_date", "-occurred_at", "-id").values(*PAGE_FIELDS)[:RECENT_LIMIT]]
    _populate_details(latest, sources)
    return month, [{
        "id": str(row["id"]), "direction": direction, "date": row["business_date"], "occurred_at": row["occurred_at"],
        "type": MOVEMENT_LABELS.get(row["record_kind"], row["record_kind"]), "number": row["voucher_number"],
        "name": row["item_name"], "specification": row["specification"], "warehouse": row["warehouse_name"],
        **quantity_with_unit(row["actual_quantity"], row["stock_unit"]),
    } for row in latest]


def semi_movements(rows, direction, start, end):
    """半成品流水。更正差额不是实际收发，不计入笔数。"""
    rows = rows.filter(source_type__in=SEMI_LABELS, business_date__lte=end).order_by()
    month = rows.filter(business_date__gte=start).annotate(
        board_kind=F("source_type"), board_name=KeyTextTransform("part_name", "balance__identity_snapshot"))
    latest = rows.order_by("-business_date", "-occurred_at", "-id")[:RECENT_LIMIT]
    result = []
    for row in latest:
        identity, snapshot = row.balance.identity_snapshot, row.snapshot or {}
        number_text = next((value for value in (row.business_number, *(snapshot.get(key) for key in (
            "issue_number", "dispatch_number", "receipt_number", "return_number", "order_number"))) if value), "")
        result.append({
            "id": str(row.pk), "direction": direction, "date": row.business_date, "occurred_at": row.occurred_at,
            "type": SEMI_LABELS[row.source_type], "number": number_text, "name": identity.get("part_name", ""),
            "specification": identity.get("specification") or identity.get("tube_diameter") or "",
            "warehouse": row.balance.zone.warehouse.warehouse_name,
            "quantity": number(row.quantity), "unit": identity.get("unit_name") or row.balance.unit.unit_name,
        })
    return [month], result


def movement_data(direction, sources, today):
    """sources 为各类流水的（本月查询, 最近明细）；同一方向合并成一份统计。"""
    month = today.replace(day=1)
    daily, kinds, names, recent = Counter(), Counter(), Counter(), []
    for queries, latest in sources:
        recent.extend(latest)
        for rows in queries:
            for row in rows.values("business_date", "board_kind").annotate(total=Count("pk")):
                daily[row["business_date"]] += row["total"]
                if row["business_date"] == today:
                    kinds[row["board_kind"]] += row["total"]
            for row in rows.values("board_name").annotate(total=Count("pk")):
                names[row["board_name"] or "未写品名"] += row["total"]
    recent.sort(key=lambda row: (row["date"], row["occurred_at"], row["id"]), reverse=True)
    return {
        "today": daily[today], "today_kinds": dict(kinds),
        "daily": [{"date": date, "count": daily[date]} for date in
                  (month + timedelta(days=offset) for offset in range((today - month).days + 1))],
        "ranking": [{"name": name, "count": count}
                    for name, count in sorted(names.items(), key=lambda pair: (-pair[1], pair[0]))[:RANKING_LIMIT]],
        "recent": recent[:RECENT_LIMIT],
    }
