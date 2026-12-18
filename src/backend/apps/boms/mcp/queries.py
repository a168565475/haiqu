"""只查 ERP 允许导入的任务与有效原料候选，排除单价和客户资料。"""
import re

from django.db.models import F, Prefetch, Q
from rest_framework.exceptions import NotFound, ValidationError

from apps.access_control import module_policy
from apps.material_catalog.models import MaterialAllowedUnit, MaterialAttributeValue
from apps.material_catalog.selectors import archived_replacements, catalog_detail, catalog_list, is_archived_name
from ..catalog_selection import SECTION_CATEGORIES
from ..import_plan.selectors import importable_tasks
from ..selectors import accessible_boms
from .attribute_tools import aliases_for_search
from .catalog_choices import name_stem, rank_candidates, similar_name
from .confirmed_choices import fastener_family, review_history, source_specification
from .duplicate_names import duplicate_key
from .identity import require_access
from .knowledge import alias_hints
from .material_aliases import confirmed_history
from .specifications import compare_catalog_attributes, parse_specification


SECTION_TITLES = {key: title for title, key in SECTION_CATEGORIES.items()}


def get_task_context(request, args):
    text = args["task_number"].strip()
    numbers = {text}
    match = re.fullmatch(r"HT-?([0-9]+(?:-[0-9]+)*)", text, re.I)
    if match:
        numbers = {"HT" + match[1], "HT-" + match[1]}
    matches = list(importable_tasks(request).filter(task_number__in=numbers)[:2])
    if not matches:
        raise NotFound("未找到有导入权限的完整任务单号。")
    if len(matches) > 1:
        raise ValidationError("该单号有不同写法的多张任务，请在 ERP 中核对。")
    task = matches[0]
    latest = {}
    if module_policy.has_permission(request, "boms.view_bom"):
        versions = accessible_boms(request, permission="boms.view_bom").filter(production_task=task)
        for bom in versions.order_by("product_line_id", "-version_number").values(
                "product_line_id", "bom_number", "version_number", "status"):
            latest.setdefault(bom.pop("product_line_id"), bom)
    products = [{
        "id": str(p.pk), "line_number": p.line_number, "product_name": p.product_name_snapshot,
        "latest_bom": latest.get(p.pk),
        "product_number": p.product_number_snapshot, "specification": p.specification_snapshot,
        "product_catalog_id": str(p.product_catalog_id) if p.product_catalog_id else None,
        "material": p.material_snapshot, "variant": p.color_name_snapshot, "customer_color": p.customer_color_snapshot,
        "color_code": p.color_code_snapshot, "quantity": p.quantity, "unit": p.unit_name,
        "sales_order_delivery_batch_line_id": str(p.sales_order_delivery_batch_line_id or ""),
    } for p in task.products.select_related("unit").order_by("line_number")]
    batches = [{"id": str(b.pk), "line_number": b.line_number, "quantity": str(b.quantity),
                "note": b.note, "delivery_date": b.delivery_date.isoformat()} for b in task.delivery_batches.all()]
    result = {"production_task_id": str(task.pk), "task": task.task_number, "status": task.status,
              "sales_order_delivery_batch_id": str(task.sales_order_delivery_batch_id or ""),
              "products": products, "delivery_batches": batches}
    if args.get("workbook_id") and len(products) > 1:
        from .color_plan import color_suggestion
        result["color_suggestion"] = color_suggestion(request, task, args["workbook_id"])
    return result


def search_catalog(request, args):
    require_access(request, "material_catalog.view_materialcatalog")
    return catalog_suggestions(request, args)


def _nearby_ids(request, category, query):
    """一批原格共用当前请求的有效品名。跨区只作冲突提示，不返回越区档案。"""
    stem = name_stem(query)
    local, other = set(), set()
    if len(stem) < 2:
        return local, other
    if not hasattr(request, "_bom_search_names"):
        request._bom_search_names = [
            (pk, key, name_stem(name), duplicate_key(name, key), fastener_family(name))
            for pk, key, name in catalog_list().order_by().values_list("pk", "category_key", "name")
        ]
    target, family = duplicate_key(query, category), fastener_family(query)
    for pk, key, name, normalized, near in request._bom_search_names:
        if similar_name(stem, name) or target == normalized or (category == "HARDWARE" and family == near):
            (local if key == category else other).add(pk)
    return local, other


