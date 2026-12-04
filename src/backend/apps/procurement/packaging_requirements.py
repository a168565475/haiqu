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


def _remaining_products(bom, row, keep):
    if row is None:
        return bom.product_line.quantity, None
    snapshot = row["source_snapshot"]
    per_box = snapshot.get("units_per_box")
    if not per_box and snapshot.get("source_quantity_field") == "units_per_box":
        per_box = snapshot["source_quantity_text"]
    if not per_box:
        return None, None
    per_box = Decimal(per_box)
    covered = Decimal(snapshot.get("packaging_product_quantity", bom.product_line.quantity))
    retained = row["planned_purchase_quantity"] + keep
    return min(covered, row["required_quantity"] * per_box) - retained * per_box, per_box


def _add_actual_line(group, bom, data, row, keep):
    selected = _actual_packaging_selection(data, row)
    per_box = data.get("units_per_box")
    eligible, previous_per_box = _remaining_products(bom, row, keep)
    quantity = data.get("required_quantity")
    if quantity is None and row is not None and per_box == previous_per_box:
        quantity = row["remaining_purchase_quantity"] - keep
    if quantity is None:
        if eligible is None or eligible <= 0:
            raise ValidationError({"required_quantity": "无法按原装箱数确定剩余产品件数，请填写本规格实际需求量。"})
        try:
            quantity = Decimal(packaging_quantity(units_per_box=per_box, order_quantity=eligible))
        except MaterialFlowValueError as error:
            raise ValidationError({error.field: str(error)}) from error
    attrs = selected["attributes"]
    fields = CATEGORY_TEMPLATES["PACKAGING"][selected["template_key"]]["fields"]
    section = {"section_type": BomSectionType.ACCESSORY, "section_title": "包材类"}
    snapshot = {
        "packaging_origin": "MANUAL", "material_catalog_id": selected["catalog_id"],
        "material_selection_snapshot": selected, "bom_id": str(bom.pk), "bom_line_id": None,
        "source_bom_line_id_snapshot": None, "product_line_id_snapshot": str(bom.product_line_id),
        "bom_number_snapshot": bom.bom_number, "product_number_snapshot": bom.product_number_snapshot,
        "product_code_snapshot": bom.product_code_snapshot, "product_name_snapshot": bom.product_name_snapshot,
        "product_specification_snapshot": bom.specification_snapshot, "product_color": bom.product_line.color_name_snapshot,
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
    if row:
        snapshot["packaging_replaces_line_id"] = str(row["id"])
    if per_box is not None:
        capacity = quantity * per_box
        snapshot.update(units_per_box=str(per_box), packaging_product_quantity=str(
            min(eligible, capacity) if eligible is not None and eligible > 0 else capacity))
    next_number = (group.lines.aggregate(last=Max("line_number"))["last"] or 0) + 1
    return PurchaseGroupLine.objects.create(
        purchase_group=group, line_number=next_number, product_line_id_snapshot=bom.product_line_id,
        source_snapshot=snapshot, required_quantity=quantity, source_unit_text=selected["unit_name"],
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
    if (group.manual_completed_at or group.compatibility_issues or group.production_task.status not in PURCHASABLE_TASK_STATUSES
            or group.combined_into_sources.filter(purchase_group__archived_at__isnull=True).exists()):
        raise Conflict("当前采购需求已结单、已合并或状态不允许调整。")
    if PurchaseOrder.objects.filter(batch_session_id=session, archived_at__isnull=True).exclude(status=PurchaseOrderStatus.DRAFT).exists():
        raise Conflict("本批已确认，请从采购需求重新新增批次。")
    member = next((s for s in group.bom_sources.all() if s.product_line_id_snapshot == data["product_line_id"]), None)
    bom_id = member.bom_id_snapshot if member else None
    if bom_id is None and group.product_line_id_snapshot == data["product_line_id"]:
        bom_id = group.source_bom_id_snapshot
    bom = Bom.objects.select_related("product_line").filter(
        pk=bom_id, product_line_id=data["product_line_id"], production_task_id=group.production_task_id,
    ).first()
    if bom is None:
        raise ValidationError({"product_line_id": "请选择当前采购需求所属的产品。"})
    latest = bom.product_line.boms.filter(archived_at__isnull=True).order_by("-version_number", "-pk").first()
    if not latest or latest.status != BomStatus.VERIFIED or latest.order_quantity != bom.product_line.quantity:
        raise Conflict("当前产品的最新 BOM 须已确认，且数量与订单产品一致，才能调整包材需求。")
    row = None
    keep = data.get("keep_quantity", Decimal(0))
    operation = data["operation"]
    audit = {"operation": operation, "product_line_id": bom.product_line_id}
    if operation != "add":
        row = next((r for r in purchase_group_progress(group)["lines"] if r["id"] == data["line_id"]), None)
        if not row or row["product_line_id_snapshot"] != bom.product_line_id:
            raise ValidationError({"line_id": "原包材行不属于当前产品。"})
    if operation == "separate":
        audit.update(line_id=row["id"], product_lines=_separate_unused_line(group, row))
    elif row is not None:
        product_ids = {r["product_line_id"] for r in row["source_snapshot"].get("source_contributions", [])}
        if len(product_ids) > 1:
            if operation != "skip":
                raise Conflict("该历史行合并了多个产品，可结清整行剩余量，再按产品新增实际包材。")
            audit.pop("product_line_id")
            audit["product_line_ids"] = sorted(product_ids)
        remaining = row["remaining_purchase_quantity"]
        if remaining is None or remaining <= 0 or keep >= remaining:
            raise ValidationError({"keep_quantity": "只能调整原规格的待采购部分，保留量应小于待采购量。"})
        # 冻结的原始数量继续供已保存批次核对；当前需求只扣减未被批次占用的部分。
        target = row["planned_purchase_quantity"] + keep
        PurchaseGroupLine.objects.filter(pk=row["id"]).update(
            source_snapshot={**row["source_snapshot"], "packaging_required_quantity": str(target)}, updated_at=timezone.now())
        audit.update(line_id=row["id"], previous_quantity=row["required_quantity"], retained_quantity=target)
    if operation in {"add", "adjust"}:
        line = _add_actual_line(group, bom, data, row, keep)
        audit.update(actual_line_id=line.pk, material=line.source_snapshot["material_selection_snapshot"],
                     required_quantity=line.required_quantity)
    group.save(update_fields=["updated_at"])
    write_audit_log(object_type="PURCHASE_GROUP", object_id=group.pk, context_type="PRODUCTION_TASK",
                    context_id=group.production_task_id, actor_employee=request.employee, action="PACKAGING_REQUIREMENT_CHANGED",
                    after_data=audit, request=request)
    wake_supplier_tracking_worker(group.production_task_id)
    return get_packaging_page(allowed_groups, ids, session)
