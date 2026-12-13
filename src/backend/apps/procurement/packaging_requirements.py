from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.boms.catalog_selection import required_fields
from apps.boms.material_flow_calculations import MaterialFlowValueError, packaging_quantity
from apps.boms.models import Bom, BomSectionType, BomStatus
from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.material_catalog.definitions import CATEGORY_TEMPLATES
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.saved_selection import validate_saved_material
from apps.material_catalog.snapshots import build_material_snapshot
from apps.production_tasks.models import ProductionTask

from .group_selectors import purchase_group_progress
from .group_services import _save_bom_snapshot
from .models import PurchaseGroupLine, PurchaseOrder, PurchaseOrderStatus
from .multi_bom_sources import merge_purchase_snapshots
from .packaging_purchase import get_packaging_page, packaging_page_etag
from .services import PURCHASABLE_TASK_STATUSES
from .tracking_hooks import defer_supplier_tracking, wake_supplier_tracking_worker


def _actual_packaging_selection(data, source_row):
    catalog = MaterialCatalog.objects.select_for_update().filter(
        pk=data["material_catalog_id"], category_key="PACKAGING", archived_at__isnull=True,
    ).first()
    if catalog is None:
        raise ValidationError({"material_catalog_id": "请选择有效的包材品名。"})
    if catalog.updated_at != data["catalog_version"]:
        raise PreconditionFailed("该包材的规格选项已更新，请重新选择。")
    attrs = data["attributes"]
    inherited = {}
    original = source_row["source_snapshot"] if source_row else {}
    if original.get("material_catalog_id") == str(catalog.pk):
        saved = validate_saved_material(original["material_selection_snapshot"], material_catalog_id=catalog.pk)
        if (saved["category_key"] == "PACKAGING" and saved["template_key"] == catalog.template_key
                and saved["scope"] == "BASE" and saved["processing_state"] == "RAW"):
            inherited = {key: value for key, value in attrs.items() if saved["attributes"].get(key) == value}
    selected = build_material_snapshot(
        catalog=catalog, scope="BASE", processing_state="RAW", attributes=attrs, unit_id=data["unit_id"],
        required_fields=required_fields(catalog.template_key, attrs), inherited_attributes=inherited,
    )
    if len(attrs.get("material", "")) > 200 or len(selected["unit_name"]) > 50:
        raise ValidationError({"attributes": "请将材质控制在 200 字以内，单位控制在 50 字以内。"})
    return selected


def _box_size(snapshot):
    value = snapshot.get("units_per_box")
    if not value and snapshot.get("source_quantity_field") == "units_per_box":
        value = snapshot.get("source_quantity_text")
    return Decimal(value) if value else None


def _replacement_quantity(row, boms, per_box, keep):
    saved = row["source_snapshot"]
    items = [c["source_snapshot"] for c in saved.get("source_contributions", [])] or [saved]
    retained = row["planned_purchase_quantity"] + keep
    # 相同装箱数可直接沿用待购箱数。换装且已部分办理时，不能猜各款占用量。
    unchanged = all(_box_size(item) == per_box for item in items)
    basis = []
    for item in items:
        size = _box_size(item)
        if not size:
            break
        quantities = item.get("packaging_product_quantities")
        if quantities is None:
            bom = boms.get(item.get("product_line_id_snapshot"))
            if not bom or (item.get("packaging_origin") == "MANUAL" and not item.get("packaging_product_quantity")):
                break
            quantities = [item.get("packaging_product_quantity", bom.order_quantity)]
        if len(items) == len(quantities) == 1:
            remaining = min(Decimal(quantities[0]), row["required_quantity"] * size) - retained * size
            basis.append(max(remaining, 0))
        elif retained or "packaging_required_quantity" in saved:
            break
        else:
            basis.extend(Decimal(q) for q in quantities)
    else:
        if sum(basis) > 0:
            return (row["remaining_purchase_quantity"] - keep if unchanged else _box_count(basis, per_box)), basis
    if unchanged:
        return row["remaining_purchase_quantity"] - keep, []
    raise ValidationError({"required_quantity": "无法确定剩余产品各自的件数，请填写新规格实际需求量。"})


def _box_count(quantities, per_box):
    try:
        return sum(packaging_quantity(units_per_box=per_box, order_quantity=q) for q in quantities)
    except MaterialFlowValueError as error:
        raise ValidationError({error.field: str(error)}) from error


