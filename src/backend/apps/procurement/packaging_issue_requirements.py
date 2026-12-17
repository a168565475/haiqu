"""按生产任务投影包材实物需求。采购办理数量和库存余额不参与需求计算。"""
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import UUID, uuid5

from django.db.models import Prefetch
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.boms.material_attributes import bom_attribute_fields, merge_bom_attribute_fields
from apps.boms.models import Bom
from apps.core.api.exceptions import Conflict, _first_message
from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
from apps.material_catalog.saved_selection import validate_saved_material
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct
from apps.reference_data.models import ProductionUnit

from .material_receipt_identity import build_purchase_material_snapshot, resolve_purchase_material
from .models import PurchaseGroup, PurchaseGroupLine, PurchaseScope
from .purchase_scope import is_packaging_bom_line
from .services import _source_quantity


NAMESPACE = UUID("818c2b05-79bc-4b0e-86f2-af1b7af03d12")


def _previous_skip_quantities(task_id):
    quantities = {}
    changes = AuditLog.objects.filter(object_type="PURCHASE_GROUP", context_type="PRODUCTION_TASK", context_id=task_id,
        action="PACKAGING_REQUIREMENT_CHANGED", after_data__operation__in=["skip", "adjust"]).order_by("occurred_at", "pk")
    for entry in changes.values_list("after_data", flat=True):
        for row in entry.get("changed_lines", [entry]):
            key = row.get("line_id")
            if entry["operation"] == "skip" and row.get("previous_quantity") is not None:
                quantities[key] = row["previous_quantity"]
            else:
                quantities.pop(key, None)
    return quantities


def _issue_quantity(raw):
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        raise ValidationError("包材需求量缺失或不是有效数字。")
    if not value.is_finite() or value < 0:
        raise ValidationError("包材需求量必须为非负数。")
    return value


def _add_source(demands, task_id, saved, quantity, unit_name, *, source):
    catalog_id = saved.get("material_catalog_id")
    selected, identity, raw = None, None, None
    if catalog_id or saved.get("material_selection_snapshot"):
        selected = validate_saved_material(saved.get("material_selection_snapshot"), material_catalog_id=catalog_id)
        if selected["category_key"] != "PACKAGING" or selected["processing_state"] != "RAW":
            raise ValidationError("包材选料与原料库存身份不一致。")
        catalog_id = selected["catalog_id"]
        unit = ProductionUnit.for_catalog(catalog_id).filter(pk=selected["unit_id"], archived_at__isnull=True, status="ACTIVE").first()
        if unit is None or unit_name != selected["unit_name"]:
            raise ValidationError("包材需求与保存的选料单位不一致或单位已停用。")
        identity = build_catalog_stock_identity(material_catalog_id=catalog_id, material_selection_snapshot=selected)
        material_key = "catalog:" + identity["identity_key"]
    else:
        raw = resolve_purchase_material(SimpleNamespace(calculation_snapshot=saved.get("calculation_snapshot")))
        unit = raw.unit
        if unit.archived_at or unit.status != "ACTIVE" or unit_name not in (unit.unit_name, unit.unit_code):
            raise ValidationError("包材需求与原料库存单位不一致或单位已停用。")
        material_key = f"raw:{raw.pk}"
    key = uuid5(NAMESPACE, f"{task_id}:{material_key}:{unit.pk}")
    if key not in demands:
        demands[key] = {"id": key, "unit": unit, "raw_material": raw, "selected": selected, "section_code": "PACKAGING",
            "snapshot": {"kind": "CATALOG" if selected else "RAW", "material_catalog_id": catalog_id,
                "material_selection_snapshot": selected or {}, "quantity_unit_id": str(unit.pk),
                "quantity_unit_name": selected["unit_name"] if selected else unit.unit_name,
                **({"public_identity": identity} if identity else {})},
            "quantity": Decimal(0), "sources": [], "attribute_groups": []}
    spec = demands[key]
    spec["quantity"] += quantity
    spec["sources"].append({**source, "quantity": format(quantity, "f")})
    spec["attribute_groups"].append((saved.get("material_attributes_snapshot") or {}).get("fields", []))


def _blocker(detail, *, product_id=None, bom_line_id=None, purchase_line_id=None):
    return {"code": "PACKAGING_ISSUE_SOURCE_INVALID", "detail": _first_message(detail), "section_code": "PACKAGING",
            "excluded_from_issue": bool(product_id or bom_line_id or purchase_line_id),
            "product_line_id": str(product_id) if product_id else None,
            "bom_line_id": str(bom_line_id) if bom_line_id else None,
            "purchase_group_line_id": str(purchase_line_id) if purchase_line_id else None}


