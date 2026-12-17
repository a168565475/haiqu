"""BOM 只展示可追溯的 AI 来源。未选档的原格提示不计入实际使用。"""
from collections import defaultdict

from django.db.models import Q
from apps.material_catalog.models import AiCatalogOrigin
from .models import BomLine, BomStatus


def matches(origin, snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("catalog_id") != str(origin.catalog_id):
        return False
    if origin.kind == "CATALOG":
        return True
    if origin.field_key == "color" and any(snapshot.get(k) for k in ("product_color_id", "color_card", "color_code")):
        return False
    attrs = snapshot.get("attributes") or {}
    return (snapshot.get("scope", "BASE") == "BASE"
            and attrs.get(origin.field_key) == origin.value
            and (not origin.parent_value or attrs.get("shape") == origin.parent_value))


def label(origin):
    if origin.kind == "CATALOG":
        return "品名 · " + origin.name
    value = " / ".join(filter(None, (origin.parent_value, origin.value)))
    return "属性 · " + origin.name + " · " + value


def mark_lines(lines, task_number):
    """每份详情至多查一次。其他单据的来源单号和人员不返回给当前员工。"""
    catalog_ids = {line.material_catalog_id for line in lines if line.material_catalog_id}
    lookup = Q(catalog_id__in=catalog_ids)
    # 只有未选档的待核物料才按本单原格找提示。空的目录集合不会触发查询。
    if any(not line.material_catalog_id and not line.component_kind
           and ((line.raw_values or {}).get("import_plan") or {}).get("pending_new") for line in lines):
        lookup |= Q(task_number=task_number)
    indexed, original = defaultdict(list), defaultdict(list)
    for origin in AiCatalogOrigin.objects.filter(lookup):
        indexed[origin.catalog_id].append(origin)
        if origin.task_number == task_number:
            original[origin.source_sha256, origin.sheet, origin.name_cell].append(origin)
    for line in lines:
        line.ai_created = []
        if line.material_catalog_id:
            for origin in indexed[line.material_catalog_id]:
                if origin.created_at <= line.updated_at and matches(origin, line.material_selection_snapshot):
                    line.ai_created.append(label(origin))
        elif not line.component_kind:
            plan = (line.raw_values or {}).get("import_plan") or {}
            source = plan.get("source_catalog") or {}
            if plan.get("pending_new"):
                key = source.get("workbook_sha256"), source.get("sheet"), source.get("cell")
                line.ai_created = ["本格新建待选 · " + label(o) for o in original[key]]


def usage_report():
    """按档案和真实选项单独统计当前仍保留的 BOM。草稿使用不能算作确认使用。"""
    origins = list(AiCatalogOrigin.objects.order_by("created_at", "pk"))
    index = defaultdict(list)
    for origin in origins:
        index[origin.catalog_id].append(origin)
    counts = defaultdict(set)
    lines = BomLine.objects.filter(
        material_catalog_id__in=index.keys(), section__bom__archived_at=None,
    ).order_by().values_list("material_catalog_id", "material_selection_snapshot", "updated_at",
                            "section__bom_id", "section__bom__status", "section__bom__confirmed_at",
                            "section__bom__confirmed_by_employee_id")
    for catalog_id, snapshot, changed, bom_id, status, confirmed, actor in lines.iterator():
        for origin in index[catalog_id]:
            if changed < origin.created_at or not matches(origin, snapshot):
                continue
            verified = status == BomStatus.VERIFIED and confirmed and actor
            counts[origin.id, "confirmed" if verified else "draft"].add(bom_id)
    for origin in origins:
        draft = len(counts[origin.id, "draft"])
        confirmed = len(counts[origin.id, "confirmed"])
        yield {"时间": origin.created_at.isoformat(), "类型": origin.get_kind_display(), "分区": origin.category_key,
               "品名": origin.name, "属性": origin.field_key, "选项": origin.value, "父选项": origin.parent_value,
               "目录ID": str(origin.catalog_id), "选项ID": str(origin.option_id or ""),
               "来源": origin.get_source_kind_display(), "任务单": origin.task_number, "表名": origin.sheet,
               "格址": origin.cell, "草稿份数": draft, "已确认份数": confirmed,
               "使用情况": "已确认使用" if confirmed else ("仅草稿使用" if draft else "未使用")}