def _add_actual_line(group, boms, data, rows, keep):
    selected = _actual_packaging_selection(data, rows[0] if rows else None)
    per_box = data.get("units_per_box")
    quantity = data.get("required_quantity")
    basis = []
    if quantity is None:
        if len(rows) > 1 and keep:
            if _common_box_size(rows) != per_box:
                raise ValidationError({"required_quantity": "整单保留部分旧规格后，无法按产品换算新装箱数，请填写新规格实际需求量。"})
            quantity = sum(row["remaining_purchase_quantity"] for row in rows) - keep
        elif rows:
            results = [_replacement_quantity(row, boms, per_box, keep) for row in rows]
            quantity = sum(count for count, _ in results)
            if all(products for _, products in results):
                basis = [q for _, products in results for q in products]
        else:
            basis = [bom.product_line.quantity for bom in boms.values()]
            quantity = _box_count(basis, per_box)
    if not 0 < quantity < Decimal("1e14"):
        raise ValidationError({"required_quantity": "实际需求数量超出可保存范围。"})
    attrs = selected["attributes"]
    fields = CATEGORY_TEMPLATES["PACKAGING"][selected["template_key"]]["fields"]
    section = {"section_type": BomSectionType.ACCESSORY, "section_title": "包材类"}
    snapshot = {
        "material_catalog_id": selected["catalog_id"],
        "material_selection_snapshot": selected,
        "section_type_snapshot": section["section_type"], "section_title_snapshot": section["section_title"],
        "category_snapshot": "包材", "material_snapshot": attrs.get("material", ""), "part_name_snapshot": selected["name"],
        "specification_snapshot": attrs.get("size") or attrs.get("specification") or attrs.get("model", ""),
        "raw_material_snapshot": selected["name"], "required_quantity": str(quantity), "source_unit_text": selected["unit_name"],
        "source_quantity_field": "packaging_requirement", "source_quantity_text": str(quantity), "quantity_parse_status": "READY",
        "material_attributes_snapshot": {"schema_version": 1, **section, "fields": [
            {"key": field["key"], "label": field["label"], "value": attrs[field["key"]]}
            for field in fields if field["key"] in attrs
        ]},
        "calculation_snapshot": {"schema_version": 1, "source": "PRODUCTION_PURCHASE", "material_catalog_id": selected["catalog_id"],
                                 "material_selection_snapshot": selected, "unit_id": selected["unit_id"]},
    }
    if per_box is not None:
        snapshot["units_per_box"] = str(per_box)
        if basis:
            snapshot["packaging_product_quantities"] = [str(q) for q in basis]
        elif len(boms) == 1 and not rows:
            snapshot["packaging_product_quantity"] = str(min(quantity * per_box, next(iter(boms.values())).product_line.quantity))
    return _save_manual_line(group, boms, rows, snapshot, quantity)


def _common_box_size(rows):
    sizes = set()
    for row in rows:
        saved = row["source_snapshot"]
        items = [c["source_snapshot"] for c in saved.get("source_contributions", [])] or [saved]
        sizes.update(_box_size(item) for item in items)
    return sizes.pop() if len(sizes) == 1 else None


def _retain_shared_spec(group, boms, rows, keep):
    # 冻结旧物料身份，新行只记录共用保留量。各原需求行继续承接自己的历史批次。
    old = rows[0]["source_snapshot"]
    snapshot = {field: old[field] for field in (
        "material_catalog_id", "material_selection_snapshot", "section_type_snapshot", "section_title_snapshot",
        "category_snapshot", "material_snapshot", "part_name_snapshot", "specification_snapshot",
        "raw_material_snapshot", "material_attributes_snapshot", "calculation_snapshot", "source_unit_text",
    ) if field in old}
    snapshot.update(required_quantity=str(keep), packaging_required_quantity=str(keep), source_quantity_text=str(keep),
                    source_quantity_field="packaging_requirement", quantity_parse_status="READY")
    if size := _common_box_size(rows):
        snapshot["units_per_box"] = str(size)
    return _save_manual_line(group, boms, rows, snapshot, keep)


