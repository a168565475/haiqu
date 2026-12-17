"""员工在 WorkBuddy 核对的分款方案。取证、分区、采购均沿用现有 ERP 口径。"""
from collections import defaultdict
from decimal import Decimal, localcontext
from types import SimpleNamespace

from django.core.cache import caches
from rest_framework.exceptions import ValidationError

from apps.access_control import module_policy
from apps.core.api.exceptions import Conflict
from apps.production_tasks.models import ProductionTaskProduct
from ..import_plan.draft_lines import make_line
from ..import_plan.drafts import VERSION_CONFLICT, digest
from ..import_plan.quantities import text
from ..import_quantity_policy import carton, unit_only
from ..material_flow_calculations import packaging_quantity
from ..models import BomSection, BomSectionType
from ..workbook_color_plan import _choose, plan_for_page, sheet_context
from ..workbook_import import BomWorkbookError, parse_bom_grid
from ..workbook_sections import workbook_catalog_categories
from .state import TTL, retrieve
from .workbooks import _ManifestGrid


def color_suggestion(request, task, workbook_id):
    """同网页只自动匹配明确的可见分区；不确定时交经办人补充逐行范围。"""
    book = retrieve(request.employee, "workbook", workbook_id)
    products = list(task.products.order_by("line_number"))
    if len(products) < 2:
        return {"required": False}
    visible = {s["name"]: s for s in book["sheets"] if s["state"] == "visible"}
    try:
        contexts = (sheet_context(_ManifestGrid(sheet, book["date1904"]), name)
                    for name, sheet in visible.items())
        chosen = _choose(contexts, task.task_number, multiple_products=True)
        if not chosen:
            raise BomWorkbookError("没有可自动配对的分色区，请逐行核对共用范围、款色和件数。")
        name, header = chosen
        allowed = module_policy.has_permission(request, "material_catalog.view_materialcatalog")
        plan = parse_bom_grid(_ManifestGrid(visible[name], book["date1904"]), book["name"], sheet_name=name,
                              catalog_categories=workbook_catalog_categories() if allowed else {})
        summary, _ = plan_for_page(plan, products, header)
    except BomWorkbookError as exc:
        return {"required": True, "review": str(exc)}
    except (ValueError, OverflowError):
        return {"required": True, "review": "分区或数量无法识别。请读原格并与经办人核对各款用量和共用范围。"}
    blocks = summary["blocks"]
    for block in blocks:
        block["rows"] = sorted({line["row"] for line in block.pop("lines")})
    return {"required": True, "sheet": name, "blocks": blocks, "warnings": summary["warnings"],
            "common_rows": sorted({line["row"] for line in summary["common"]})}


def task_variants(params):
    """以 ERP 实际款数为准。分开提交单款也要提示本次未包括哪些款。"""
    selected = {p["id"] for p in params["extraction"]["products"]}
    products = ProductionTaskProduct.objects.filter(production_task_id=params["production_task_id"])
    return [{"id": str(p.pk), "line_number": p.line_number, "name": p.product_name_snapshot,
             "variant": p.color_name_snapshot, "color_code": p.color_code_snapshot,
             "color_card": p.color_card_snapshot, "quantity": p.quantity, "included": str(p.pk) in selected}
            for p in products.order_by("line_number")]


def _unit_purchases(lines, rows, quantities):
    """五金、塑料和包材只在预览中汇总。按采购端逐款用量、实装箱数或单重计算。"""
    from apps.procurement.services import _source_quantity

    grouped = defaultdict(list)
    for line in lines:
        index = line["source_index"]
        if line["purchase_required"] and unit_only(rows[index]):
            grouped[index].append(line)
    for index, uses in grouped.items():
        if len(uses) < 2:
            continue
        row = rows[index]
        section = BomSection(title=row["category"], section_type=BomSectionType.ACCESSORY)
        amounts = {}
        for usage in uses:
            pid = usage["product_id"]
            line = make_line(row, usage, section, 1, {}, quantities[pid])
            if usage.get("units_per_box"):
                line.material_selection_snapshot = {"template_key": "CARTON"}
            value, _, _, unit, _ = _source_quantity(line, SimpleNamespace(order_quantity=quantities[pid]))
            amounts[pid] = value
        total = None if None in amounts.values() else sum(amounts.values())
        yield {"name": row["name"], "sheet": row["sheet"], "cell": row["cell"], "unit": unit,
               "source_indices": [index], "product_quantities": {u["product_id"]: u["order_quantity"] for u in uses},
               "purchase_total": text(total), "by_product": {key: text(v) for key, v in amounts.items()},
               "basis": "按各款实装箱数相加" if uses[0].get("units_per_box") else "按各款单耗计算后相加",
               "review": "请核对单耗、每箱件数或五金单重。" if total is None else ""}


