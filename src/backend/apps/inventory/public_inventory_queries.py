"""公共余额只按实物和库区展示；采购与领用原单继续独立追溯。"""
from decimal import Decimal

from django.db.models import Count, Exists, F, Max, OuterRef, Q, Sum
from django.db.models.functions import Collate, Coalesce

from apps.workshop_config.models import Craft

from .bom_inventory_sections import (
    LEGACY_FABRIC_CRAFT_CODES, LEGACY_RAW_FIELDS, RAW_SECTIONS, SEMI_SECTIONS,
    TUBE_PROCESSING_LABELS, semi_inventory_attributes,
)
from .models import MaterialStockMovement, PublicStockBalance, PublicStockMovement
from .public_stock_identity import validate_public_identity
from .selectors import material_inventory_rows, stock_receipt_source_lines


def public_raw_inventory_page(*, page, page_size, keyword="", section_title="", warehouse_id="", zone_id="", location_id="", legacy=False, bom_section=""):
    filters = dict(keyword=keyword, section_title=section_title, warehouse_id=warehouse_id,
                   zone_id=zone_id, location_id=location_id)
    legacy_names = RAW_SECTIONS[bom_section][1] if bom_section else ()
    attribute_fields = tuple(f"raw_material__{name}" for name in LEGACY_RAW_FIELDS.values()) if bom_section else ()
    # 普通材料本来就是公共账；旧口径管材不能混进公共根米余额。
    # 不足一件的五金仍有实称重量；参考数为零时也保留在库存列表。
    ordinary_rows = material_inventory_rows(**filters, raw_category_names=legacy_names, attribute_fields=attribute_fields).filter(
        Q(inventory_quantity__gt=0) | Q(weight_quantity__gt=0))
    if not legacy:
        ordinary_rows = ordinary_rows.filter(measurement_kind="OTHER").exclude(raw_material__category__category_name="管材")
    balances = PublicStockBalance.objects.filter(
        stock_kind__in=["CATALOG_RAW"] if legacy else ["RAW_PIPE", "CATALOG_RAW"], quality="AVAILABLE",
    ).filter(Q(quantity__gt=0) | Q(weight_quantity__gt=0)).select_related(
        "raw_material__category", "raw_material__color", "material_catalog", "unit", "zone__warehouse")
    if bom_section:
        balances = balances.filter(
            Q(stock_kind="CATALOG_RAW", material_catalog__category_key=bom_section)
            | Q(stock_kind="RAW_PIPE", raw_material__category__category_name__in=legacy_names))
    if keyword:
        matching = stock_receipt_source_lines(PublicStockMovement).filter(
            raw_material_information_id=OuterRef("raw_material_id"), material_pinyin_search__icontains=keyword)
        balances = balances.annotate(inbound_match=Exists(matching)).filter(
            Q(raw_material__semi_finished_number__icontains=keyword)
            | Q(raw_material__category__category_name__icontains=keyword)
            | Q(raw_material__material_name__icontains=keyword)
            | Q(raw_material__specification__icontains=keyword)
            | Q(raw_material__material__icontains=keyword) | Q(inbound_match=True)
            | Q(identity_snapshot__material_selection_snapshot__display_name__icontains=keyword))
    if section_title:
        matching = stock_receipt_source_lines(PublicStockMovement).filter(
            raw_material_information_id=OuterRef("raw_material_id"), section_title_snapshot=section_title)
        balances = balances.annotate(section_match=Exists(matching)).filter(
            Q(raw_material__category__category_name=section_title) | Q(section_match=True)
            | Q(stock_kind="CATALOG_RAW", material_catalog__category_key={
                "管材": "TUBE", "管材类": "TUBE", "五金件": "HARDWARE", "塑料件类": "PLASTIC",
                "辅料类": "AUXILIARY", "面料类": "FABRIC", "包材类": "PACKAGING"}.get(section_title, section_title)))
    if warehouse_id:
        balances = balances.filter(zone__warehouse_id=warehouse_id)
    if zone_id:
        balances = balances.filter(zone_id=zone_id)
    if location_id:
        balances = balances.none()
    count = ordinary_rows.count() + balances.count()
    start = (page - 1) * page_size
    if start >= count:
        return count, []
    end = min(page * page_size, count)
    # 两个来源各取前 end 行再归并；分别 OFFSET 会遗漏另一来源前面的记录。
    # SQL 与 Python 使用相同顺序，空时间排后，单位名称使用 C 排序规则。
    rows = list(ordinary_rows.order_by(
        F("latest_inbound_time").desc(nulls_last=True), "-raw_material_id", "-zone_id",
        Collate("unit__unit_name", "C").desc(),
    )[:end])
    balances = balances.annotate(
        material_sort_id=Coalesce("raw_material_id", "material_catalog_id"),
        inbound_count=Count("movements__source_id", distinct=True,
            filter=Q(movements__direction="IN") & ~Q(movements__source_type="PUBLIC_STOCK_OPENING")),
        latest_inbound_time=Max("movements__occurred_at", filter=Q(movements__direction="IN")),
    ).order_by(F("latest_inbound_time").desc(nulls_last=True), "-material_sort_id", "-zone_id", "-pk")[:end]
    for balance in balances:
        material, zone = balance.raw_material, balance.zone
        if balance.stock_kind == "CATALOG_RAW":
            selected = balance.identity_snapshot["material_selection_snapshot"]
            attrs = selected["attributes"]
            title = {"TUBE": "管材类", "HARDWARE": "五金件", "PLASTIC": "塑料件类", "AUXILIARY": "辅料类",
                     "FABRIC": "面料类", "PACKAGING": "包材类"}[balance.material_catalog.category_key]
            rows.append({"_balance_id": str(balance.pk), "material_catalog_id": str(balance.material_catalog_id),
                "material_selection_snapshot": selected, "identity_key": balance.identity_key,
                "inventory_key": f"CATALOG_RAW|{balance.pk}", "measurement_kind": "PIPE" if balance.raw_bar_length_m else "HARDWARE_WEIGHT" if selected["category_key"] == "HARDWARE" else "CATALOG",
                "raw_bar_length_m": balance.raw_bar_length_m,
                "raw_material_id": balance.material_catalog_id, "raw_material__item_type": "MATERIAL",
                "raw_material__category__category_name": title, "raw_material__semi_finished_number": "",
                "raw_material__material_name": selected["name"], "raw_material__specification": " / ".join(attrs.values()),
                "raw_material__material": attrs.get("material", ""), "raw_material__color__color_name": attrs.get("color", ""),
                "raw_material__color_snapshot": "", "unit__unit_name": selected["unit_name"],
                "zone_id": zone.pk, "zone__zone_name": zone.zone_name, "zone__warehouse_id": zone.warehouse_id,
                "zone__warehouse__warehouse_number": zone.warehouse.warehouse_number, "zone__warehouse__warehouse_name": zone.warehouse.warehouse_name,
                "inventory_quantity": balance.quantity, "meter_quantity": balance.meter_quantity,
                "bar_weight_kg": balance.bar_weight_kg, "weight_quantity": balance.weight_quantity,
                "inbound_count": balance.inbound_count, "latest_inbound_time": balance.latest_inbound_time})
            continue
        rows.append({
            "_balance_id": str(balance.pk),
            **{field: getattr(material, field.removeprefix("raw_material__")) for field in attribute_fields},
            "measurement_kind": "PIPE", "raw_bar_length_m": balance.raw_bar_length_m,
            "raw_material_id": material.pk, "raw_material__item_type": material.item_type,
            "raw_material__category__category_name": material.category.category_name,
            "raw_material__semi_finished_number": material.semi_finished_number or "",
            "raw_material__material_name": material.material_name,
            "raw_material__specification": material.specification, "raw_material__material": material.material,
            "raw_material__color__color_name": material.color.color_name if material.color_id else "",
            "raw_material__color_snapshot": material.color_snapshot,
            "unit__unit_name": balance.unit.unit_name, "zone_id": zone.pk, "zone__zone_name": zone.zone_name,
            "zone__warehouse_id": zone.warehouse_id, "zone__warehouse__warehouse_number": zone.warehouse.warehouse_number,
            "zone__warehouse__warehouse_name": zone.warehouse.warehouse_name,
            "inventory_quantity": balance.quantity, "meter_quantity": balance.meter_quantity,
            "bar_weight_kg": balance.bar_weight_kg, "weight_quantity": balance.weight_quantity,
            "inbound_count": balance.inbound_count, "latest_inbound_time": balance.latest_inbound_time,
        })
    # 前三项相同时保留普通材料优先，并为各来源补足稳定顺序，避免跨页重复或遗漏。
    rows.sort(key=lambda row: (
        str(row["latest_inbound_time"] or ""), str(row["raw_material_id"]), str(row["zone_id"]),
        row["measurement_kind"] == "OTHER", row.get("_balance_id", row["unit__unit_name"]),
    ), reverse=True)
    return count, rows[start:end]


