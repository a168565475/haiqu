from collections import defaultdict
from decimal import ROUND_CEILING, Decimal

from django.db.models import Min, Q
from django.utils import timezone

from .models import Bom, BomLine, BomSectionType, BomStatus
from .pipe_purchase_identity import pipe_purchase_identity


def line_pipe_identity(line):
    raw = line.raw_values or {}
    return pipe_purchase_identity({**raw, "length_value": line.length_value, "raw_bar_length_m": line.raw_bar_length_m, "hardness": line.hardness,
                                   "material_catalog_id": line.material_catalog_id,
                                   "material_selection_snapshot": line.material_selection_snapshot,
                                   "purchase_required": line.purchase_required})


def ordered_task_products(bom):
    # 每个产品只占一位，未建 BOM 的产品也计入总数。PostgreSQL 升序把空日期放在最后。
    return list(bom.production_task.products.annotate(
        first_bom=Min("boms__created_at", filter=Q(boms__archived_at__isnull=True)),
    ).order_by("first_bom", "pk").values_list("pk", flat=True))


def saved_bar_count(value, *, signed=False):
    text = str(value)
    digits = text.removeprefix("-") if signed else text
    return int(text) if digits.isascii() and digits.isdecimal() and len(digits) <= 20 else None


def line_counts(line):
    raw = line.raw_values or {}
    base = saved_bar_count(raw.get("base_purchase_bar_count"))
    if base is None and line.pieces_per_product and line.pieces_per_bar:
        demand = Decimal(line.pieces_per_product) * line.section.bom.order_quantity
        base = int((demand / line.pieces_per_bar).to_integral_value(rounding=ROUND_CEILING))
    if base is None or line.suggested_bar_count is None:
        return None
    # 只抵扣已经加过的正余量，不能在其他款自动补回手动减掉的根数。
    return base, max(0, line.suggested_bar_count - base)


def order_pipe_context(bom):
    products = ordered_task_products(bom)
    position = products.index(bom.product_line_id) + 1
    latest = (Bom.objects.filter(production_task_id=bom.production_task_id, archived_at__isnull=True,
                                 product_line_id__in=products[:position-1]).order_by("product_line_id", "-version_number")
              .distinct("product_line_id").values("pk"))
    lines = (BomLine.objects.filter(section__bom_id__in=latest, section__section_type=BomSectionType.PROFILE)
             .select_related("section__bom").order_by("section__bom__created_at", "section__line_number", "line_number"))
    previous = {}
    for line in lines:
        key = line_pipe_identity(line)
        if key is None:
            continue
        entry = previous.setdefault(key, {"identity": list(key), "bom_number": line.section.bom.bom_number,
            "part_name": line.part_name, "allowance_bars": line.raw_values.get("purchase_allowance_bar_count"),
            "base_bars": 0, "added_bars": 0, "incomplete": False})
        counts = line_counts(line)
        if counts is None:
            entry["incomplete"] = True
        else:
            entry["base_bars"] += counts[0]
            entry["added_bars"] += counts[1]
    return {"position": position, "product_count": len(products)}, previous


def set_pipe_allowance_default(line):
    raw = line.raw_values
    raw["purchase_allowance_mode"] = "AUTO"
    for field in ("purchase_allowance_rule", "purchase_allowance_custom_bar_count", "task_pipe_allowance"):
        raw.pop(field, None)


def apply_order_pipe_allowances(bom, lines):
    """只写自动行的整单依据。手选和原表已定的采购根数仍计入已加余量。"""
    from .material_flow_bom import apply_line_quantities
    pipes = [line for line in lines if line.section.section_type == BomSectionType.PROFILE]
    if not pipes:
        return []
    order, previous = order_pipe_context(bom)
    groups = defaultdict(list)
    for line in pipes:
        selection = line.material_selection_snapshot or {}
        if line.purchase_required and selection.get("processing_state") != "PROCESSED" and selection.get("scope") != "SPRAY":
            groups[line_pipe_identity(line) or ("line", line.pk)].append(line)
    basis = {}
    if order["product_count"] > 1:
        closing = order["position"] == order["product_count"]
        for key, members in groups.items():
            auto = [line for line in members if line.raw_values.get("purchase_allowance_mode") == "AUTO"]
            if not auto:
                continue
            prior = previous.get(key, {})
            base, credited = prior.get("base_bars", 0), prior.get("added_bars", 0)
            incomplete = prior.get("incomplete", False)
            for line in members:
                counts = line_counts(line)
                if counts is None:
                    incomplete = True
                else:
                    base += counts[0]
                    if line.raw_values.get("purchase_allowance_mode") != "AUTO":
                        credited += counts[1]
            for index, line in enumerate(auto):
                # 同一种原管可能有多个部位，整单余量只落在末款的第一条自动行。
                receives = closing and index == 0
                basis[line.pk] = ({"base_bars": base, "credited_bars": credited, "pending": bool(incomplete)}
                                  if receives else {"deferred": True})
    changed = []
    for line in pipes:
        value = basis.get(line.pk)
        if (line.raw_values or {}).get("task_pipe_allowance") == value:
            continue
        if value is None:
            line.raw_values.pop("task_pipe_allowance", None)
        else:
            line.raw_values["task_pipe_allowance"] = value
        apply_line_quantities(line, bom.order_quantity, tolerate_legacy=True)
        changed.append(line)
    return changed


def refresh_saved_pipe_allowances(bom):
    lines = BomLine.objects.filter(section__bom=bom, section__section_type=BomSectionType.PROFILE).select_related("section__bom").order_by(
        "section__line_number", "line_number")
    changed = apply_order_pipe_allowances(bom, lines)
    for line in changed:
        line.save()
    return bool(changed)


def refresh_last_pipe_draft(bom, *, previous_last=None):
    products = ordered_task_products(bom)
    if len(products) < 2:
        return
    targets = {products[-1], previous_last} if previous_last else {products[-1]} - {bom.product_line_id}
    for product_id in targets:
        last = Bom.objects.filter(product_line_id=product_id, archived_at__isnull=True).order_by("-version_number").first()
        if last and last.status == BomStatus.PENDING_CONFIRMATION and last.sections.filter(lines__raw_values__has_key="task_pipe_allowance").exists():
            if refresh_saved_pipe_allowances(last):
                Bom.objects.filter(pk=last.pk).update(updated_at=timezone.now())