def task_packaging_requirements(task_id, *, lock=False):
    demands, blockers, covered = {}, [], set()
    groups = PurchaseGroup.objects.filter(production_task_id=task_id, purchase_scope=PurchaseScope.PACKAGING,
        archived_at__isnull=True, combined_into_sources__isnull=True).order_by("pk")
    lines = PurchaseGroupLine.objects.order_by("line_number", "pk")
    if lock:
        ProductionTask.objects.select_for_update().get(pk=task_id)
        groups = groups.select_for_update(of=("self",))
        lines = lines.select_for_update()
    previous_skips = _previous_skip_quantities(task_id)
    for group in groups.prefetch_related("bom_sources", Prefetch("lines", queryset=lines)):
        products = {row.product_line_id_snapshot for row in group.bom_sources.all()}
        if group.product_line_id_snapshot:
            products.add(group.product_line_id_snapshot)
        covered.update(products)
        if group.compatibility_issues:
            blockers.append(_blocker(f"采购需求 {group.group_number} 来源待核对。"))
            continue
        for line in group.lines.all():
            saved = line.source_snapshot
            try:
                if not isinstance(saved, dict) or line.compatibility_issues:
                    raise ValidationError("采购需求行来源不完整。")
                if saved.get("purchase_required") is False:
                    continue
                amount = saved.get("packaging_issue_required_quantity", previous_skips.get(str(line.pk),
                    saved.get("packaging_required_quantity", line.required_quantity)))
                quantity = _issue_quantity(amount)
                if not quantity:
                    continue
                parts = saved.get("source_contributions") or []
                product_ids = saved.get("packaging_product_ids") or [p["product_line_id"] for p in parts]
                if not product_ids:
                    product_ids = [str(line.product_line_id_snapshot)] if line.product_line_id_snapshot else sorted(map(str, products))
                bom_ids = [p["bom_line_id"] for p in parts] or ([str(line.source_bom_line_id_snapshot)] if line.source_bom_line_id_snapshot else [])
                _add_source(demands, task_id, saved, quantity, line.source_unit_text, source={
                    "purchase_group_line_id": str(line.pk), "bom_line_ids": bom_ids, "product_line_ids": product_ids})
            except (Conflict, ValidationError) as exc:
                blockers.append(_blocker(exc.detail, purchase_line_id=line.pk, product_id=line.product_line_id_snapshot))
    products = ProductionTaskProduct.objects.filter(production_task_id=task_id).exclude(pk__in=covered).order_by("line_number", "pk")
    boms = Bom.objects.filter(production_task_id=task_id, product_line_id__in=products, archived_at__isnull=True)
    if lock:
        boms = boms.select_for_update()
    latest = {}
    for bom in boms.order_by("product_line_id", "-version_number", "-pk").prefetch_related("sections__lines"):
        latest.setdefault(bom.product_line_id, bom)
    for product in products:
        bom = latest.get(product.pk)
        if not bom or bom.status != "VERIFIED" or bom.order_quantity != product.quantity:
            blockers.append(_blocker("该产品缺少已确认且订单数量一致的 BOM。", product_id=product.pk))
            continue
        for section in bom.sections.all():
            for line in section.lines.all():
                if not line.purchase_required or not is_packaging_bom_line(line):
                    continue
                try:
                    quantity, _, _, unit_name, status = _source_quantity(line, bom)
                    if status != "READY" or quantity is None or quantity <= 0:
                        raise ValidationError("BOM 包材需求数量待核对。")
                    calculation = build_purchase_material_snapshot(line)
                    saved = {**calculation, "calculation_snapshot": calculation,
                             "material_attributes_snapshot": {"fields": bom_attribute_fields(line)}}
                    _add_source(demands, task_id, saved, quantity, unit_name, source={"purchase_group_line_id": None,
                        "bom_line_ids": [str(line.pk)], "product_line_ids": [str(product.pk)]})
                except (Conflict, ValidationError) as exc:
                    blockers.append(_blocker(exc.detail, product_id=product.pk, bom_line_id=line.pk))
    for spec in demands.values():
        sources = spec.pop("sources")
        snapshot = spec["snapshot"]
        snapshot.update(bom_attributes=merge_bom_attribute_fields(spec.pop("attribute_groups")), packaging_sources=sources,
            purchase_group_line_ids=[s["purchase_group_line_id"] for s in sources if s["purchase_group_line_id"]],
            bom_line_ids=sorted({pk for s in sources for pk in s["bom_line_ids"]}),
            product_line_ids=sorted({pk for s in sources for pk in s["product_line_ids"]}))
        spec["revision"] = sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    return list(demands.values()), blockers