def _display_usage(usage, row):
    """对话另列本款用量，不回填只录单耗三类的 BOM 总耗。"""
    if not unit_only(row):
        return usage["net_total"], usage["unit"]
    if size := usage.get("units_per_box"):
        return str(packaging_quantity(units_per_box=size, order_quantity=usage["order_quantity"])), "箱"
    if row["category"] == "包材类" and carton(row["name"]):
        return None, "箱"
    with localcontext() as context:
        context.prec = 64
        rate = usage["per_unit"]
        return (text(Decimal(rate) * usage["order_quantity"]) if rate else None), usage["unit"]


def conversation(plan, data, sources, variants):
    """逐款列制造用量，采购只汇总一次。原始格址在整理顺序后仍按 source_index 定位。"""
    products = {p["id"]: p for p in variants}
    rows = data["rows"]
    assigned = {u["product_id"] for u in plan["lines"]}
    empty = [str(p["line_number"]) for p in variants if p["included"] and p["id"] not in assigned]
    if empty and not any(q["code"] == "SCOPE_UNKNOWN" for q in plan["questions"]):
        raise ValidationError({"color_plan": "任务产品行 " + "、".join(empty)
                               + " 没有分到用料。请核对共用范围和逐行适用款色，不能建立空草稿。"})
    lines = []
    for usage in plan["lines"]:
        index = usage["source_index"]
        row = rows[index]
        product = products[usage["product_id"]]
        amount, unit = _display_usage(usage, row)
        lines.append({**usage, "display_usage": amount, "display_unit": unit,
                      "variant": product["variant"], "line_number": product["line_number"],
                      "source_text": sources[index]["source_text"], "specification": row["specification"],
                      "supply": row["supply"]})
    lines.sort(key=lambda line: line["line_number"])
    shared = [{**p, "basis": "整单采购格只计一次"} for p in plan["purchases"] if len(p["product_quantities"]) > 1]
    shared.extend(_unit_purchases(lines, rows, {p["id"]: p["quantity"] for p in plan["products"]}))
    return lines, shared


def preview(request, handle, token, variants, lines, purchases, shared):
    """只在取完连续页后给出本版回复。口令校验版本，实际员工回复由客户端负责取得。"""
    key = f"{request.employee.pk}:color-pages:{handle}"
    cache = caches["bom_import"]
    count = max(page["total"] for page in (lines, purchases, shared))
    seen = cache.get(key, 0)
    if lines["offset"] <= seen:
        end = max(page["offset"] + len(page["items"]) for page in (lines, purchases, shared))
        seen = max(seen, end)
        cache.set(key, seen, TTL)
    reply = "确认分款 " + digest([token, handle])[:10].upper() if seen >= count else None
    return {"required": True, "products": variants, "common_purchases": shared, "reply": reply,
            "next_offset": None if reply else seen,
            "instruction": "逐款列明细和件数，共用采购只列一次。取完全部页，请经办人回复本版确认语后才可建草稿。"}


def verify_confirmation(entry, args):
    # 旧版缓存没有绑定任务款数，一律要求按新规则重建。
    if "variants" not in entry:
        raise Conflict(VERSION_CONFLICT)
    if len(entry["variants"]) > 1:
        expected = entry["color_reply"]
        if not expected or args.get("color_reply") != expected:
            raise ValidationError({"color_reply": "请先取完本次分款方案，向经办人列明逐款用量、共用采购量，"
                                                   "收到本版确认回复后再建草稿。"})
        entry["review"]["color_confirmation"] = digest(expected)
