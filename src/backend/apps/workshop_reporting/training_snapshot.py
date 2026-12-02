"""Create a private training baseline from a scheduled order and its warehouse stock."""

from django.core.management.base import CommandError
from django.utils import timezone

from apps.boms.models import Bom, BomLine
from apps.inventory.models import MaterialInbound, PublicStockBalance, PublicStockMovement
from apps.inventory.public_stock_mode import public_flow_enabled
from apps.material_issues.scopes import PLAN_MATERIAL_SECTION_CODES, PLAN_WORKSHOP_NAMES
from apps.organizations.selectors import active_role_employees
from apps.production_scheduling.models import ProductionScheduleProduct
from apps.workshop_config.models import Operation

DIRECTORS = {"METAL": "METAL_DIRECTOR", "SEWING": "SEWING_DIRECTOR", "ASSEMBLY": "ASSEMBLY_DIRECTOR"}


def eligible_directors(category):
    return active_role_employees(DIRECTORS[category]).filter(
        workshop__name=PLAN_WORKSHOP_NAMES[category], workshop__status="ACTIVE", workshop_status="ACTIVE",
        user__is_active=True,
    )


def operation_options(product, craft):
    # Metal uses the craft's shared operation library. The other screens select a product template.
    template_name = "" if craft.plan_category == "METAL" else product.product_line.product_name_snapshot
    counting = {"METAL": "PIECE", "CUTTING": "PIECE", "SEWING": "SET", "ASSEMBLY": "ORDER"}
    options = [{"name": operation.name, "part": "", "craft": craft.name,
                "countingMode": counting[craft.plan_category],
                "unit": operation.reporting_unit.unit_name if operation.reporting_unit_id else "次",
                "price": None, "scheme": ""}
               for operation in Operation.objects.filter(craft=craft, status="ACTIVE", product_name=template_name)
               .select_related("reporting_unit").order_by("operation_number")]
    if not options:
        raise CommandError(f"{craft.name}没有可定位到该产品的工序。")
    return options, [template_name or craft.name]


def material_data(product, lines, sections):
    materials = {}
    for line in lines:
        snapshot = line.material_selection_snapshot
        category = snapshot.get("category_key", "")
        section = "PROFILE" if category == "TUBE" else category
        if line.component_kind or not line.material_catalog_id or section not in sections:
            continue
        key = str(line.material_catalog_id)
        materials.setdefault(key, {
            "key": key, "name": snapshot.get("name") or line.part_name,
            "unit": snapshot.get("unit_name") or line.unit, "category": section,
            "specification": snapshot.get("attributes", {}).get("specification") or line.specification,
        })
    balances = PublicStockBalance.objects.filter(material_catalog_id__in=materials).select_related("unit", "zone__warehouse")

    def place(balance):
        material = materials[str(balance.material_catalog_id)]
        return {"key": material["key"], "name": material["name"], "specification": material["specification"],
                "unit": balance.unit.unit_name, "warehouse": balance.zone.warehouse.warehouse_name,
                "zone": balance.zone.zone_name}

    stock = [{**place(b), "quantity": str(b.quantity), "quality": b.quality,
              "barLength": str(b.raw_bar_length_m) if b.raw_bar_length_m else None} for b in balances]
    movements = PublicStockMovement.objects.filter(
        product_line_id=product.product_line_id, balance__material_catalog_id__in=materials,
    ).select_related("balance__unit", "balance__zone__warehouse").order_by("occurred_at", "id")
    inbound_numbers = dict(MaterialInbound.objects.filter(pk__in=[
        m.source_id for m in movements if m.source_type == "MATERIAL_INBOUND"
    ]).values_list("pk", "inbound_number"))
    ledger = [{**place(m.balance), "quantity": str(m.quantity), "source": m.source_type,
               "documentNumber": inbound_numbers.get(m.source_id, ""),
               "direction": m.direction, "date": timezone.localdate(m.occurred_at).isoformat()} for m in movements]
    return list(materials.values()), stock, ledger


def build_snapshot(task_number, employee_codes):
    if not public_flow_enabled():
        raise CommandError("当前环境使用旧库存账，本课程需要公共库存账。")
    products = ProductionScheduleProduct.objects.filter(
        schedule__production_task__task_number=task_number, schedule__production_task__archived_at__isnull=True,
        schedule__record_status="ACTIVE", removed_at__isnull=True,
    ).select_related("product_line", "schedule__production_task")
    if len(products) != 1:
        raise CommandError("需要一张已排产且只有一个当前产品的生产任务单。")
    product = products[0]
    bom = Bom.objects.filter(product_line=product.product_line, archived_at__isnull=True).order_by("-version_number").first()
    if not bom or bom.status != "VERIFIED":
        raise CommandError("该产品的当前 BOM 尚未确认。")
    lines = list(BomLine.objects.filter(section__bom=bom).select_related("section").order_by("section__line_number", "line_number"))
    crafts = {link.plan_category: link.craft for link in product.crafts.filter(
        craft_type_snapshot="INTERNAL", removed_at__isnull=True).select_related("craft")}
    members = {}
    for category in DIRECTORS:
        employee = eligible_directors(category).filter(employee_code=employee_codes[category]).first()
        if not employee:
            raise CommandError(f"{PLAN_WORKSHOP_NAMES[category]}的员工编号与有效主管账号或车间不匹配。")
        categories = [category, "CUTTING"] if category == "SEWING" else [category]
        if any(c not in crafts for c in categories):
            raise CommandError(f"{PLAN_WORKSHOP_NAMES[category]}的厂内排产工艺不完整。")
        operations, scheme_names = operation_options(product, crafts[category])
        sections = set().union(*(PLAN_MATERIAL_SECTION_CODES[c] for c in categories))
        materials, stock, ledger = material_data(product, lines, sections)
        if not materials:
            raise CommandError(f"{PLAN_WORKSHOP_NAMES[category]}缺少可用于领料课的 BOM 物料。")
        parts = []
        for line in lines:
            if category == "METAL" and line.section.section_type == "PROFILE":
                parts.append({"name": line.part_name, "unit": "支"})
            elif category == "SEWING" and line.component_kind == "SEWN_PART":
                parts.append({"name": line.part_name, "unit": line.unit})
        training = {
            "workshop": category, "taskNumber": task_number, "product": product.product_line.product_name_snapshot,
            "productUnit": product.unit_name_snapshot, "orderQuantity": product.planned_quantity,
            "operations": list(dict.fromkeys(row["name"] for row in operations)), "operationRows": operations,
            "materials": [m["name"] for m in materials], "materialRows": materials, "parts": parts,
            "schemes": [], "schemeNames": scheme_names, "crafts": [crafts[c].name for c in categories],
            "warehouseStock": stock, "warehouseLedger": ledger,
        }
        if category == "SEWING":
            cutting, names = operation_options(product, crafts["CUTTING"])
            training.update(cuttingOperations=list(dict.fromkeys(row["name"] for row in cutting)),
                            cuttingSchemeNames=names, cuttingOperationRows=cutting,
                            cuttingParts=[{"name": l.part_name, "unit": l.unit} for l in lines if l.component_kind == "CUT_PIECE"])
        members[str(employee.pk)] = {"user": employee.user_id, "training": training, "completed": {}}
    return members
