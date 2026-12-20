from .models import BomLine, BomSectionType, BomStatus
from .pipe_allowance_defaults import line_pipe_identity, saved_bar_count


def _bar_totals(lines):
    totals = {}
    for field in ("base_bars", "allowance_bars", "total_bars"):
        values = [line[field] for line in lines]
        totals[field] = None if None in values else sum(values)
    return {**totals, "known_total_bars": sum(line["total_bars"] for line in lines if line["total_bars"] is not None),
            "pending_lines": sum(line["total_bars"] is None for line in lines)}


def _pipe_description(line):
    selection = line.material_selection_snapshot
    attrs = selection.get("attributes", {})
    raw = line.raw_values
    size = attrs.get("section_size") or raw.get("tube_diameter")
    wall = attrs.get("thickness") or raw.get("tube_thickness")
    dimensions = f"{size}×{wall} mm" if size and wall else line.specification
    parts = (attrs.get("material") or line.material, attrs.get("shape") or raw.get("tube_shape"), dimensions,
             attrs.get("color") or selection.get("color_name"), selection.get("color_card"), selection.get("color_code"),
             line.hardness)
    return " ".join(str(value) for value in parts if value and value not in ("/", "—", "-"))


def _bom_subtotals(lines):
    by_bom = {}
    for row in lines:
        by_bom.setdefault(row["bom_number"], []).append(row)
    return [{"bom_number": number, "color": rows[0]["color"],
             "part_names": list(dict.fromkeys(row["part_name"] for row in rows)), **_bar_totals(rows)}
            for number, rows in by_bom.items()]


def task_pipe_preview(task):
    current = task.boms.filter(archived_at__isnull=True).order_by(
        "product_line_id", "-version_number", "-created_at", "-id",
    ).distinct("product_line_id").select_related("product_line").only(
        "production_task_id", "bom_number", "status", "product_color_name_snapshot", "product_information_confirmed_at",
        "product_line__color_name_snapshot", "product_line__customer_color_snapshot",
    )
    boms = {bom.pk: bom for bom in current}
    lines = (BomLine.objects.filter(section__bom_id__in=boms, section__section_type=BomSectionType.PROFILE)
             .select_related("section").only("section__bom_id", "part_name", "material", "specification", "hardness",
                 "raw_values", "material_catalog_id", "material_selection_snapshot", "length_value", "raw_bar_length_m",
                 "suggested_bar_count").order_by("section__bom__product_line__line_number", "section__line_number", "line_number"))
    groups = {}
    for line in lines:
        selected = line.material_selection_snapshot
        if not line.purchase_required or selected.get("processing_state") == "PROCESSED" or selected.get("scope") == "SPRAY":
            continue
        identity = line_pipe_identity(line)
        # 未选定同一种原管的行分开显示，即使两个部位同名也不能合并。
        key = identity or ("line", line.pk)
        if key not in groups:
            length = line.raw_values.get("source_raw_bar_length_m") or line.raw_bar_length_m
            groups[key] = {"id": str(line.pk), "specification": _pipe_description(line), "length_m": str(length) if length else "",
                           "identity_pending": identity is None, "lines": []}
        bom = boms[line.section.bom_id]
        color = bom.product_color_name_snapshot
        if not color and not bom.product_information_confirmed_at:
            color = bom.product_line.color_name_snapshot or bom.product_line.customer_color_snapshot
        pending = (line.raw_values.get("task_pipe_allowance") or {}).get("pending")
        groups[key]["lines"].append({
            "color": color, "bom_number": bom.bom_number, "part_name": line.part_name,
            "base_bars": saved_bar_count(line.raw_values.get("base_purchase_bar_count")),
            "allowance_bars": None if pending else saved_bar_count(line.raw_values.get("purchase_allowance_bar_count"), signed=True),
            "total_bars": None if pending else line.suggested_bar_count,
        })
    all_rows = []
    for group in groups.values():
        rows = group.pop("lines")
        all_rows.extend(rows)
        group.update(_bar_totals(rows), boms=_bom_subtotals(rows))
    verified = sum(bom.status == BomStatus.VERIFIED for bom in boms.values())
    return {
        "task_number": task.task_number, "product_count": task.products.count(),
        "verified_count": verified, "draft_count": len(boms) - verified, "groups": list(groups.values()),
        "totals": _bar_totals(all_rows),
    }
