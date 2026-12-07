from django.db.models import Subquery

from .models import Bom, BomLine, BomSectionType
from .pipe_purchase_identity import pipe_purchase_identity


def line_pipe_identity(line):
    raw = line.raw_values or {}
    return pipe_purchase_identity({**raw, "length_value": line.length_value, "raw_bar_length_m": line.raw_bar_length_m, "hardness": line.hardness,
                                   "material_catalog_id": line.material_catalog_id,
                                   "material_selection_snapshot": line.material_selection_snapshot,
                                   "purchase_required": line.purchase_required})


def previous_pipe_purchases(bom):
    active = Bom.objects.filter(production_task_id=bom.production_task_id, archived_at__isnull=True)
    # 一款以首次建 BOM 排序；同款重开版本仍沿用原先的先后次序。
    first_created = (active.filter(product_line_id=bom.product_line_id).order_by("version_number")
                     .values("created_at")[:1])
    earlier_products = active.filter(created_at__lt=Subquery(first_created)).exclude(
        product_line_id=bom.product_line_id).values("product_line_id")
    latest = (active.filter(product_line_id__in=earlier_products).order_by("product_line_id", "-version_number")
              .distinct("product_line_id").values("pk"))
    lines = (BomLine.objects.filter(section__bom_id__in=latest, section__section_type=BomSectionType.PROFILE)
             .select_related("section__bom").only("raw_values", "length_value", "raw_bar_length_m", "hardness",
                 "material_catalog_id", "material_selection_snapshot", "part_name", "section__bom__bom_number")
             .order_by("section__bom__created_at", "section__line_number", "line_number"))
    purchases = {}
    for line in lines:
        key = line_pipe_identity(line)
        if key and key not in purchases:
            purchases[key] = {"identity": list(key), "bom_number": line.section.bom.bom_number,
                              "part_name": line.part_name, "allowance_bars": line.raw_values.get("purchase_allowance_bar_count")}
    return purchases


def set_pipe_allowance_default(line, previous):
    raw = line.raw_values
    raw.pop("purchase_allowance_custom_bar_count", None)
    if line_pipe_identity(line) in previous:
        raw.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="NONE")
    else:
        raw["purchase_allowance_mode"] = "AUTO"
        raw.pop("purchase_allowance_rule", None)