def public_pipe_summary(material):
    balances = PublicStockBalance.objects.filter(stock_kind="RAW_PIPE", raw_material=material)
    totals = balances.aggregate(
        available=Sum("quantity", filter=Q(quality="AVAILABLE")),
        meters=Sum("meter_quantity", filter=Q(quality="AVAILABLE")),
        weights=Sum("weight_quantity", filter=Q(quality="AVAILABLE")),
        missing_weights=Count("pk", filter=Q(quality="AVAILABLE", quantity__gt=0, weight_quantity__isnull=True)),
        defective=Sum("quantity", filter=Q(quality="DEFECTIVE")),
    )
    old = MaterialStockMovement.objects.filter(balance__raw_material=material, balance__measurement_kind="PIPE")
    current = PublicStockMovement.objects.filter(balance__in=balances).exclude(source_type="PUBLIC_STOCK_OPENING")
    quantities = []
    for query in (old, current):
        quantities.append(query.aggregate(inbound=Sum("quantity", filter=Q(direction="IN")),
                                          issued=Sum("quantity", filter=Q(direction="OUT"))))
    return {
        "stock_item_id": str(material.pk), "material_number": material.semi_finished_number or "",
        "material_name": material.material_name, "category": material.category.category_name,
        "specification": material.specification,
        "color": material.color.color_name if material.color_id else material.color_snapshot,
        "unit": material.unit.unit_name, "stock_kind": "RAW", "measurement_kind": "PIPE",
        "current_quantity": str(totals["available"] or 0), "available_quantity": str(totals["available"] or 0),
        "meter_quantity": str(totals["meters"] or 0), "defective_quantity": str(totals["defective"] or 0),
        "weight_quantity": None if totals["missing_weights"] else str(totals["weights"] or 0),
        "available_weight_quantity": None if totals["missing_weights"] else str(totals["weights"] or 0),
        "cumulative_inbound_quantity": str(sum((row["inbound"] or Decimal("0") for row in quantities), Decimal("0"))),
        "cumulative_issued_quantity": str(sum((row["issued"] or Decimal("0") for row in quantities), Decimal("0"))),
        "zones": [{
            "zone_id": str(row.zone_id), "balance_id": str(row.pk),
            "warehouse_number": row.zone.warehouse.warehouse_number,
            "warehouse_name": row.zone.warehouse.warehouse_name, "zone_name": row.zone.zone_name,
            "quality": row.quality, "quantity": str(row.quantity), "inbound_line_id": None,
            "raw_bar_length_m": str(row.raw_bar_length_m), "meter_quantity": str(row.meter_quantity),
            "bar_weight_kg": str(row.bar_weight_kg) if row.bar_weight_kg is not None else None,
            "weight_quantity": str(row.weight_quantity) if row.weight_quantity is not None else None,
        } for row in balances.select_related("zone__warehouse").order_by(
            "zone__warehouse__warehouse_number", "zone__zone_name", "raw_bar_length_m", "id")],
    }


