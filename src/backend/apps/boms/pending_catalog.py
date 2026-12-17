"""草稿集中选档。仅查询有权编辑的单据，回填沿用现有草稿预检和保存。"""
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control import module_policy
from .catalog_selection import SECTION_CATEGORIES, required_fields
from .mcp.queries import catalog_suggestions
from .mcp.specifications import display_specification, unit_key
from .models import BomLine, BomStatus


def _selection(item, unit):
    """只预填唯一匹配的现有属性和单位。需要补齐的信息交给原选料面板。"""
    match = item.get("spec_match", {})
    options = match.get("options", [])
    units = [u for u in item["units"] if u.get("selectable", True)
             and unit_key(u["unit_name"], item["category"]) == unit_key(unit, item["category"])]
    if len(options) != 1 or len(units) != 1 or match["status"] not in {"exact", "equivalent"}:
        return None
    attrs = options[0]
    try:
        required = required_fields(item["template_key"], attrs, category=item["category_key"], require_tube_length=False)
    except ValidationError:
        return None
    if any(not attrs.get(key) for key in required):
        return None
    return {"catalog_version": item["updated_at"], "unit_id": units[0]["unit_id"], "attributes": attrs,
            "scope": "BASE", "processing_state": "RAW"}


def pending_catalog(request, bom):
    if not all(module_policy.has_permission(request, code) for code in
               ("boms.view_bom", "material_catalog.view_materialcatalog")):
        raise PermissionDenied("需要查看 BOM 和原料目录的权限。")
    if bom.status != BomStatus.PENDING_CONFIRMATION:
        raise ValidationError("只可对待确认的 BOM 草稿选档。")
    lines = BomLine.objects.filter(
        section__bom=bom, material_catalog_id__isnull=True, component_kind="",
        raw_values__import_plan__pending_new=True, section__title__in=SECTION_CATEGORIES,
    ).exclude(section__title="裁剪明细").select_related("section").order_by("section__line_number", "line_number")
    cache, items = {}, []
    for line in lines:
        plan = line.raw_values["import_plan"]
        source = plan.get("source_catalog", {})
        name = source.get("name") or line.part_name
        spec = source.get("specification") or plan.get("specification") or line.specification
        unit = source.get("unit") or plan.get("unit") or line.unit
        section = line.section.title
        key = name, section, spec, unit
        if key not in cache:
            query = {"text": name, "category": section, "unit": unit, "specification": spec}
            result = catalog_suggestions(request, {k: v for k, v in query.items() if v.strip()}) if name.strip() else None
            matches = result["items"][:3] if result else []
            candidates = [{
                "id": row["id"], "name": row["name"], "category": row["category"],
                "specification": display_specification(row), "confirmed_bom_count": row["confirmed_bom_count"],
                "selection": _selection(row, unit),
            } for row in matches]
            reason = result["reason"] if result and result["decision"] != "auto" else "请核实原表后选定"
            cache[key] = reason, candidates
        reason, candidates = cache[key]
        if not source.get("verified"):
            reason = "缺少完整原格依据，请对照原件核实"
        elif source["category"] != section:
            reason = "原表分区与当前分区不一致，请先核对分区"
        items.append({
            "line_id": str(line.pk), "section": section, "sheet": plan.get("sheet", ""),
            "cell": plan.get("cell", ""), "source_name": name, "source_specification": spec,
            "source_text": source.get("source_text") or plan.get("source_text", ""), "unit": unit,
            "reason": reason, "candidates": candidates,
        })
    return {"items": items}