def _save_manual_line(group, boms, rows, snapshot, quantity):
    bom = next(iter(boms.values())) if len(boms) == 1 else None
    snapshot.update(
        packaging_origin="MANUAL", packaging_product_ids=list(boms), bom_id=str(bom.pk) if bom else None,
        bom_line_id=None, source_bom_line_id_snapshot=None, product_line_id_snapshot=str(bom.product_line_id) if bom else None,
        bom_number_snapshot=bom.bom_number if bom else "", product_number_snapshot=bom.product_number_snapshot if bom else "",
        product_code_snapshot=bom.product_code_snapshot if bom else "", product_name_snapshot=bom.product_name_snapshot if bom else "",
        product_specification_snapshot=bom.specification_snapshot if bom else "", product_color=bom.product_line.color_name_snapshot if bom else "",
    )
    if bom is None:
        snapshot["calculation_snapshot"] = {**snapshot["calculation_snapshot"], "packaging_product_ids": list(boms)}
    if rows:
        snapshot["packaging_replaces_line_ids"] = [str(row["id"]) for row in rows]
        if len(rows) == 1:
            snapshot["packaging_replaces_line_id"] = str(rows[0]["id"])
    next_number = (group.lines.aggregate(last=Max("line_number"))["last"] or 0) + 1
    return PurchaseGroupLine.objects.create(
        purchase_group=group, line_number=next_number, product_line_id_snapshot=bom.product_line_id if bom else None,
        source_snapshot=snapshot, required_quantity=quantity, source_unit_text=snapshot["source_unit_text"],
    )


def _separate_unused_line(group, row):
    if not row.get("can_separate_packaging"):
        raise Conflict("只有从未办理过批次、来源清楚的历史合并包材行可以按产品展开。")
    sources = row["source_snapshot"]["source_contributions"]
    next_number = group.lines.aggregate(last=Max("line_number"))["last"]
    ids = []
    for index, source in enumerate(sources):
        # 每一行恢复原产品、BOM 用量及原先的收货身份，包括旧需求组的来源指针。
        saved = merge_purchase_snapshots([source["source_snapshot"]])
        if index:
            ids.append(_save_bom_snapshot(group, next_number + index, saved).pk)
        else:
            PurchaseGroupLine.objects.filter(pk=row["id"]).update(
                product_line_id_snapshot=saved["product_line_id_snapshot"],
                source_bom_line_id_snapshot=saved["source_bom_line_id_snapshot"],
                source_snapshot=saved, required_quantity=saved["required_quantity"],
                source_unit_text=saved["source_unit_text"], updated_at=timezone.now(),
            )
            ids.append(row["id"])
    return ids


def _requirement_boms(group, task_groups, rows, operation, product_id):
    memberships = {}
    for item in ([group] if product_id else task_groups):
        if item.product_line_id_snapshot:
            memberships[str(item.product_line_id_snapshot)] = item.source_bom_id_snapshot
        memberships.update({str(m.product_line_id_snapshot): m.bom_id_snapshot for m in item.bom_sources.all()})
    if product_id:
        memberships = {str(product_id): memberships.get(str(product_id))}
        if rows and any(row["product_line_id_snapshot"] != product_id for row in rows):
            raise ValidationError({"line_id": "原包材行不属于当前产品。"})
        if operation == "adjust" and any(len({c["product_line_id"] for c in row["source_snapshot"].get("source_contributions", [])}) > 1 for row in rows):
            raise ValidationError({"product_line_id": "共用需求请按生产任务调整。"})
    boms = {str(bom.product_line_id): bom for bom in Bom.objects.select_related("product_line").filter(
        pk__in=memberships.values(), production_task_id=group.production_task_id)}
    if not boms or boms.keys() != memberships.keys():
        raise ValidationError({"product_line_id": "请选择当前采购需求所属的产品。"})
    latest = Bom.objects.filter(product_line_id__in=memberships, archived_at__isnull=True).order_by(
        "product_line_id", "-version_number", "-pk").distinct("product_line_id").values_list(
            "product_line_id", "status", "order_quantity", "product_line__quantity")
    valid = {str(pk) for pk, status, demand, actual in latest if status == BomStatus.VERIFIED and demand == actual}
    if valid != memberships.keys():
        raise Conflict("当前产品的最新 BOM 须已确认，且数量与订单产品一致，才能调整包材需求。")
    return boms