def _semi_snapshot(balance):
    return validate_public_identity({
        "stock_kind": balance.stock_kind, "identity_key": balance.identity_key,
        "identity_snapshot": balance.identity_snapshot, "raw_material_id": None,
        "raw_bar_length_m": None, "unit_id": str(balance.unit_id),
    })["identity_snapshot"]


def public_semi_inventory_page(*, page, page_size, keyword="", section_title="", processing_status="", warehouse_id="", zone_id="", location_id="", legacy=False, bom_section=""):
    # 与原材料列表一致，仍有实际重量的零参考数余额也可查。
    balances = PublicStockBalance.objects.filter(
        stock_kind__in=["CATALOG_SEMI"] if legacy else ["SEMI", "CATALOG_SEMI"], quality="AVAILABLE",
    ).filter(Q(quantity__gt=0) | Q(weight_quantity__gt=0)).select_related("unit", "zone__warehouse")
    if keyword:
        balances = balances.filter(Q(identity_snapshot__part_name__icontains=keyword)
            | Q(identity_snapshot__category__icontains=keyword) | Q(identity_snapshot__material__icontains=keyword)
            | Q(identity_snapshot__specification__icontains=keyword) | Q(identity_snapshot__color__icontains=keyword)
            | Q(identity_snapshot__tube_shape__icontains=keyword) | Q(identity_snapshot__tube_diameter__icontains=keyword)
            | Q(identity_snapshot__material_selection_snapshot__display_name__icontains=keyword))
    if bom_section:
        section_rows = Q(identity_snapshot__semi_kind__in=SEMI_SECTIONS[bom_section][1])
        if bom_section in LEGACY_FABRIC_CRAFT_CODES:
            section_rows |= Q(identity_snapshot__semi_kind="CUTTING",
                              identity_snapshot__completed_craft__code__in=LEGACY_FABRIC_CRAFT_CODES[bom_section])
        balances = balances.filter(section_rows)
    if section_title:
        section_kinds = {"型材明细": ['PIPE'], "管材": ['PIPE'], "裁剪明细": ['CUTTING', 'CUT_PIECE', 'SEWN_PART'], "五金件": ['HARDWARE']}
        balances = balances.filter(Q(identity_snapshot__category=section_title)
            | Q(identity_snapshot__semi_kind__in=section_kinds.get(section_title, [])))
    if processing_status:
        balances = balances.filter(identity_snapshot__completed_craft__code=processing_status)
    if warehouse_id:
        balances = balances.filter(zone__warehouse_id=warehouse_id)
    if zone_id:
        balances = balances.filter(zone_id=zone_id)
    if location_id:
        balances = balances.none()
    count = balances.count()
    selected = list(balances.annotate(
        inbound_count=Count("movements__source_id", distinct=True,
            filter=Q(movements__direction="IN") & ~Q(movements__source_type="PUBLIC_STOCK_OPENING")),
        latest_inbound_time=Max("movements__occurred_at", filter=Q(movements__direction="IN")),
    ).order_by("-updated_at", "id")[(page - 1) * page_size:page * page_size])
    snapshots = {row.pk: _semi_snapshot(row) for row in selected}
    craft_ids = {snapshot["completed_craft"]["id"] for snapshot in snapshots.values()}
    crafts = {str(craft.pk): craft.name for craft in Craft.objects.filter(pk__in=craft_ids)}
    rows = []
    for row in selected:
        snapshot = snapshots[row.pk]
        semi_kind = snapshot["semi_kind"]
        specification = snapshot.get("specification", "")
        craft_code = snapshot["completed_craft"]["code"]
        processing_status_label = TUBE_PROCESSING_LABELS.get(
            craft_code, crafts.get(snapshot["completed_craft"]["id"], craft_code))
        if semi_kind == "CUT_PIECE" and craft_code == "SCREEN_PRINTING":
            processing_status_label = "已丝印"
        if semi_kind == "PIPE":
            specification = (f'{snapshot["tube_shape"]} {snapshot["tube_diameter"]} × {snapshot["tube_thickness"]}mm'
                             f' · 切割 {snapshot["cutting_length_mm"]}mm')
        rows.append({
            "inventory_key": f"SEMI|{row.pk}", "stock_kind": "SEMI", "stock_mode": "PUBLIC_V2", "stock_item_id": str(row.material_catalog_id) if row.material_catalog_id else "",
            **({"_sort_updated_at": row.updated_at, "_sort_id": str(row.pk)} if legacy else {}),
            **({"material_catalog_id": str(row.material_catalog_id), "material_selection_snapshot": snapshot["material_selection_snapshot"]} if row.material_catalog_id else {}),
            "identity_key": row.identity_key, "identity_snapshot": snapshot,
            **({"inventory_attributes": semi_inventory_attributes(snapshot)} if bom_section else {}),
            "section_type": {"PIPE": "PROFILE", "CUTTING": "FABRIC", "CUT_PIECE": "FABRIC", "SEWN_PART": "FABRIC", "HARDWARE": "ACCESSORY"}[semi_kind],
            "section_title": {"PIPE": "型材明细", "CUTTING": "裁剪明细", "CUT_PIECE": "裁剪明细", "SEWN_PART": "裁剪明细", "HARDWARE": "五金件"}[semi_kind],
            "category": snapshot["category"], "material_number": "", "material": snapshot["material"],
            "part_name": snapshot["part_name"], "specification": specification, "color": snapshot["color"],
            "completed_craft_code": craft_code, "processing_status": craft_code,
            "processing_status_label": processing_status_label,
            "tube_thickness": snapshot.get("tube_thickness") if semi_kind == "PIPE" else None,
            "cutting_length_mm": snapshot.get("cutting_length_mm") if semi_kind == "PIPE" else None,
            "completed_craft_name": crafts.get(snapshot["completed_craft"]["id"], snapshot["completed_craft"]["code"]),
            "completed_craft": crafts.get(snapshot["completed_craft"]["id"], snapshot["completed_craft"]["code"]),
            "pieces_per_set": snapshot.get("pieces_per_set"), "raw_material": "", "unit": snapshot["unit_name"],
            "inventory_quantity": row.quantity, "raw_bar_length_m": None, "meter_quantity": None,
            "warehouse_id": row.zone.warehouse_id, "warehouse_number": row.zone.warehouse.warehouse_number,
            "warehouse_name": row.zone.warehouse.warehouse_name, "zone_id": row.zone_id, "zone_name": row.zone.zone_name,
            "location_id": None, "location_number": None, "inbound_count": row.inbound_count,
            "latest_inbound_date": row.latest_inbound_time.date() if row.latest_inbound_time else None,
            "latest_inbound_time": row.latest_inbound_time,
            "production_task_number": "", "product_name": "",
        })
    return {"count": count, "next": None, "previous": None, "results": rows}
