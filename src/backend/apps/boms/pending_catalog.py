"""草稿集中选档。仅查询有权编辑的单据，回填沿用现有草稿预检和保存。"""
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control import module_policy
from .catalog_selection import SECTION_CATEGORIES, required_fields
from .component_catalog import SOURCE_ATTRIBUTE_FIELDS, is_component_catalog_reference
from .mcp.queries import SECTION_TITLES, catalog_suggestions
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


def _archived_selection(item, line):
    """仅为经办人预填可完整沿用的属性。保留档案不能直接替换旧引用或丢掉原行限定。"""
    snapshot = line.material_selection_snapshot
    attrs = snapshot.get("attributes", {})
    options = {(v["field_key"], v["value"]) for v in item["values"] if v.get("selectable", True)}
    if not attrs.items() <= options or snapshot.get("product_color_id"):
        return None
    if item["category_key"] == "FABRIC_SEMI":
        # 部位/裁片只引用品名，单位来自原行，不能把它当成原料投入或已完成的工艺。
        if (not line.component_kind or not is_component_catalog_reference(snapshot)
                or attrs.keys() & SOURCE_ATTRIBUTE_FIELDS or snapshot["unit_name"] != line.unit):
            return None
        return {"catalog_version": item["updated_at"], "unit_id": snapshot["unit_id"],
                "scope": "BASE", "processing_state": "PROCESSED", "attributes": attrs}
    selection = _selection(item, line.unit)
    if not selection or not selection["attributes"].items() <= attrs.items():
        return None
    return {**selection, "attributes": attrs}


def pending_catalog(request, bom):
    if not all(module_policy.has_permission(request, code) for code in
               ("boms.view_bom", "material_catalog.view_materialcatalog")):
        raise PermissionDenied("需要查看 BOM 和原料目录的权限。")
    if bom.status != BomStatus.PENDING_CONFIRMATION:
        raise ValidationError("只可对待确认的 BOM 草稿选档。")
    pending_import = Q(material_catalog_id__isnull=True, component_kind="",
                       raw_values__import_plan__pending_new=True, section__title__in=SECTION_CATEGORIES)
    lines = BomLine.objects.filter(
        Q(material_catalog__archived_at__isnull=False) | (pending_import & ~Q(section__title="裁剪明细")),
        section__bom=bom,
    ).select_related("section", "material_catalog").order_by("section__line_number", "line_number")
    cache, items = {}, []
    for line in lines:
        plan = (line.raw_values or {}).get("import_plan") or {}
        source = plan.get("source_catalog") or {}
        archived_id = line.material_catalog_id
        if archived_id:
            # 复制后保留旧 FK 以便追溯。即使没有导入原格，或原格与历史选档不同，也以原行作参考。
            name, spec, unit = line.part_name, line.specification, line.unit
            source_text = " ".join(filter(None, (name, spec, unit)))
            section = SECTION_TITLES[line.material_catalog.category_key]
        else:
            name = source.get("name") or line.part_name
            spec = source.get("specification") or plan.get("specification") or line.specification
            unit = source.get("unit") or plan.get("unit") or line.unit
            source_text = source.get("source_text") or plan.get("source_text", "")
            section = line.section.title
        key = name, section, spec, unit, archived_id
        if key not in cache:
            query = {"text": name, "category": section, "unit": unit, "specification": spec}
            result = catalog_suggestions(request, {k: v for k, v in query.items() if v.strip()},
                                         archived_catalog_id=archived_id) if name.strip() else None
            matches = result["items"][:3] if result else []
            reason = result["reason"] if result and result["decision"] != "auto" else "请核实原表后选定"
            cache[key] = reason, matches
        reason, matches = cache[key]
        candidates = [{
            "id": row["id"], "name": row["name"], "category": row["category"],
            "specification": display_specification(row), "confirmed_bom_count": row["confirmed_bom_count"],
            "selection": _archived_selection(row, line) if archived_id else _selection(row, unit),
        } for row in matches]
        if archived_id:
            reason = "档案已归档，请重新选档"
        elif not source.get("verified"):
            reason = "缺少完整原格依据，请对照原件核实"
        elif source["category"] != section:
            reason = "原表分区与当前分区不一致，请先核对分区"
        items.append({
            "line_id": str(line.pk), "section": section, "sheet": plan.get("sheet", ""),
            "cell": plan.get("cell", ""), "source_name": name, "source_specification": spec,
            "source_text": source_text, "unit": unit,
            "reason": reason, "candidates": candidates,
        })
    return {"items": items}