@transaction.atomic
@defer_supplier_tracking()
def change_packaging_requirement(*, allowed_groups, data, request):
    ids = data["group_ids"]
    visible = allowed_groups.filter(pk__in=ids)
    list(ProductionTask.objects.filter(pk__in=visible.order_by().values("production_task_id")).order_by("pk").select_for_update())
    list(visible.order_by("pk").select_for_update())
    session = data["batch_session_id"]
    groups = get_packaging_page(allowed_groups, ids, session)
    expected = request.headers.get("If-Match")
    if not expected:
        raise PreconditionRequired()
    if expected != packaging_page_etag(groups):
        raise PreconditionFailed()
    group = next(group for group in groups if group.pk == data["group_id"])
    task_groups = [item for item in groups if item.production_task_id == group.production_task_id]
    if PurchaseOrder.objects.filter(batch_session_id=session, archived_at__isnull=True).exclude(status=PurchaseOrderStatus.DRAFT).exists():
        raise Conflict("本批已确认，请从采购需求重新新增批次。")
    operation = data["operation"]
    line_ids = set(data.get("line_ids", [])) or ({data["line_id"]} if "line_id" in data else set())
    rows = []
    affected = {group.pk: group}
    for member_group in task_groups:
        if line_ids:
            matched = [row for row in purchase_group_progress(member_group)["lines"] if row["id"] in line_ids]
            if matched:
                rows.extend(matched)
                affected[member_group.pk] = member_group
    if len(rows) != len(line_ids) or len(rows) > 1 and (
            not rows[0].get("packaging_material_key") or len({r.get("packaging_material_key") for r in rows}) != 1):
        raise ValidationError({"line_ids": "请选择当前任务内同品名、同规格、同单位的有效需求行。"})
    for item in affected.values():
        if (item.manual_completed_at or item.compatibility_issues or item.production_task.status not in PURCHASABLE_TASK_STATUSES
                or item.combined_into_sources.filter(purchase_group__archived_at__isnull=True).exists()):
            raise Conflict("当前采购需求已结单、已合并或状态不允许调整。")

    boms = _requirement_boms(group, task_groups, rows, operation, data.get("product_line_id"))
    keep = data.get("keep_quantity", Decimal(0))
    audit = {"operation": operation, "product_line_ids": list(boms)}
    if operation == "separate":
        if len(affected) != 1:
            raise ValidationError({"line_id": "请选择当前采购需求中的原行。"})
        audit.update(line_id=rows[0]["id"], product_lines=_separate_unused_line(group, rows[0]))
    else:
        if any(row["remaining_purchase_quantity"] is None for row in rows):
            raise Conflict("原需求行有待核对的采购进度，请先核实已办理数量。")
        rows = [row for row in rows if row["remaining_purchase_quantity"] > 0]
        if operation != "add" and not rows:
            raise ValidationError({"line_ids": "所选规格已无待采购数量。"})
        if rows and keep >= sum(row["remaining_purchase_quantity"] for row in rows):
            raise ValidationError({"keep_quantity": "原规格保留量应小于本次待采购总量。"})
        shared_keep = keep if len(rows) > 1 else Decimal(0)
        if shared_keep:
            retained = _retain_shared_spec(group, boms, rows, shared_keep)
            audit["retained_line_id"] = retained.pk
        changes = []
        for row in rows:
            target = row["planned_purchase_quantity"] + (keep - shared_keep)
            saved = {**row["source_snapshot"], "packaging_required_quantity": str(target)}
            saved["packaging_issue_required_quantity"] = str(
                saved.get("packaging_issue_required_quantity", row["required_quantity"]) if operation == "skip" else target)
            PurchaseGroupLine.objects.filter(pk=row["id"]).update(source_snapshot=saved, updated_at=timezone.now())
            changes.append({"line_id": row["id"], "previous_quantity": row["required_quantity"], "retained_quantity": target})
        audit["changed_lines"] = changes
        if operation in {"add", "adjust"}:
            line = _add_actual_line(group, boms, data, rows, keep)
            audit.update(actual_line_id=line.pk, material=line.source_snapshot["material_selection_snapshot"],
                         required_quantity=line.required_quantity)
    for item in affected.values():
        item.save(update_fields=["updated_at"])
    write_audit_log(object_type="PURCHASE_GROUP", object_id=group.pk, context_type="PRODUCTION_TASK",
                    context_id=group.production_task_id, actor_employee=request.employee, action="PACKAGING_REQUIREMENT_CHANGED",
                    after_data=audit, request=request)
    wake_supplier_tracking_worker(group.production_task_id)
    return get_packaging_page(allowed_groups, ids, session)