def catalog_suggestions(request, args, *, archived_catalog_id=None):
    """由已核对目录权限的 MCP 或 ERP 编辑页调用。"""
    requested = args.get("category", "")
    category = SECTION_CATEGORIES.get(requested, requested)
    query = args["text"].strip()
    if not query:
        raise ValidationError("请输入品名、规格、颜色或色号。")
    unit = args.get("unit", "").strip()
    if "unit" in args and not unit:
        raise ValidationError("单位不能只包含空白。")
    specification = args.get("specification", "").strip()
    if "specification" in args and not specification:
        raise ValidationError("规格不能只包含空白。")
    parsed = parse_specification(query) if not specification else None
    by_size = bool(parsed and len(parsed["dimensions"]) >= 2)
    if by_size:
        specification = query
    values = MaterialAttributeValue.objects.filter(
        scope="BASE", archived_at__isnull=True,
    ).filter(Q(product_color_id=None) | Q(product_color__status="ACTIVE", product_color__archived_at__isnull=True))
    matching = values.filter(Q(value__icontains=query) | Q(product_color__color_name__icontains=query) |
                             Q(color_code__icontains=query) | Q(product_color__color_code__icontains=query))
    catalogs = catalog_list(category=category)
    names = catalog_list(category=category, query=query)
    replacements = set(archived_replacements(
        query, category, archived_catalog_id=archived_catalog_id,
    ).values_list("pk", flat=True))
    literal = catalogs.filter(Q(pk__in=names.values("pk")) | Q(pk__in=matching.values("catalog_id")))
    literal_ids = replacements | set(literal.values_list("pk", flat=True))
    searched_ids = set(catalogs.values_list("pk", flat=True)) if by_size else literal_ids
    outside = set()
    if category and not by_size and specification and unit:
        nearby, outside = _nearby_ids(request, category, query)
        searched_ids = searched_ids | nearby
    manual, evidence = {}, {}
    aliases, usage = confirmed_history(request, query, searched_ids | outside, manual=manual, evidence=evidence,
                                       specification=specification, unit=unit, category=category)
    if not by_size:
        catalogs = catalogs.filter(Q(pk__in=searched_ids) | Q(pk__in=aliases) | Q(pk__in=manual))
    units = MaterialAllowedUnit.objects.filter(
        Q(unit__catalog_owner__isnull=True) | Q(unit__catalog_owner_id=F("catalog_id")),
        scope="BASE", archived_at__isnull=True, unit__status="ACTIVE", unit__archived_at__isnull=True,
    )
    # 在数据库匹配所有候选，按批预取属性，不受网页的第一页或每页上限影响。
    catalogs = catalogs.prefetch_related(
        Prefetch("attribute_values", queryset=values.select_related("product_color"), to_attr="import_values"),
        Prefetch("allowed_units", queryset=units.select_related("unit"), to_attr="import_units"),
    )
    specification = source_specification(specification, category)
    spellings = aliases_for_search(specification) if specification else {}
    results = []
    for item in catalogs.iterator(chunk_size=100):
        detail = catalog_detail(item, values=item.import_values, units=item.import_units)
        candidate = {k: detail[k] for k in ("id", "name", "category_key", "template_key", "updated_at", "values", "units")}
        candidate["category"] = SECTION_TITLES[item.category_key]
        if item.pk in replacements:
            candidate["archived_replacement"] = True
        candidate["confirmed_alias"] = candidate["id"] in aliases
        candidate["confirmed_bom_count"] = usage.get(candidate["id"], 0)
        if specification:
            comparison = compare_catalog_attributes(specification, candidate, spellings.get(candidate["id"]))
            if by_size and not comparison["options"] and item.pk not in literal_ids and not candidate["confirmed_alias"]:
                continue
            candidate["spec_match"] = comparison
        results.append(candidate)
    cross_conflict = any(usage.get(str(pk)) for pk in outside)
    # 旧名只提供人工候选。原格与历史再吻合，也不能通过二次历史排序恢复自动选档。
    archived = bool(replacements) or archived_catalog_id is not None or is_archived_name(query, category)
    choice = rank_candidates(results, query=query, category=category, unit=unit, by_size=by_size,
                             aliases=aliases, manual=manual, cross_conflict=cross_conflict, archived=archived)
    if not archived and category and specification and unit and not by_size:
        choice = review_history(results, query, category, unit, evidence, manual, choice, cross_conflict=cross_conflict)
    return {"count": len(results), "items": results, "alias_hints": alias_hints(category, query), **choice}
