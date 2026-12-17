from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from uuid import uuid4

from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.audit.models import AuditLog
from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.core.numbering import next_business_number

from apps.production_tasks.models import ProductionTask, ProductionTaskStatus
from apps.sales_orders.models import SalesOrder, SalesOrderLine
from apps.quotations.product_writeback import save_bom_product_information
from apps.products.material_identity import lock_bom_line_material_identities
from apps.products.lineage import resolve_production_task_product_lineage
from apps.product_catalog.selection import is_product_entry_snapshot, resolve_bom_product_selection
from apps.product_catalog.finalization import finalize_product_entry
from .material_flow_bom import apply_line_quantities, inherit_cutting_fabric_attributes, is_meter_fabric_section, validate_fabric_links, validate_used_components, validate_workbook_pipe_shape
from .import_policy import import_confirmation_paused, is_import_draft, require_manual_confirmation
from .import_quantity_policy import apply_workbook_policy, per_unit_import, unit_evidence
from .material_flow_calculations import CUTTING_QUANTITY_FIELDS, pipe_plan, MaterialFlowValueError
from .duplicate_lines import validate_duplicate_material_lines
from .hardware_weight_bom import validate_hardware_weights
from .component_parts import COMPONENT_FIELDS, is_cut_piece, is_sewn_part, validate_component_parts
from .component_structure import imported_component_structure, new_bom_source_metadata, require_component_structure

from .image_files import delete_business_file_if_unreferenced
from .maintenance import match_maintenance_configuration
from .material_save_plan import (build_material_save_plan, lock_material_references,
                                persist_material_plan, require_save_permissions, validate_deferred_import_matching)
from .models import (
    Bom,
    BomCreationMethod,
    BomLine,
    BomLineImage,
    BomLineImageDraft,
    BomSection,
    BomSectionType,
    BomStatus,
)
from .batch_quantities import BREAKDOWN_KEY, compare_batches, product_batch_breakdowns
from .pipe_allowance_defaults import (line_pipe_identity, ordered_task_products, refresh_last_pipe_draft, refresh_saved_pipe_allowances,
                                     set_pipe_allowance_default)
from .selectors import boms_with_context
from .notification_events import expire_task_bom_events, register_task_boms_confirmed
from .uploads import persist_prepared_bom_upload, prepare_bom_upload
from .workbook_components import link_workbook_components
from .workbook_import import BomWorkbookError, parse_bom_workbook, validate_workbook_identity, workbook_product_name_warning


BOM_CREATION_TASK_STATUSES = (
    ProductionTaskStatus.DRAFT,
    ProductionTaskStatus.PENDING_VALIDATION,
    ProductionTaskStatus.READY,
    ProductionTaskStatus.IN_PRODUCTION,
)


EDITABLE_LINE_FIELDS = [
    *COMPONENT_FIELDS,
    "material_quantity",
    "category",
    "material",
    "part_name",
    "specification",
    "raw_material",
    "length_value",
    "unit_consumption",
    "total_consumption",
    "unit",
    "hardness",
    "original_material_length",
    "branch_count",
    "budget_quantity",
    "inventory_quantity",
    "weight_grams",
    "cut_piece_quantity",
    "purchase_consumption",
    "source_order_quantity",
    "total_purchase_quantity",
    "notes",
]


def get_bom_product_lineage(bom):
    """BOM 只沿生产任务产品的真实外键读取来源链，不按产品名称猜测。"""
    return resolve_production_task_product_lineage(bom.product_line)

TUBE_DETAIL_FIELDS = [
    "tube_shape",
    "tube_diameter",
    "tube_thickness",
    "tube_coating_color",
    "coating_unit_area_sqm",
    "purchase_unit_weight_kg",
    "long_material_unit_weight_kg",
    "tube_cut_piece_count",
    "source_purchase_allowance_percent",
    "purchase_allowance_mode",
    "purchase_allowance_rule",
    "purchase_allowance_custom_bar_count",
    "source_raw_bar_length_m",
]

TUBE_CALCULATED_FIELDS = [
    "tube_cut_length_m",
    "long_material_unit_weight_kg",
    "tube_unit_weight_kg",
    "long_material_total_weight_kg",
]

HARDWARE_DETAIL_FIELDS = [
    "source_raw_material_id",
    "hardware_material_number",
    "hardware_color",
    "hardware_flow_unit",
    "unit_material_weight_kg",
    "powder_coating_color",
    "powder_coating_unit_area_sqm",
]

PLASTIC_DETAIL_FIELDS = [
    "source_raw_material_id",
    "plastic_material_number",
    "plastic_color",
]

PACKAGING_DETAIL_FIELDS = [
    "source_packaging_material_id",
    "packaging_material_number",
    "packaging_color",
    "units_per_box",
]

CUTTING_DETAIL_FIELDS = [
    "source_cutting_material_id",
    "cutting_material_number",
    "cutting_item_type",
    "cutting_item_type_display",
    "cutting_category",
    "cutting_color",
]

AUXILIARY_DETAIL_FIELDS = [
    "source_accessory_product_name_id",
    "source_accessory_specification_id",
    "source_accessory_color_id",
    "source_accessory_material_id",
    "accessory_color",
]

FABRIC_DETAIL_FIELDS = [
    "source_fabric_material_id",
    "source_fabric_specification_id",
    "source_fabric_width_id",
    "source_product_color_id",
    "fabric_width",
    "fabric_color_card",
    "fabric_color_code",
    "fabric_color_name",
]

REFERENCE_ID_FIELDS = {
    "source_inventory_material_id",
    "source_raw_material_id",
    "source_accessory_product_name_id",
    "source_accessory_specification_id",
    "source_accessory_color_id",
    "source_accessory_material_id",
    "source_fabric_material_id",
    "source_fabric_specification_id",
    "source_fabric_width_id",
    "source_product_color_id",
    "source_packaging_material_id",
    "source_cutting_material_id",
}

CALCULATION_PRECISION = Decimal("0.0001")
CUT_LENGTH_PRECISION = Decimal("0.01")
WHOLE_NUMBER_PRECISION = Decimal("1")
TUBE_LOSS_FACTOR = Decimal("1.01")


def _tube_specification(line_data):
    shape = line_data.get("tube_shape", "")
    diameter = line_data.get("tube_diameter", "")
    thickness = line_data.get("tube_thickness", "")
    if shape == "圆管" and diameter:
        base = f"Φ{diameter}"
    else:
        base = " ".join(value for value in (shape, diameter) if value)
    return f"{base} × {thickness} mm" if base and thickness else base or thickness


def _decimal_value(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        result = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def _rounded_integer_value(value):
    parsed = _decimal_value(value)
    if parsed is None:
        return None
    try:
        return parsed.quantize(WHOLE_NUMBER_PRECISION, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def _rounded_integer_text(value):
    rounded = _rounded_integer_value(value)
    if rounded is None:
        return str(value or "").strip()
    return format(rounded, "f")


def _calculation_text(value, precision=CALCULATION_PRECISION, keep_trailing_zeros=False):
    if value is None:
        return ""
    try:
        rounded = value.quantize(precision, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return ""
    text = format(rounded, "f")
    return text if keep_trailing_zeros else text.rstrip("0").rstrip(".") or "0"


def _tube_calculations(line_data, product_quantity, *, calculation_version=3):
    total_consumption = cut_length = branch_count = None
    try:
        plan = pipe_plan(cutting_length_mm=line_data.get("length_value"),
                         pieces_per_product=line_data.get("unit_consumption"),
                          pieces_per_bar=line_data.get("tube_cut_piece_count"), order_quantity=product_quantity,
                          calculation_version=calculation_version,
                          source_purchase_allowance_percent=line_data.get("source_purchase_allowance_percent"),
                          source_raw_bar_length_m=line_data.get("source_raw_bar_length_m"),
                          purchase_allowance_mode=line_data.get("purchase_allowance_mode"),
                          purchase_allowance_rule=line_data.get("purchase_allowance_rule"),
                          purchase_allowance_custom_bar_count=line_data.get("purchase_allowance_custom_bar_count"))
        total_consumption = Decimal(plan["demand_pieces"])
        cut_length = Decimal(plan["raw_bar_length_m"])
        branch_count = Decimal(plan["suggested_bar_count"])
    except MaterialFlowValueError:
        # 导入/旧草稿缺参时留空，保存和确认由统一校验报告具体错误。
        total_consumption = cut_length = branch_count = None

    return {
        "total_consumption": _calculation_text(total_consumption),
        "branch_count": _calculation_text(branch_count),
    }, {
        "tube_cut_length_m": _calculation_text(
            cut_length,
            precision=CUT_LENGTH_PRECISION,
            keep_trailing_zeros=True,
        ),
    }


def _editable_model_values(line_data, section_type, product_quantity, *, existing_line=None, section_title=""):
    values = {field: line_data[field] for field in EDITABLE_LINE_FIELDS if field in line_data}
    if section_title.strip() == "裁剪明细":
        for field in ("unit_consumption", "total_consumption", "purchase_consumption"):
            values.pop(field, None)
    tube_fields = ("tube_shape", "tube_diameter", "tube_thickness")
    source_id = line_data.get("source_inventory_material_id")
    # 当前完整参数决定显示规格；仅传来源 ID 的历史调用仍保留原快照。
    if section_type == "PROFILE" and any(field in line_data for field in tube_fields) and (
        not source_id or all(line_data.get(field) for field in tube_fields)
    ):
        values["specification"] = _tube_specification(line_data)
    calculated_raw_values = {}
    if section_type == "PROFILE":
        values["unit"] = "根"
        calculated_values, calculated_raw_values = _tube_calculations(line_data, product_quantity)
        values.update(calculated_values)
    return values, calculated_raw_values


def _merged_raw_values(existing_values, line_data, section_type, section_title, calculated_values):
    values = dict(existing_values or {})
    if section_title.strip() == "裁剪明细":
        values.pop("purchase_required", None)
    elif "purchase_required" in line_data:
        if line_data["purchase_required"] is False or "purchase_required" in values:
            values["purchase_required"] = line_data["purchase_required"]
    if "source_inventory_material_id" in line_data:
        source_id = line_data["source_inventory_material_id"]
        values["source_inventory_material_id"] = str(source_id) if source_id else ""
    if section_type == "PROFILE":
        from .tube_metrics import supports_tube_metrics
        if values.get("workbook_pipe_allocation_pending") and any(
            line_data.get(key) not in (None, "") and str(line_data[key]) != str(values.get(key, ""))
            for key in ("purchase_allowance_mode", "purchase_allowance_rule", "purchase_allowance_custom_bar_count")
        ):
            values.pop("workbook_pipe_fixed_quantity", None)
            values.pop("workbook_pipe_allocation_pending", None)
        if values.get("purchase_allowance_mode") and line_data.get("purchase_allowance_mode") == "":
            raise ValidationError({"sections": "已启用的采购余量不能清空模式；无需余量请选择不加余量。"})
        if "manual_tube_metrics" in line_data:
            values["tube_metrics_manual"] = line_data["manual_tube_metrics"]
        tube_shape = line_data.get("tube_shape", values.get("tube_shape", values.get("E", "")))
        automatic_metrics = supports_tube_metrics(tube_shape) and values.get("tube_metrics_manual") is not True
        if not automatic_metrics and values.get("tube_formula_snapshot") and "long_material_unit_weight_kg" not in line_data:
            # 切换手填时不能把旧公式的长料重量当作已核实的手工输入。
            values["long_material_unit_weight_kg"] = ""
            values["long_material_total_weight_kg"] = ""
        if line_data.get("pipe_source_sync_pending"):
            values["pipe_source_sync_pending"] = True
        for field in TUBE_DETAIL_FIELDS:
            if automatic_metrics and field in {"coating_unit_area_sqm", "purchase_unit_weight_kg", "long_material_unit_weight_kg"}:
                continue
            if field in line_data:
                values[field] = (
                    str(line_data[field]).strip()
                    if field == "tube_cut_piece_count"
                    else line_data[field]
                )
        if values.get("purchase_allowance_mode") == "AUTO" and values.get("purchase_allowance_rule") == "CUSTOM":
            values.pop("purchase_allowance_rule")
        if values.get("purchase_allowance_rule") != "CUSTOM":
            values.pop("purchase_allowance_custom_bar_count", None)
        for field in TUBE_CALCULATED_FIELDS:
            if field in calculated_values:
                values[field] = calculated_values[field]
    if section_type == BomSectionType.ACCESSORY and section_title.strip() == "五金件":
        for field in HARDWARE_DETAIL_FIELDS:
            if field in line_data:
                value = line_data[field]
                values[field] = str(value) if field == "source_raw_material_id" and value else (value or "")
    elif section_type == BomSectionType.ACCESSORY and section_title.strip() == "塑料件类":
        detail_fields = PLASTIC_DETAIL_FIELDS
        for field in detail_fields:
            if field in line_data:
                value = line_data[field]
                values[field] = str(value) if field in REFERENCE_ID_FIELDS and value else (value or "")
    elif section_type == BomSectionType.ACCESSORY and section_title.strip() == "包材类":
        for field in PACKAGING_DETAIL_FIELDS:
            if field in line_data:
                value = line_data[field]
                values[field] = str(value) if field in REFERENCE_ID_FIELDS and value else (value or "")
    elif section_type == BomSectionType.FABRIC and section_title.strip() == "辅料类":
        for field in AUXILIARY_DETAIL_FIELDS:
            if field in line_data:
                value = line_data[field]
                values[field] = str(value) if field in REFERENCE_ID_FIELDS and value else (value or "")
    elif section_type == BomSectionType.FABRIC and section_title.strip() == "面料类":
        if line_data.get("fabric_source_sync_pending"):
            values["fabric_source_sync_pending"] = True
        for field in FABRIC_DETAIL_FIELDS:
            if field in line_data:
                value = line_data[field]
                values[field] = str(value) if field in REFERENCE_ID_FIELDS and value else (value or "")
    elif section_type == BomSectionType.FABRIC and section_title.strip() == "裁剪明细":
        for field in CUTTING_DETAIL_FIELDS:
            if field in line_data:
                value = line_data[field]
                values[field] = str(value) if field in REFERENCE_ID_FIELDS and value else (value or "")
    return values


def _display_quantity(value):
    text = format(Decimal(value), ",f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _quantity_snapshot(product_line, source_quantity):
    order_quantity = Decimal(product_line.quantity)
    breakdowns = product_batch_breakdowns(product_line.production_task)
    return order_quantity, compare_batches(breakdowns, product_line.pk, order_quantity, source_quantity)


PREVIEW_LINE_LIMIT = 10


def _normalized_header(value):
    return str(value or "").replace("\n", "").replace(" ", "").replace("（", "(").replace("）", ")").lower()


def _source_value_by_header(section, line, aliases):
    normalized_aliases = tuple(_normalized_header(alias) for alias in aliases)
    for column, header in (section.get("headers") or {}).items():
        normalized = _normalized_header(header)
        if normalized and any(alias == normalized or alias in normalized for alias in normalized_aliases):
            return str((line.get("raw_values") or {}).get(column, "") or "")
    return ""


def _safe_preview_sections(plan):
    """只返回新建页需要的白名单字段，避免原始单元格和公式进入预览接口。"""
    remaining = PREVIEW_LINE_LIMIT
    display_line_number = 0
    sections = []
    for section in plan["sections"]:
        preview_rows = []
        for line in section["lines"]:
            if remaining <= 0:
                break
            display_line_number += 1
            remaining -= 1
            material_name = _source_value_by_header(
                section,
                line,
                ("物料名称", "材料名称", "配件名称", "裁片名称"),
            ) or str(line.get("part_name") or line.get("raw_material") or line.get("material") or "")
            preview_rows.append(
                {
                    "line_number": display_line_number,
                    "source_row_number": line.get("source_row_number"),
                    "material_category": str(line.get("category") or section["title"] or ""),
                    "material_code": _source_value_by_header(
                        section,
                        line,
                        ("物料编码", "物料编号", "材料编码", "材料编号", "配件编号", "原料编号"),
                    ),
                    "material_name": material_name,
                    "specification": str(line.get("specification") or ""),
                    "unit": str(line.get("unit") or ""),
                    "unit_consumption": str(line.get("unit_consumption") or ""),
                    "section": str(section["title"] or ""),
                    "notes": str(line.get("notes") or ""),
                }
            )
        sections.append(
            {
                "section_type": section["section_type"],
                "title": section["title"],
                "line_count": section["line_count"],
                "preview_rows": preview_rows,
            }
        )
    return sections


def preview_imported_bom(uploaded_file, actor_employee, product_line, *, color_request=None):
    prepared = prepare_bom_upload(uploaded_file)
    try:
        if color_request is not None:
            from .workbook_color_drafts import preview_colors

            preview = preview_colors(color_request, product_line, prepared)
            if preview is not None:
                return {"color_plan": preview}
        plan = parse_bom_workbook(prepared.temporary_path, prepared.original_name, product_line=product_line)
        apply_workbook_policy(plan, product_line)
        identity_errors = validate_workbook_identity(plan, product_line)
        name_warning = workbook_product_name_warning(plan, product_line)
        maintenance = match_maintenance_configuration(plan)
        order_quantity, comparison = _quantity_snapshot(product_line, plan["source_quantity"])
        return {
            "file_name": plan["original_name"],
            "sheet_name": plan["sheet_name"],
            "sheet_number": plan["sheet_number"],
            "metadata": plan["metadata"],
            "section_count": plan["section_count"],
            "line_count": plan["line_count"],
            "preview_limit": PREVIEW_LINE_LIMIT,
            "preview_row_count": min(plan["line_count"], PREVIEW_LINE_LIMIT),
            "has_more_preview_rows": plan["line_count"] > PREVIEW_LINE_LIMIT,
            "sections": _safe_preview_sections(plan),
            "calculation_summary": plan["calculation_summary"],
            "component_structure": imported_component_structure(plan),
            "maintenance": maintenance,
            "identity_errors": identity_errors,
            "identity_warnings": [name_warning] if name_warning else [],
            "quantity": {
                "order_quantity": order_quantity,
                "source_quantity": plan["source_quantity"],
                "batch_quantity": comparison.total,
                "difference": comparison.difference,
                "requires_confirmation": any(
                    value is not None and Decimal(value) != order_quantity
                    for value in (plan["source_quantity"], comparison.total)
                ),
            },
        }
    except BomWorkbookError as exc:
        raise ValidationError({"workbook": str(exc)}) from exc
    finally:
        prepared.cleanup()


def _next_version(product_line):
    latest = (
        Bom.objects.select_for_update()
        .filter(product_line=product_line)
        .aggregate(latest=Max("version_number"))["latest"]
    )
    deleted_versions = AuditLog.objects.filter(
        object_type="BOM", context_type="PRODUCTION_TASK", context_id=product_line.production_task_id,
        action="DELETE", before_data__product_line_id=str(product_line.pk),
    ).values_list("before_data__version_number", flat=True)
    return max(latest or 0, max(deleted_versions, default=0)) + 1


def _bom_number():
    return next_business_number("BOM")


def _create_sections(bom, plan, *, defer_import_material_matching=False, request=None):
    from .workbook_catalog import WorkbookCatalogMatcher

    matcher = WorkbookCatalogMatcher(request) if request and not defer_import_material_matching else None
    for section_index, section_data in enumerate(plan["sections"], start=1):
        section = BomSection.objects.create(
            bom=bom,
            line_number=section_index,
            section_type=section_data["section_type"],
            title=section_data["title"],
            source_title_row=section_data["source_title_row"],
            source_header_row=section_data["source_header_row"],
            headers=section_data["headers"],
            calculation_rows=section_data["calculation_rows"],
        )
        BomLine.objects.bulk_create(
            [
                BomLine(section=section, line_number=line_index, **line_data)
                for line_index, line_data in enumerate(section_data["lines"], start=1)
            ]
        )

    link_workbook_components(bom)
    for line in BomLine.objects.filter(section__bom=bom).select_related("section", "parent_part"):
        if defer_import_material_matching:
            line.raw_values = {**line.raw_values, "import_material_matching_deferred": True}
        else:
            validate_workbook_pipe_shape(line)
        apply_line_quantities(line, bom.order_quantity, tolerate_legacy=True, recalculate_pipe=True,
                              recalculate_tube_metrics=True)
        if matcher and "workbook_source_title" in line.raw_values:
            matcher.match(line)
        if (line.section.section_type == BomSectionType.PROFILE and line_pipe_identity(line)
                and not defer_import_material_matching and not line.raw_values.get("purchase_allowance_mode")
                and line.raw_values.get("source_purchase_allowance_percent") in (None, "")
                and not line.raw_values.get("workbook_pipe_fixed_quantity")):
            set_pipe_allowance_default(line)
            apply_line_quantities(line, bom.order_quantity, tolerate_legacy=True)
        line.save()


def _copy_sections(bom, source_bom, *, preserve_tube_formula=False):
    copied_by_source = {}
    links = []
    part_links = []
    for section_data in source_bom.sections.prefetch_related("lines__images").all():
        section = BomSection.objects.create(
            bom=bom,
            line_number=section_data.line_number,
            section_type=section_data.section_type,
            title=section_data.title,
            source_title_row=section_data.source_title_row,
            source_header_row=section_data.source_header_row,
            headers=section_data.headers,
            calculation_rows=section_data.calculation_rows,
        )
        fields = [
            field.name for field in BomLine._meta.fields
            if field.name not in {"id", "section", "created_at", "updated_at", "component_identity", "fabric_source_line", "parent_part"}
        ]
        source_lines = list(section_data.lines.all())
        copied_lines = BomLine.objects.bulk_create(
            [BomLine(section=section, component_identity=line.component_identity if bom.product_line_id == source_bom.product_line_id else uuid4(),
                     **{field: getattr(line, field) for field in fields}) for line in source_lines]
        )
        for source_line, copied_line in zip(source_lines, copied_lines):
            copied_by_source[source_line.pk] = copied_line
            links.append((source_line.fabric_source_line_id, copied_line))
            part_links.append((source_line.parent_part_id, copied_line))
            if bom.product_line_id != source_bom.product_line_id and "workbook_quantity" in copied_line.raw_values:
                # 跨产品复制只沿用工艺单耗；已确认的行基数和采购总量属于原单。
                copied_line.raw_values = dict(copied_line.raw_values)
                copied_line.raw_values.pop("workbook_quantity")
                copied_line.source_order_quantity = copied_line.total_consumption = copied_line.total_purchase_quantity = ""
                copied_line.budget_quantity = ""
            if bom.product_line_id != source_bom.product_line_id and per_unit_import(source_line):
                # 复制至其他产品时仅沿用单耗。分包装的适用件数、装箱依据须重新核定。
                copied_line.raw_values = dict(copied_line.raw_values)
                copied_line.raw_values.pop("units_per_box", None)
                old = source_line.raw_values["workbook_quantity"]
                if old["source_order_quantity"] != old["product_quantity"]:
                    copied_line.unit_consumption = ""
                copied_line.source_order_quantity = str(bom.order_quantity)
                copied_line.raw_values["workbook_quantity"] = unit_evidence(
                    copied_line.unit, copied_line.unit_consumption, bom.order_quantity, bom.order_quantity)
            if (bom.product_line_id != source_bom.product_line_id and section.section_type == BomSectionType.PROFILE
                    and line_pipe_identity(copied_line) and not copied_line.raw_values.get("workbook_pipe_fixed_quantity")
                    and (copied_line.raw_values.get("purchase_allowance_mode")
                         or copied_line.raw_values.get("source_purchase_allowance_percent") in (None, ""))):
                copied_line.raw_values = dict(copied_line.raw_values)
                set_pipe_allowance_default(copied_line)
            apply_line_quantities(copied_line, bom.order_quantity, tolerate_legacy=True, recalculate_pipe=True,
                                  recalculate_tube_metrics=not preserve_tube_formula)
            copied_line.save()
        BomLineImage.objects.bulk_create(
            [
                BomLineImage(
                    bom_line=copied_line,
                    business_file_id=image.business_file_id,
                    position=image.position,
                )
                for source_line, copied_line in zip(source_lines, copied_lines)
                for image in source_line.images.all()
            ]
        )

    for source_id, line in links:
        if source_id:
            if source_id not in copied_by_source:
                raise ValidationError({"source_bom_id": "来源 BOM 的裁片面料关联不完整，请先修正。"})
            line.fabric_source_line = copied_by_source[source_id]
            line.save(update_fields=["fabric_source_line"])
    for source_id, line in part_links:
        if source_id:
            if source_id not in copied_by_source:
                raise ValidationError({"source_bom_id": "来源 BOM 的部位组成不完整，请先修正。"})
            line.parent_part = copied_by_source[source_id]
            apply_line_quantities(line, bom.order_quantity)
            line.save()
    validate_component_parts(list(copied_by_source.values()))



def create_bom(
    *,
    product_line,
    creation_method,
    actor_employee,
    uploaded_file=None,
    source_bom=None,
    quantity_difference_reason="",
    request=None,
    link_source=False,
    preserve_tube_formula=False,
    defer_import_material_matching=False,
    import_draft=None,
):
    if defer_import_material_matching and creation_method != BomCreationMethod.IMPORT:
        raise ValidationError({"defer_import_material_matching": "只有 Excel 导入 BOM 可以暂缓物料匹配。"})
    prepared = None
    persisted_path = None
    plan = None
    maintenance = {"matched_count": 0, "unmatched_count": 0, "unmatched_values": []}
    source_quantity = None
    source_file = None
    try:
        if import_draft is not None:
            # 只有导入计划服务会传入已展开并完成版本核对的内部对象。
            if (creation_method != BomCreationMethod.IMPORT or uploaded_file or source_bom
                    or import_draft.product_id != str(product_line.pk)):
                raise ValidationError({"plan": "计划和目标产品行不一致。"})
            plan = import_draft.header
            source_quantity = plan["source_quantity"]
        elif creation_method == BomCreationMethod.IMPORT:
            if uploaded_file is None:
                raise ValidationError({"workbook": "请选择 BOM Excel 文件。"})
            prepared = prepare_bom_upload(uploaded_file)
            try:
                plan = parse_bom_workbook(prepared.temporary_path, prepared.original_name, product_line=product_line)
            except BomWorkbookError as exc:
                raise ValidationError({"workbook": str(exc)}) from exc
            apply_workbook_policy(plan, product_line)
            identity_errors = validate_workbook_identity(plan, product_line)
            if identity_errors:
                raise ValidationError({"workbook": identity_errors})
            name_warning = workbook_product_name_warning(plan, product_line)
            if name_warning:
                plan["metadata"]["product_name_warning"] = name_warning
            maintenance = match_maintenance_configuration(plan)
            source_quantity = plan["source_quantity"]
        elif creation_method == BomCreationMethod.COPY:
            if source_bom is None:
                raise ValidationError({"source_bom_id": "请选择要复制的历史 BOM。"})
            source_quantity = source_bom.source_quantity
            maintenance = {
                "matched_count": source_bom.maintenance_match_count,
                "unmatched_count": source_bom.maintenance_unmatched_count,
                "unmatched_values": source_bom.maintenance_unmatched_values,
            }
        elif creation_method != BomCreationMethod.BLANK:
            raise ValidationError({"creation_method": "BOM 建立方式不正确。"})

        with transaction.atomic():
            ProductionTask.objects.select_for_update().get(pk=product_line.production_task_id)
            locked_product_line = (
                product_line.__class__.objects.select_for_update()
                .select_related("production_task")
                .get(pk=product_line.pk)
            )
            version_number = _next_version(locked_product_line)
            order_quantity, comparison = _quantity_snapshot(locked_product_line, source_quantity)
            if prepared is not None:
                source_file, persisted_path = persist_prepared_bom_upload(prepared, actor_employee)
                prepared = None

            section_count = plan["section_count"] if plan else (source_bom.section_count if source_bom else 1)
            line_count = plan["line_count"] if plan else (source_bom.line_count if source_bom else 0)
            # 新导入只由服务端标记，复制沿用来源。历史 IMPORT 不因创建方式被追溯加锁。
            metadata = new_bom_source_metadata(plan["metadata"] if plan else (source_bom.source_metadata if source_bom else {}))
            if creation_method == BomCreationMethod.IMPORT:
                metadata["import_plan_draft"] = True
            bom = Bom.objects.create(
                bom_number=_bom_number(),
                production_task=locked_product_line.production_task,
                product_line=locked_product_line,
                version_number=version_number,
                creation_method=creation_method,
                status=BomStatus.PENDING_CONFIRMATION,
                copied_from=source_bom if creation_method == BomCreationMethod.COPY or link_source else None,
                product=locked_product_line.product,
                product_catalog_id=locked_product_line.product_catalog_id,
                product_selection_snapshot=locked_product_line.product_selection_snapshot,
                product_category=(
                    locked_product_line.product_category
                    or (locked_product_line.product.category if locked_product_line.product_id else None)
                ),
                product_unit=locked_product_line.unit,
                product_color=locked_product_line.product_color,
                product_unit_code_snapshot=locked_product_line.unit_code,
                product_unit_name_snapshot=locked_product_line.unit_name,
                product_color_name_snapshot=locked_product_line.color_name_snapshot,
                product_color_code_snapshot=locked_product_line.color_code_snapshot,
                product_color_card_snapshot=locked_product_line.color_card_snapshot,
                product_number_snapshot=locked_product_line.product_number_snapshot,
                product_code_snapshot=locked_product_line.product_code_snapshot,
                item_number_snapshot=locked_product_line.item_number_snapshot,
                product_name_snapshot=locked_product_line.product_name_snapshot,
                specification_snapshot=locked_product_line.specification_snapshot,
                material_snapshot=locked_product_line.material_snapshot,
                product_category_snapshot=(
                    locked_product_line.product_selection_snapshot.get("category_name", "")
                    if locked_product_line.product_catalog_id or is_product_entry_snapshot(locked_product_line.product_selection_snapshot) else
                    locked_product_line.product.category.category_name
                    if locked_product_line.product_id and locked_product_line.product and locked_product_line.product.category_id
                    else ""
                ),
                order_quantity=order_quantity,
                source_quantity=source_quantity,
                batch_quantity=comparison.total,
                quantity_difference=comparison.difference,
                quantity_difference_reason=(quantity_difference_reason or "").strip(),
                source_file=source_file,
                source_sheet_name=plan["sheet_name"] if plan else (source_bom.source_sheet_name if source_bom else ""),
                source_original_name=plan["original_name"] if plan else (source_bom.source_original_name if source_bom else ""),
                source_metadata=metadata,
                calculation_summary={
                    **(plan["calculation_summary"] if plan else (source_bom.calculation_summary if source_bom else {})),
                    BREAKDOWN_KEY: comparison.snapshot(),
                },
                maintenance_match_count=maintenance["matched_count"],
                maintenance_unmatched_count=maintenance["unmatched_count"],
                maintenance_unmatched_values=maintenance["unmatched_values"],
                section_count=section_count,
                line_count=line_count,
                created_by_employee=actor_employee,
                updated_by_employee=actor_employee,
            )
            # 计划草稿始终独立。暂停确认期间，Excel 及其复制件也不复用产品核对、联动其他款。
            independent_draft = import_draft is not None or (is_import_draft(bom) and import_confirmation_paused())
            if not independent_draft:
                _reuse_confirmed_product_review(bom, actor_employee=actor_employee, request=request)
            if import_draft is not None:
                import_draft.persist(bom)
            elif plan:
                _create_sections(bom, plan, defer_import_material_matching=defer_import_material_matching, request=request)
            elif source_bom:
                _copy_sections(bom, source_bom, preserve_tube_formula=preserve_tube_formula)
            else:
                BomSection.objects.create(
                    bom=bom,
                    line_number=1,
                    section_type="PROFILE",
                    title="管材类",
                )
            if import_draft is None and (plan or source_bom):
                refresh_saved_pipe_allowances(bom)
            if not independent_draft:
                refresh_last_pipe_draft(bom)
            AuditLog.objects.create(
                actor_employee=actor_employee,
                actor_employee_code_snapshot=getattr(actor_employee, "employee_code", "") if actor_employee else "",
                actor_name_snapshot=getattr(actor_employee, "display_name", "") if actor_employee else "",
                object_type="BOM",
                object_id=bom.pk,
                context_type="PRODUCTION_TASK",
                context_id=bom.production_task_id,
                action="CREATE",
                before_data={},
                after_data={
                    "bom_number": bom.bom_number,
                    "creation_method": bom.creation_method,
                    "section_count": bom.section_count,
                    "line_count": bom.line_count,
                    "quantity_difference_reason": bom.quantity_difference_reason,
                },
                request_id=getattr(request, "request_id", None) if request else None,
                ip_address=request.META.get("REMOTE_ADDR") if request else None,
                user_agent=(request.META.get("HTTP_USER_AGENT", "")[:500] if request else ""),
                occurred_at=timezone.now(),
            )
            expire_task_bom_events(bom.production_task_id)
            return bom
    except Exception:
        if persisted_path and Path(persisted_path).exists():
            Path(persisted_path).unlink()
        raise
    finally:
        if prepared is not None:
            prepared.cleanup()


def _product_writeback_snapshot(instance, fields):
    result = {"id": str(instance.pk)}
    for name in fields:
        value = getattr(instance, name)
        result[name] = str(value) if name.endswith("_id") and value is not None else value
    return result


def _reuse_confirmed_product_review(bom, *, actor_employee, request):
    """同一销售明细的后续批次只复用完全一致的首次确认信息，不按产品 ID 跨单匹配。"""
    line = bom.product_line
    if not line.sales_order_delivery_batch_line_id or not (bom.product_catalog_id or (bom.product_id and bom.product_color_id)):
        return
    sales_line_id = line.sales_order_delivery_batch_line.sales_order_line_id
    previous = AuditLog.objects.filter(
        object_type="BOM", action="CONFIRM_PRODUCT",
        after_data__sales_order_line_id=str(sales_line_id),
        after_data__writeback_scope="FIRST_CONFIRMATION",
    ).order_by("occurred_at", "id").first()
    if previous is None:
        return
    confirmed = previous.after_data.get("targets", {}).get("sales_order_line", {})
    fields = {
        "product_catalog_id": "product_catalog_id", "product_selection_snapshot": "product_selection_snapshot",
        "product_id": "product_id", "product_category_id": "product_category_id",
        "product_unit_id": "product_unit_id", "product_color_id": "product_color_id",
        "product_number_snapshot": "product_number_snapshot", "product_code_snapshot": "product_code_snapshot",
        "item_number_snapshot": "item_number_snapshot", "product_name_snapshot": "product_name_snapshot",
        "specification_snapshot": "specification_snapshot", "material_snapshot": "material_snapshot",
        "product_unit_code_snapshot": "unit_code_snapshot", "product_color_name_snapshot": "customer_color_snapshot",
    }
    current = _product_writeback_snapshot(bom, fields)
    if any(source not in confirmed or current[target] != confirmed[source] for target, source in fields.items()):
        return
    bom.product_information_confirmed_at = previous.occurred_at
    bom.product_information_confirmed_by_employee_id = previous.actor_employee_id
    bom.save(update_fields=["product_information_confirmed_at", "product_information_confirmed_by_employee"])
    write_audit_log(
        object_type="BOM", object_id=bom.pk, action="REUSE_PRODUCT_REVIEW",
        context_type="PRODUCTION_TASK", context_id=bom.production_task_id,
        actor_employee=actor_employee,
        after_data={"sales_order_line_id": str(sales_line_id), "confirmation_log_id": str(previous.pk)},
        request=request,
    )


@transaction.atomic
def confirm_bom_product(*, bom, product, product_color, color_code, actor_employee, material=None, new_product=None, product_catalog_id=None, product_selection=None, request=None):
    """保存当前 BOM 的产品核对；上游回写只由确认 BOM 触发。"""
    ProductionTask.objects.select_for_update().get(pk=bom.production_task_id)
    locked_bom = (
        Bom.objects.select_for_update(of=("self",))
        .get(pk=bom.pk)
    )
    if request is not None:
        require_matching_etag(request, locked_bom)
    has_entry = product_selection is not None and "draft" in product_selection
    if (product_catalog_id or has_entry) and (product is not None or new_product is not None):
        raise ValidationError({"product_catalog_id": "新产品与旧产品不能同时关联。"})
    if new_product is not None:
        raise ValidationError({"new_product": "请使用逐项选填的产品信息；新产品仅在最终确认 BOM 时建档。"})
    if product_catalog_id or has_entry:
        catalog, snapshot = resolve_bom_product_selection(
            product_catalog_id, product_selection,
            existing_catalog_id=locked_bom.product_catalog_id,
            existing_snapshot=locked_bom.product_selection_snapshot,
        )
        values = _catalog_product_values(catalog, snapshot)
    else:
        values = _legacy_confirmed_product_values(locked_bom, product, product_color, color_code, material)
    snapshot_fields = [f"{key}_id" if key in {"product", "product_catalog", "product_category", "product_unit", "product_color"} else key for key in values]
    before = _product_writeback_snapshot(locked_bom, snapshot_fields)
    for key, value in values.items():
        setattr(locked_bom, key, value)
    locked_bom.product_information_confirmed_at = timezone.now()
    locked_bom.product_information_confirmed_by_employee = actor_employee
    locked_bom.updated_by_employee = actor_employee
    locked_bom.save(update_fields=[*values, "product_information_confirmed_at", "product_information_confirmed_by_employee", "updated_by_employee", "updated_at"])
    write_audit_log(
        object_type="BOM", object_id=locked_bom.pk,
        context_type="PRODUCTION_TASK", context_id=locked_bom.production_task_id,
        action="REVIEW_PRODUCT", actor_employee=actor_employee, before_data=before,
        after_data=_product_writeback_snapshot(locked_bom, snapshot_fields), request=request,
    )
    if before != _product_writeback_snapshot(locked_bom, snapshot_fields):
        expire_task_bom_events(locked_bom.production_task_id, force=True)
    return locked_bom


def _catalog_product_values(catalog, snapshot):
    return {
        "product": None, "product_catalog": catalog, "product_selection_snapshot": snapshot,
        "product_category": None, "product_color": None,
        "product_unit_id": snapshot["unit_id"], "product_number_snapshot": "",
        "product_code_snapshot": snapshot["product_code"], "item_number_snapshot": snapshot["item_number"],
        "product_name_snapshot": snapshot["name"], "specification_snapshot": snapshot["specification"],
        "product_category_snapshot": snapshot["category_name"], "material_snapshot": snapshot["material"],
        "product_unit_code_snapshot": snapshot["unit_code"], "product_unit_name_snapshot": snapshot["unit_name"],
        "product_color_name_snapshot": snapshot["color_name"],
        "product_color_code_snapshot": "", "product_color_card_snapshot": "",
    }


def _legacy_confirmed_product_values(locked_bom, product, product_color, color_code, material):
    if (product is not None and product.pk == locked_bom.product_id and product_color is None
            and locked_bom.has_pending_legacy_product_color):
        if product.status != "ACTIVE" or product.archived_at:
            raise ValidationError({"product_id": "请选择有效的成品档案。"})
        if color_code and color_code.strip() != locked_bom.product_color_code_snapshot.strip():
            raise ValidationError({"color_code": "修改原色号时请明确选择对应色卡。"})
        return {
            "product": product, "product_color_name_snapshot": locked_bom.product_color_name_snapshot,
            "material_snapshot": locked_bom.material_snapshot if material is None else material,
        }
    if not product or not product_color:
        raise ValidationError({"product": "必须选择正式产品和颜色。"})
    if product.status != "ACTIVE" or product.archived_at or product_color.status != "ACTIVE" or product_color.archived_at:
        raise ValidationError({"product": "产品和颜色必须为有效的维护记录。"})
    normalized_color_code = str(color_code or product_color.color_code or "").strip()
    if normalized_color_code != str(product_color.color_code or "").strip():
        raise ValidationError({"color_code": "颜色色号与所选颜色主数据不一致。"})
    return {
        "product_catalog": None, "product_selection_snapshot": {},
        "product": product, "product_category": product.category,
        "product_unit": product.unit, "product_color": product_color,
        "product_number_snapshot": product.product_number,
        "product_code_snapshot": product.product_code,
        "item_number_snapshot": product.product_item.item_number,
        "product_name_snapshot": product.product_name,
        "specification_snapshot": product.specification,
        "product_category_snapshot": product.category.category_name,
        "material_snapshot": locked_bom.material_snapshot if material is None else material,
        "product_unit_code_snapshot": product.unit.unit_code,
        "product_unit_name_snapshot": product.unit.unit_name,
        "product_color_name_snapshot": product_color.color_name,
        "product_color_code_snapshot": normalized_color_code,
        "product_color_card_snapshot": product_color.color_card,
    }


def _writeback_confirmed_bom_product(*, locked_bom, actor_employee, request):
    """仅在 verify_bom 的事务内使用已核对快照回写具体来源明细。"""
    from apps.production_tasks.models import ProductionTaskProduct

    if AuditLog.objects.filter(object_type="BOM", object_id=locked_bom.pk, action="CONFIRM_PRODUCT").exists():
        return locked_bom
    task = locked_bom.production_task
    product = locked_bom.product
    product_color = locked_bom.product_color
    normalized_color_code = locked_bom.product_color_code_snapshot
    locked_line = (
        ProductionTaskProduct.objects.select_for_update(of=("self",))
        .select_related(
            "production_task",
            "unit",
            "currency",
        )
        .get(pk=locked_bom.product_line_id)
    )

    # 同一生产任务产品只允许第一份已确认 BOM 回写上游；后续 BOM 仍保存自身确认结果，
    # 但不能覆盖已经确认过的销售、报价和询盘信息。
    has_prior_confirmed_bom = Bom.objects.filter(
        product_line_id=locked_line.pk,
        status=BomStatus.VERIFIED,
    ).exclude(pk=locked_bom.pk).exists()
    has_prior_confirmed_bom = has_prior_confirmed_bom or AuditLog.objects.filter(
        object_type="BOM",
        action="CONFIRM_PRODUCT",
        after_data__product_line_id=str(locked_line.pk),
    ).exists()

    before = {
        "product_id": str(locked_line.product_id) if locked_line.product_id else None,
        "product_name": locked_line.product_name_snapshot,
        "specification": locked_line.specification_snapshot,
        "color": locked_line.color_name_snapshot,
        "color_code": locked_line.color_code_snapshot,
    }
    source_line = getattr(locked_line.sales_order_delivery_batch_line, "sales_order_line", None)
    sales_line = None
    quotation_line = None
    inquiry_item = None
    quotation_version = None
    write_quotation = False
    write_inquiry = False
    before_targets = {}
    after_targets = {}
    identity_fields = [
        "product_catalog_id", "product_selection_snapshot",
        "product_id", "product_category_id", "product_color_id", "product_number_snapshot",
        "product_code_snapshot", "item_number_snapshot", "product_name_snapshot",
        "specification_snapshot", "material_snapshot",
    ]
    task_fields = identity_fields + [
        "unit_id", "customer_product_name_snapshot", "customer_specification_snapshot",
        "customer_color_snapshot", "color_card_snapshot", "color_name_snapshot", "color_code_snapshot",
    ]
    sales_fields = identity_fields + [
        "product_unit_id", "unit_code_snapshot", "customer_product_name_snapshot",
        "customer_specification_snapshot", "customer_color_snapshot",
    ]
    quotation_fields = [
        "product_catalog_id", "product_selection_snapshot",
        "product_id", "product_category_id", "product_unit_id", "product_color_id",
        "product_number_snapshot", "product_code_snapshot", "item_number_snapshot",
        "product_description_snapshot", "specification_snapshot", "color_snapshot", "material_snapshot", "unit_code",
    ]
    inquiry_fields = [
        "product_catalog_id", "product_selection_snapshot",
        "product_id", "product_category_id", "product_unit_id", "product_color_id",
        "product_number_snapshot", "product_code_snapshot", "item_number_snapshot",
        "product_description", "specification", "color", "material", "unit_code",
    ]
    bom_fields = identity_fields + ["product_unit_id", "product_category_snapshot", "product_unit_code_snapshot", "product_unit_name_snapshot", "product_color_name_snapshot", "product_color_code_snapshot", "product_color_card_snapshot"]
    before_targets["bom"] = _product_writeback_snapshot(locked_bom, bom_fields)
    if source_line is not None and not has_prior_confirmed_bom:
        # 先锁定并更新销售来源行，再校验生产任务产品行；否则产品替换时
        # ProductionTaskProduct.clean 会看到旧的销售产品 ID 而误判为非法替换。
        SalesOrder.objects.select_for_update().get(pk=source_line.sales_order_id)
        sales_line = (
            SalesOrderLine.objects.select_for_update(of=("self",))
            .select_related("sales_order", "source_quotation_line__quotation_version", "source_quotation_line__source_inquiry_item__inquiry")
            .get(pk=source_line.pk)
        )
        # 不同任务可能来自同一销售明细；在共享来源行锁内决定首次回写权。
        has_prior_confirmed_bom = AuditLog.objects.filter(
            object_type="BOM", action="CONFIRM_PRODUCT",
            after_data__sales_order_line_id=str(sales_line.pk),
            after_data__writeback_scope="FIRST_CONFIRMATION",
        ).exists()
        if has_prior_confirmed_bom:
            sales_line = None

    if sales_line is not None:
        before_targets["sales_order_line"] = _product_writeback_snapshot(sales_line, sales_fields)
        quotation_line = sales_line.source_quotation_line
        if quotation_line is not None:
            from apps.quotations.models import QuotationLine, QuotationVersion

            quotation_version = QuotationVersion.objects.select_for_update().get(pk=quotation_line.quotation_version_id)
            quotation_line = QuotationLine.objects.select_for_update().get(pk=quotation_line.pk)
            write_quotation = not AuditLog.objects.filter(
                object_type="BOM", action="CONFIRM_PRODUCT",
                after_data__quotation_line_id=str(quotation_line.pk),
                after_data__writeback_scope="FIRST_CONFIRMATION",
            ).exists()
            if write_quotation:
                before_targets["quotation_line"] = _product_writeback_snapshot(quotation_line, quotation_fields)
                if quotation_line.source_inquiry_item_id:
                    from apps.inquiries.models import Inquiry, InquiryItem

                    source_item = quotation_line.source_inquiry_item
                    Inquiry.objects.select_for_update().get(pk=source_item.inquiry_id)
                    inquiry_item = InquiryItem.objects.select_for_update().get(pk=source_item.pk)
                    write_inquiry = not AuditLog.objects.filter(
                        object_type="BOM", action="CONFIRM_PRODUCT",
                        after_data__inquiry_item_id=str(inquiry_item.pk),
                        after_data__writeback_scope="FIRST_CONFIRMATION",
                    ).exists()
                    if write_inquiry:
                        before_targets["inquiry_item"] = _product_writeback_snapshot(inquiry_item, inquiry_fields)
        sales_line.product = product
        sales_line.product_catalog_id = locked_bom.product_catalog_id
        sales_line.product_selection_snapshot = locked_bom.product_selection_snapshot
        sales_line.product_category = locked_bom.product_category
        sales_line.product_unit = locked_bom.product_unit
        sales_line.product_color = product_color
        sales_line.product_number_snapshot = locked_bom.product_number_snapshot
        sales_line.product_code_snapshot = locked_bom.product_code_snapshot
        sales_line.item_number_snapshot = locked_bom.item_number_snapshot
        sales_line.product_name_snapshot = locked_bom.product_name_snapshot
        sales_line.specification_snapshot = locked_bom.specification_snapshot
        sales_line.material_snapshot = locked_bom.material_snapshot
        sales_line.unit_code_snapshot = locked_bom.product_unit_code_snapshot
        sales_line.customer_product_name_snapshot = locked_bom.product_name_snapshot
        sales_line.customer_specification_snapshot = locked_bom.specification_snapshot
        sales_line.customer_color_snapshot = locked_bom.product_color_name_snapshot
        sales_line.full_clean()
        sales_line.save(update_fields=[
            "product_catalog", "product_selection_snapshot",
            "product", "product_category", "product_unit", "product_color", "product_number_snapshot",
            "product_code_snapshot", "item_number_snapshot", "product_name_snapshot", "specification_snapshot",
            "material_snapshot", "unit_code_snapshot",
            "customer_product_name_snapshot", "customer_specification_snapshot", "customer_color_snapshot", "updated_at",
        ])
        sales_line.sales_order.updated_at = timezone.now()
        sales_line.sales_order.save(update_fields=["updated_at"])
        after_targets["sales_order_line"] = _product_writeback_snapshot(sales_line, sales_fields)
        locked_line.sales_order_delivery_batch_line.sales_order_line = sales_line

    line_values = {
        "product_catalog_id": locked_bom.product_catalog_id,
        "product_selection_snapshot": locked_bom.product_selection_snapshot,
        "product": product,
        "product_category": locked_bom.product_category,
        "unit": locked_bom.product_unit,
        "product_number_snapshot": locked_bom.product_number_snapshot,
        "product_code_snapshot": locked_bom.product_code_snapshot,
        "item_number_snapshot": locked_bom.item_number_snapshot,
        "material_snapshot": locked_bom.material_snapshot,
        "product_name_snapshot": locked_bom.product_name_snapshot,
        "specification_snapshot": locked_bom.specification_snapshot,
        "customer_product_name_snapshot": locked_bom.product_name_snapshot,
        "customer_specification_snapshot": locked_bom.specification_snapshot,
        "customer_color_snapshot": locked_bom.product_color_name_snapshot,
        "product_color": product_color,
        "color_card_snapshot": locked_bom.product_color_card_snapshot,
        "color_name_snapshot": locked_bom.product_color_name_snapshot,
        "color_code_snapshot": normalized_color_code,
    }
    if not has_prior_confirmed_bom:
        before_targets["production_task_product"] = _product_writeback_snapshot(locked_line, task_fields)
        for field_name, value in line_values.items():
            setattr(locked_line, field_name, value)
        locked_line.full_clean()
        locked_line.save(update_fields=[*line_values.keys(), "updated_at"])
        task.save(update_fields=["updated_at"])
        after_targets["production_task_product"] = _product_writeback_snapshot(locked_line, task_fields)

    after_targets["bom"] = _product_writeback_snapshot(locked_bom, bom_fields)

    if write_quotation:
        quotation_line.product = product
        quotation_line.product_catalog_id = locked_bom.product_catalog_id
        quotation_line.product_selection_snapshot = locked_bom.product_selection_snapshot
        quotation_line.product_category = locked_bom.product_category
        quotation_line.product_unit = locked_bom.product_unit
        quotation_line.product_color = product_color
        quotation_line.product_number_snapshot = locked_bom.product_number_snapshot
        quotation_line.product_code_snapshot = locked_bom.product_code_snapshot
        quotation_line.item_number_snapshot = locked_bom.item_number_snapshot
        quotation_line.product_description_snapshot = locked_bom.product_name_snapshot
        quotation_line.specification_snapshot = locked_bom.specification_snapshot
        quotation_line.color_snapshot = locked_bom.product_color_name_snapshot
        quotation_line.material_snapshot = locked_bom.material_snapshot
        quotation_line.unit_code = locked_bom.product_unit_code_snapshot
        save_bom_product_information(quotation_line)
        quotation_version.save(update_fields=["updated_at"])
        after_targets["quotation_line"] = _product_writeback_snapshot(quotation_line, quotation_fields)

        if write_inquiry:
            inquiry_item.product = product
            inquiry_item.product_catalog_id = locked_bom.product_catalog_id
            inquiry_item.product_selection_snapshot = locked_bom.product_selection_snapshot
            inquiry_item.product_category = locked_bom.product_category
            inquiry_item.product_unit = locked_bom.product_unit
            inquiry_item.product_color = product_color
            inquiry_item.product_number_snapshot = locked_bom.product_number_snapshot
            inquiry_item.product_code_snapshot = locked_bom.product_code_snapshot
            inquiry_item.item_number_snapshot = locked_bom.item_number_snapshot
            inquiry_item.product_description = locked_bom.product_name_snapshot
            inquiry_item.specification = locked_bom.specification_snapshot
            inquiry_item.color = locked_bom.product_color_name_snapshot
            inquiry_item.material = locked_bom.material_snapshot
            inquiry_item.unit_code = locked_bom.product_unit_code_snapshot
            inquiry_item.save(update_fields=[
                "product_catalog", "product_selection_snapshot",
                "product", "product_category", "product_unit", "product_color", "product_number_snapshot",
                "product_code_snapshot", "item_number_snapshot", "product_description", "specification",
                "color", "material", "unit_code", "updated_at",
            ])
            inquiry_item.inquiry.updated_at = timezone.now()
            inquiry_item.inquiry.save(update_fields=["updated_at"])
            after_targets["inquiry_item"] = _product_writeback_snapshot(inquiry_item, inquiry_fields)

    write_audit_log(
        object_type="BOM",
        object_id=locked_bom.pk,
        context_type="PRODUCTION_TASK",
        context_id=locked_bom.production_task_id,
        action="CONFIRM_PRODUCT",
        actor_employee=actor_employee,
        before_data={**before, "targets": before_targets},
        after_data={
            "product_id": str(product.pk) if product else None,
            "product_catalog_id": str(locked_bom.product_catalog_id) if locked_bom.product_catalog_id else None,
            "bom_id": str(locked_bom.pk),
            "bom_version": locked_bom.version_number,
            "product_line_id": str(locked_line.pk),
            "sales_order_line_id": str(sales_line.pk) if sales_line else None,
            "quotation_line_id": str(quotation_line.pk) if write_quotation else None,
            "inquiry_item_id": str(inquiry_item.pk) if write_inquiry else None,
            "writeback_scope": "FIRST_CONFIRMATION" if not has_prior_confirmed_bom else "BOM_ONLY",
            "product_name": locked_bom.product_name_snapshot,
            "specification": locked_bom.specification_snapshot,
            "color": locked_bom.product_color_name_snapshot,
            "color_code": normalized_color_code,
            "targets": after_targets,
        },
        request=request,
    )
    return locked_bom


def _sync_profile_lines_to_order_quantity(bom, *, previous_order_quantity=None):
    for line in BomLine.objects.select_for_update().filter(section__bom=bom).select_related("section"):
        apply_line_quantities(line, bom.order_quantity, tolerate_legacy=True,
                              recalculate_pipe=previous_order_quantity is not None and Decimal(previous_order_quantity) != Decimal(bom.order_quantity))
        if line.section.section_type == "PROFILE":
            _, raw = _tube_calculations({"length_value": line.length_value, "unit_consumption": line.unit_consumption,
                                         "tube_cut_piece_count": (line.raw_values or {}).get("tube_cut_piece_count", ""),
                                         "source_purchase_allowance_percent": (line.raw_values or {}).get("source_purchase_allowance_percent"),
                                         "purchase_allowance_mode": (line.raw_values or {}).get("purchase_allowance_mode"),
                                         "purchase_allowance_rule": (line.raw_values or {}).get("purchase_allowance_rule"),
                                         "purchase_allowance_custom_bar_count": (line.raw_values or {}).get("purchase_allowance_custom_bar_count"),
                                         "source_raw_bar_length_m": (line.raw_values or {}).get("source_raw_bar_length_m")}, bom.order_quantity,
                                        calculation_version=(line.raw_values or {}).get("pipe_plan_version", 2))
            line.raw_values = {**line.raw_values, **raw}
        line.save()
    refresh_saved_pipe_allowances(bom)
    refresh_last_pipe_draft(bom)


@transaction.atomic
def sync_latest_boms_from_order(*, product_line_ids, actor_employee, request):
    """同步发生产品或数量变更的产品行；已校验 BOM 复制为新版本以保留历史。"""
    from apps.production_tasks.models import ProductionTaskProduct

    task_ids = ProductionTaskProduct.objects.filter(pk__in=product_line_ids).values_list("production_task_id", flat=True)
    list(ProductionTask.objects.select_for_update().filter(pk__in=task_ids).order_by("pk"))
    product_lines = (
        ProductionTaskProduct.objects.select_for_update()
        .select_related("production_task")
        .filter(pk__in=product_line_ids)
        .order_by("production_task_id", "line_number", "id")
    )
    synced_boms = []
    for product_line in product_lines:
        latest = (
            Bom.objects.select_for_update()
            .filter(product_line=product_line, archived_at__isnull=True)
            .order_by("-version_number", "-id")
            .first()
        )
        if latest is None:
            continue

        if latest.status == BomStatus.VERIFIED:
            if request is not None and not request.user.has_perm("boms.add_bom"):
                raise PermissionDenied("已校验 BOM 需要建立新版本，当前账号没有新建 BOM 的权限。")
            target = create_bom(
                product_line=product_line,
                creation_method=BomCreationMethod.COPY,
                source_bom=latest,
                actor_employee=actor_employee,
                request=request,
                link_source=True,
                preserve_tube_formula=True,
            )
        else:
            target = latest

        before_data = {
            "bom_number": latest.bom_number,
            "order_quantity": str(latest.order_quantity),
            "status": latest.status,
        }
        order_quantity, comparison = _quantity_snapshot(
            product_line,
            target.source_quantity,
        )
        previous_order_quantity = Decimal(target.order_quantity)
        product_values = {
            "product_catalog_id": product_line.product_catalog_id,
            "product_selection_snapshot": product_line.product_selection_snapshot,
            "product_id": product_line.product_id,
            "product_category_id": product_line.product_category_id,
            "product_unit_id": product_line.unit_id,
            "product_color_id": product_line.product_color_id,
            "product_number_snapshot": product_line.product_number_snapshot,
            "product_code_snapshot": product_line.product_code_snapshot,
            "item_number_snapshot": product_line.item_number_snapshot,
            "product_name_snapshot": product_line.product_name_snapshot,
            "specification_snapshot": product_line.specification_snapshot,
            "material_snapshot": product_line.material_snapshot,
            "product_category_snapshot": (product_line.product_selection_snapshot.get("category_name", "") if product_line.product_catalog_id or is_product_entry_snapshot(product_line.product_selection_snapshot)
                                          else product_line.product_category.category_name if product_line.product_category_id else ""),
            "product_unit_code_snapshot": product_line.unit_code,
            "product_unit_name_snapshot": product_line.unit_name,
            "product_color_name_snapshot": product_line.color_name_snapshot,
            "product_color_code_snapshot": product_line.color_code_snapshot,
            "product_color_card_snapshot": product_line.color_card_snapshot,
        }
        if any(getattr(target, field) != value for field, value in product_values.items()):
            # 从任务重新同步身份时，必须重新核对，不能保留旧身份的确认标记。
            target.product_information_confirmed_at = None
            target.product_information_confirmed_by_employee = None
        for field, value in product_values.items():
            setattr(target, field, value)
        target.order_quantity = order_quantity
        target.batch_quantity = comparison.total
        target.quantity_difference = comparison.difference
        target.calculation_summary = {**target.calculation_summary, BREAKDOWN_KEY: comparison.snapshot()}
        target.status = BomStatus.PENDING_CONFIRMATION
        target.updated_by_employee = actor_employee
        target.save(
            update_fields=[
                *product_values,
                "product_information_confirmed_at",
                "product_information_confirmed_by_employee",
                "order_quantity",
                "batch_quantity",
                "quantity_difference",
                "calculation_summary",
                "status",
                "updated_by_employee",
                "updated_at",
            ]
        )
        _sync_profile_lines_to_order_quantity(target, previous_order_quantity=previous_order_quantity)
        expire_task_bom_events(target.production_task_id)
        write_audit_log(
            object_type="BOM",
            object_id=target.pk,
            context_type="PRODUCTION_TASK",
            context_id=target.production_task_id,
            action="SYNC_FROM_PRODUCTION_TASK",
            actor_employee=actor_employee,
            before_data=before_data,
            after_data={
                "bom_number": target.bom_number,
                "order_quantity": str(target.order_quantity),
                "status": target.status,
                "copied_from": latest.bom_number if target.pk != latest.pk else None,
            },
            request=request,
        )
        synced_boms.append(target)
    return synced_boms


def _edit_snapshot(bom):
    return {
        "status": bom.status,
        "section_count": bom.section_count,
        "line_count": bom.line_count,
        "sections": [
            {
                "id": section.id,
                "section_type": section.section_type,
                "title": section.title,
                "line_count": section.lines.count(),
            }
            for section in bom.sections.all()
        ],
    }


@transaction.atomic
def update_bom_lines(*, bom, sections, actor_employee, request, intent="draft", confirmation_token="",
                     quantity_confirmation_reason="", defer_import_material_matching=False):
    # 导入来源由服务端创建后固定。先锁设置再锁任务，与导入保存顺序一致。
    if intent == "verify":
        require_manual_confirmation(bom, request, lock=True)
    ProductionTask.objects.select_for_update().get(pk=bom.production_task_id)
    locked = Bom.objects.select_for_update().get(pk=bom.pk)
    require_matching_etag(request, locked)
    require_save_permissions(request, intent)
    validate_deferred_import_matching(bom=locked, intent=intent, defer_import_material_matching=defer_import_material_matching)
    lock_material_references(sections, bom=locked)
    # 字典/版本在等待锁期间可能改变；事务内重新验证，预检凭据会对比实际建档内容。
    from .api.serializers import BomUpdateInputSerializer
    if hasattr(request, "data"):
        validated = BomUpdateInputSerializer(data=request.data, context={"bom": locked})
        validated.is_valid(raise_exception=True)
        sections = validated.validated_data["sections"]
    before_data = _edit_snapshot(locked)
    existing_sections = {
        section.id: section
        for section in locked.sections.prefetch_related("lines").all()
    }

    submitted_section_ids = {item["id"] for item in sections if item.get("id")}
    unknown_section_ids = submitted_section_ids - set(existing_sections)
    if unknown_section_ids:
        raise ValidationError({"sections": "存在不属于当前 BOM 的用料分区，请刷新后重试。"})

    existing_lines = {
        line.id: (section.id, line)
        for section in existing_sections.values()
        for line in section.lines.all()
    }
    submitted_line_ids = [
        line["id"]
        for section_data in sections
        for line in section_data["lines"]
        if line.get("id")
    ]
    if len(submitted_line_ids) != len(set(submitted_line_ids)):
        raise ValidationError({"sections": "同一条用料明细不能重复出现在多个分区。"})
    unknown_line_ids = set(submitted_line_ids) - set(existing_lines)
    if unknown_line_ids:
        raise ValidationError({"sections": "存在不属于当前 BOM 的用料明细，请刷新后重试。"})

    client_keys = [
        line["client_key"]
        for section_data in sections
        for line in section_data["lines"]
        if line.get("client_key")
    ]
    if len(client_keys) != len(set(client_keys)):
        raise ValidationError({"sections": "用料明细的临时标识不能重复。"})

    draft_image_ids = []
    draft_line_payloads = []
    for section_data in sections:
        for line_data in section_data["lines"]:
            line_draft_ids = line_data.get("draft_image_ids", [])
            if len(line_draft_ids) != len(set(line_draft_ids)):
                raise ValidationError({"sections": "同一条用料明细不能重复绑定草稿图片。"})
            if line_draft_ids:
                draft_line_payloads.append((line_data, line_draft_ids))
                draft_image_ids.extend(line_draft_ids)

    if len(draft_image_ids) != len(set(draft_image_ids)):
        raise ValidationError({"sections": "同一张草稿图片不能绑定到多条用料明细。"})

    drafts_for_payload_line = {}
    if draft_image_ids:
        owner_user = getattr(request, "user", None)
        if owner_user is None or not owner_user.is_authenticated:
            raise PermissionDenied("当前账号无法绑定用料明细草稿图片。")
        locked_drafts = list(
            BomLineImageDraft.objects.select_for_update()
            .filter(
                pk__in=draft_image_ids,
                bom=locked,
                owner_user=owner_user,
                expires_at__gt=timezone.now(),
            )
            .select_related("business_file")
        )
        drafts_by_id = {str(draft.pk): draft for draft in locked_drafts}
        if {str(draft_id) for draft_id in draft_image_ids} != set(drafts_by_id):
            raise ValidationError(
                {"sections": "草稿图片不存在、已过期，或不属于当前账号和 BOM，请重新上传。"}
            )

        active_drafts_by_key = {}
        active_drafts = BomLineImageDraft.objects.select_for_update().filter(
            bom=locked,
            owner_user=owner_user,
            draft_key__in={draft.draft_key for draft in locked_drafts},
            expires_at__gt=timezone.now(),
        )
        for draft in active_drafts:
            active_drafts_by_key.setdefault(draft.draft_key, set()).add(draft.pk)

        used_draft_keys = set()
        for line_data, line_draft_ids in draft_line_payloads:
            ordered_drafts = [drafts_by_id[str(draft_id)] for draft_id in line_draft_ids]
            draft_keys = {draft.draft_key for draft in ordered_drafts}
            if len(draft_keys) != 1:
                raise ValidationError({"sections": "同一条用料明细的草稿图片必须来自同一组上传。"})
            draft_key = next(iter(draft_keys))
            if {str(draft_id) for draft_id in line_draft_ids} != {
                str(draft_id) for draft_id in active_drafts_by_key.get(draft_key, set())
            }:
                raise ValidationError({"sections": "同一组草稿图片必须一次完整绑定到同一条用料明细。"})
            if draft_key in used_draft_keys:
                raise ValidationError({"sections": "同一组草稿图片不能拆分绑定到多条用料明细。"})
            used_draft_keys.add(draft_key)
            existing_image_count = 0
            if line_data.get("id"):
                existing_image_count = BomLineImage.objects.filter(bom_line_id=line_data["id"]).count()
            if existing_image_count + len(ordered_drafts) > 20:
                raise ValidationError({"sections": "每条用料明细最多保留 20 张图片。"})
            drafts_for_payload_line[id(line_data)] = ordered_drafts

    material_plan = build_material_save_plan(bom=locked, sections=sections, request=request, for_update=True,
                                            defer_import_material_matching=defer_import_material_matching)
    if intent == "verify":
        validate_hardware_weights(locked, material_plan["lines"].values())
        validate_duplicate_material_lines(material_plan["lines"].values())
    persist_material_plan(plan=material_plan, bom=locked, request=request, actor_employee=actor_employee,
                          intent=intent, confirmation_token=confirmation_token)

    for section in existing_sections.values():
        section.line_number += 100000
        section.save(update_fields=["line_number", "updated_at"])
        for line in section.lines.all():
            line.line_number += 100000
            line.save(update_fields=["line_number", "updated_at"])

    saved_lines = []
    saved_lines_by_client_key = {}
    new_lines_by_client_key = {}
    fabric_links = []
    part_links = []
    kept_section_ids = set()
    kept_line_ids = set()
    for section_number, section_data in enumerate(sections, start=1):
        section_id = section_data.get("id")
        if section_id:
            section = existing_sections[section_id]
            kept_section_ids.add(section_id)
            section.section_type = section_data["section_type"]
            section.title = section_data["title"]
            section.line_number = section_number
            section.save(update_fields=["section_type", "title", "line_number", "updated_at"])
        else:
            section = BomSection.objects.create(
                bom=locked,
                line_number=section_number,
                section_type=section_data["section_type"],
                title=section_data["title"],
            )

        for line_number, line_data in enumerate(section_data["lines"], start=1):
            line_id = line_data.get("id")
            if line_id:
                line = existing_lines[line_id][1]
                kept_line_ids.add(line_id)
                moved_to_section = line.section_id != section.id
                model_values, calculated_values = _editable_model_values(
                    line_data,
                    section.section_type,
                    Decimal(locked.order_quantity),
                    existing_line=line,
                    section_title=section.title,
                )
                for field, value in model_values.items():
                    setattr(line, field, value)
                line.raw_values = _merged_raw_values(
                    line.raw_values,
                    line_data,
                    section.section_type,
                    section.title,
                    calculated_values,
                )
                line.line_number = line_number
                if moved_to_section:
                    line.section = section
                update_fields = [*model_values, "raw_values", "line_number", "updated_at"]
                if moved_to_section:
                    update_fields.append("section")
                line.save(update_fields=update_fields)
            else:
                model_values, calculated_values = _editable_model_values(
                    line_data,
                    section.section_type,
                    Decimal(locked.order_quantity),
                    section_title=section.title,
                )
                line = BomLine.objects.create(
                    section=section,
                    line_number=line_number,
                    **model_values,
                    raw_values=_merged_raw_values(
                        {},
                        line_data,
                        section.section_type,
                        section.title,
                        calculated_values,
                    ),
                )

            if line_data.get("client_key"):
                saved_lines_by_client_key[line_data["client_key"]] = line
                if not line_id:
                    new_lines_by_client_key[line_data["client_key"]] = line
            if "fabric_source_line_id" in line_data or line_data.get("fabric_source_client_key"):
                fabric_links.append((line, line_data))
            if "parent_part_id" in line_data or line_data.get("parent_part_client_key"):
                part_links.append((line, line_data))
            was_piece_usage = any(getattr(line, field) is not None for field in CUTTING_QUANTITY_FIELDS)
            for field in CUTTING_QUANTITY_FIELDS:
                if field in line_data:
                    setattr(line, field, line_data[field])
            if was_piece_usage and all(getattr(line, field) is None for field in CUTTING_QUANTITY_FIELDS):
                raise ValidationError({"sections": "已填写裁片数量的明细不能清空每套片数和每成品套数退回旧口径。"})
            planned_line = material_plan["lines"][(section_number - 1, line_number)]
            line.material_catalog_id = planned_line.material_catalog_id
            line.material_selection_snapshot = planned_line.material_selection_snapshot
            line.material_quantity = planned_line.material_quantity
            if planned_line.material_catalog_id:
                line.part_name = planned_line.part_name
            line.raw_values = planned_line.raw_values
            line.raw_material, line.category, line.unit = planned_line.raw_material, planned_line.category, planned_line.unit
            line.specification = planned_line.specification
            line.material = planned_line.material
            if not (is_cut_piece(line) or is_sewn_part(line)):
                apply_line_quantities(line, locked.order_quantity)
            line.save()
            saved_lines.append(line)

            line_drafts = drafts_for_payload_line.get(id(line_data), [])
            if line_drafts:
                last_position = BomLineImage.objects.filter(bom_line=line).aggregate(value=Max("position"))["value"] or 0
                BomLineImage.objects.bulk_create(
                    [
                        BomLineImage(
                            bom_line=line,
                            business_file_id=draft.business_file_id,
                            position=last_position + offset,
                        )
                        for offset, draft in enumerate(line_drafts, start=1)
                    ]
                )
                BomLineImageDraft.objects.filter(pk__in=[draft.pk for draft in line_drafts]).delete()

    # 所有行取得真实 ID 后再建立来源关联，支持同次保存新增面料和裁片，且不依赖提交顺序。
    for line, line_data in fabric_links:
        source_key = line_data.get("fabric_source_client_key")
        source_id = line_data.get("fabric_source_line_id")
        if source_key:
            if source_id:
                raise ValidationError({"sections": "来源面料不能同时指定已保存行和未保存行。"})
            source = saved_lines_by_client_key.get(source_key)
            if source is None:
                raise ValidationError({"sections": "来源面料已移除或不存在，请重新选择。"})
            source_id = source.pk
        elif source_id and source_id not in existing_lines:
            raise ValidationError({"sections": "来源面料必须是本 BOM 保留的面料行，请重新选择。"})
        line.fabric_source_line_id = source_id
        line.save(update_fields=["fabric_source_line"])

    saved_lines_by_id = {line.pk: line for line in saved_lines}
    for line, line_data in part_links:
        parent_key, parent_id = line_data.get("parent_part_client_key"), line_data.get("parent_part_id")
        if parent_key and parent_id:
            raise ValidationError({"sections": "所属部位不能同时指定已保存行和未保存行。"})
        parent = saved_lines_by_client_key.get(parent_key) if parent_key else saved_lines_by_id.get(parent_id)
        if (parent_key or parent_id) and parent is None:
            raise ValidationError({"sections": "所属部位已移除或不属于当前 BOM。"})
        line.parent_part = parent
        line.save(update_fields=["parent_part"])
    validate_component_parts(saved_lines)
    validate_fabric_links(saved_lines)
    from .nesting_services import bind_draft_jobs
    bind_draft_jobs(bom=locked, owner_user=request.user, new_lines_by_client_key=new_lines_by_client_key)
    for line in saved_lines:
        if line.section.title.strip() != "裁剪明细":
            continue
        inherit_cutting_fabric_attributes(line)
        if is_cut_piece(line) or is_sewn_part(line):
            apply_line_quantities(line, locked.order_quantity)
        line.save()
    stale_line_ids = set(existing_lines) - kept_line_ids
    stale_image_file_ids = []
    if stale_line_ids:
        stale_image_file_ids = list(
            BomLineImage.objects.filter(bom_line_id__in=stale_line_ids)
            .values_list("business_file_id", flat=True)
            .distinct()
        )
        BomLine.objects.filter(id__in=stale_line_ids).update(fabric_source_line=None, parent_part=None)
        try:
            BomLine.objects.filter(id__in=stale_line_ids).delete()
        except ProtectedError as error:
            raise ValidationError({"sections": "用料已被采购或生产记录引用，不能直接删除，请保留历史来源并建立修订版本。"}) from error
    stale_section_ids = set(existing_sections) - kept_section_ids
    if stale_section_ids:
        BomSection.objects.filter(id__in=stale_section_ids).delete()

    locked.section_count = len(sections)
    locked.line_count = sum(len(section["lines"]) for section in sections)
    locked.status = BomStatus.PENDING_CONFIRMATION
    locked.updated_by_employee = actor_employee
    locked.confirmed_by_employee = None
    locked.confirmed_at = None
    locked.confirmation_reason = ""
    locked.save(
        update_fields=[
            "section_count",
            "line_count",
            "status",
            "updated_by_employee",
            "confirmed_by_employee",
            "confirmed_at",
            "confirmation_reason",
            "updated_at",
        ]
    )
    refresh_last_pipe_draft(locked)
    for file_id in stale_image_file_ids:
        transaction.on_commit(lambda file_id=file_id: delete_business_file_if_unreferenced(file_id))
    refreshed = boms_with_context(Bom.objects.all(), include_lines=True).get(pk=locked.pk)
    write_audit_log(
        object_type="BOM",
        object_id=locked.pk,
        context_type="PRODUCTION_TASK",
        context_id=locked.production_task_id,
        action="UPDATE",
        actor_employee=actor_employee,
        before_data=before_data,
        after_data=_edit_snapshot(refreshed),
        request=request,
    )
    expire_task_bom_events(locked.production_task_id)
    if intent == "verify":
        _verify_locked_bom(locked=refreshed, quantity_confirmation_reason=quantity_confirmation_reason,
                           actor_employee=actor_employee, request=request)
        return boms_with_context(Bom.objects.all(), include_lines=True).get(pk=locked.pk)
    return refreshed


@transaction.atomic
def verify_bom(*, bom, quantity_confirmation_reason, actor_employee, request):
    # 导入来源由服务端创建后固定。先锁设置再锁任务，与导入保存顺序一致。
    require_manual_confirmation(bom, request, lock=True)
    ProductionTask.objects.select_for_update().get(pk=bom.production_task_id)
    locked = Bom.objects.select_for_update().get(pk=bom.pk)
    require_matching_etag(request, locked)
    return _verify_locked_bom(locked=locked, quantity_confirmation_reason=quantity_confirmation_reason,
                              actor_employee=actor_employee, request=request)


def _verify_locked_bom(*, locked, quantity_confirmation_reason, actor_employee, request):
    """仅由已锁定并完成 ETag 校验的事务入口调用，避免保存后二次使用旧 ETag。"""
    if locked.status == BomStatus.VERIFIED:
        raise Conflict("该 BOM 版本已经确认。")
    has_entry = is_product_entry_snapshot(locked.product_selection_snapshot)
    if locked.product_information_confirmed_at and locked.has_pending_legacy_product_color:
        raise ValidationError({"product_color_id": "请在产品核对中为原表颜色明确选择色卡，再确认 BOM。"})
    if not locked.product_information_confirmed_at or not (has_entry or locked.product_catalog_id or (locked.product_id and locked.product_color_id)):
        raise ValidationError({"product": "请先核对并保存本 BOM 的产品信息，再确认 BOM。"})
    if locked.line_count <= 0:
        raise ValidationError({"sections": "至少需要一条用料明细才能提交校验。"})

    comparison = locked.batch_comparison
    quantity_mismatch = (
        locked.product_line.quantity != locked.order_quantity
        or (locked.source_quantity is not None and locked.source_quantity != locked.order_quantity)
        or (comparison.total is not None and comparison.total != locked.order_quantity)
    )
    reason = (quantity_confirmation_reason or locked.quantity_difference_reason or "").strip()
    if quantity_mismatch and not reason:
        baseline = locked.order_quantity
        comparisons = [
            ("当前订单最新产品数量", locked.product_line.quantity),
            ("Excel 原表数量", locked.source_quantity),
            ("生产批次合计数量", comparison.total),
        ]
        mismatch_details = []
        for label, value in comparisons:
            if value is None or Decimal(value) == baseline:
                continue
            difference = Decimal(value) - baseline
            difference_prefix = "+" if difference > 0 else ""
            mismatch_details.append(
                f"{label}为 {_display_quantity(value)}，"
                f"与本 BOM 保存的订单数量相差 {difference_prefix}{_display_quantity(difference)}"
            )
        detail_text = "；".join(mismatch_details)
        message = f"本 BOM 保存的订单数量为 {_display_quantity(baseline)}"
        if detail_text:
            message = f"{message}；{detail_text}"
        raise ValidationError({"quantity_confirmation_reason": f"{message}。请填写确认原因。"})

    refresh_saved_pipe_allowances(locked)
    lines = list(BomLine.objects.select_for_update(of=("self",)).filter(section__bom=locked).select_related("section").order_by("pk"))
    lock_bom_line_material_identities(lines)
    require_component_structure(locked, lines)
    validate_component_parts(lines, require_complete=True)
    for line in lines:
        apply_line_quantities(line, locked.order_quantity, require_complete=True)
        line.save()
    validate_fabric_links(lines, require_complete=True)
    for line in lines:
        if line.section.title.strip() == "裁剪明细":
            inherit_cutting_fabric_attributes(line)
            line.save(update_fields=["material", "raw_values", "specification", "material_selection_snapshot"])
    validate_hardware_weights(locked, lines)
    validate_duplicate_material_lines(lines)
    validate_used_components(locked, lines)

    if has_entry:
        catalog, snapshot = finalize_product_entry(snapshot=locked.product_selection_snapshot,
            catalog_id=locked.product_catalog_id, request=request, actor_employee=actor_employee)
        values = _catalog_product_values(catalog, snapshot)
        for field, value in values.items():
            setattr(locked, field, value)
        locked.save(update_fields=[*values, "updated_at"])
    _writeback_confirmed_bom_product(locked_bom=locked, actor_employee=actor_employee, request=request)
    before_status = locked.status
    locked.batch_quantity = comparison.total
    locked.quantity_difference = comparison.difference
    locked.calculation_summary = {**locked.calculation_summary, BREAKDOWN_KEY: comparison.snapshot()}
    locked.status = BomStatus.VERIFIED
    locked.updated_by_employee = actor_employee
    locked.confirmed_by_employee = actor_employee
    locked.confirmed_at = timezone.now()
    locked.confirmation_reason = reason
    locked.save(
        update_fields=[
            "status",
            "updated_by_employee",
            "confirmed_by_employee",
            "confirmed_at",
            "confirmation_reason",
            "batch_quantity",
            "quantity_difference",
            "calculation_summary",
            "updated_at",
        ]
    )
    write_audit_log(
        object_type="BOM",
        object_id=locked.pk,
        context_type="PRODUCTION_TASK",
        context_id=locked.production_task_id,
        action="VERIFY",
        actor_employee=actor_employee,
        before_data={"status": before_status},
        after_data={"status": locked.status, "quantity_confirmation_reason": reason},
        request=request,
    )
    from apps.procurement.external_supply import sync_external_supply
    sync_external_supply(locked, lines, actor_employee=actor_employee, request=request)
    register_task_boms_confirmed(task_id=locked.production_task_id, actor_employee=actor_employee,
                                 confirmed_at=locked.confirmed_at)
    return locked


@transaction.atomic
def delete_bom(*, bom, actor_employee, request):
    try:
        task = ProductionTask.objects.select_for_update().get(pk=bom.production_task_id)
        locked = Bom.objects.select_for_update().get(pk=bom.pk, production_task=task)
    except (ProductionTask.DoesNotExist, Bom.DoesNotExist) as error:
        raise NotFound("BOM 不存在。") from error
    require_matching_etag(request, locked)
    if task.production_schedules.exists():
        raise Conflict("该任务已有排产记录，不能删除 BOM。")
    previous_last = ordered_task_products(locked)[-1]
    delete_locked_boms(task=task, boms=[locked], actor_employee=actor_employee, request=request)
    refresh_last_pipe_draft(locked, previous_last=previous_last)


def delete_locked_boms(*, task, boms, actor_employee, request):
    """调用方已在事务内锁定任务及待删 BOM，并核对排产和请求版本。"""
    from apps.procurement.models import PurchaseGroup, PurchaseOrderLine
    from apps.production_tasks.selectors import bom_business_blocker

    bom_ids = [bom.pk for bom in boms]
    blocker = bom_business_blocker(bom_ids)
    if blocker:
        raise Conflict(blocker)
    lines = BomLine.objects.filter(section__bom_id__in=bom_ids)
    line_ids = lines.values("pk")
    if PurchaseGroup.objects.filter(
        Q(source_bom_id_snapshot__in=bom_ids) | Q(bom_sources__bom_id_snapshot__in=bom_ids)
        | Q(lines__source_bom_line_id_snapshot__in=line_ids)
    ).exists():
        raise Conflict("该 BOM 已被采购需求引用，无法删除。")
    if PurchaseOrderLine.objects.filter(source_bom_line_id_snapshot__in=line_ids).exists():
        raise Conflict("该 BOM 已被采购明细引用，无法删除。")

    image_files = set(BomLineImage.objects.filter(bom_line__in=line_ids).values_list("business_file_id", flat=True))
    image_files.update(bom.source_file_id for bom in boms if bom.source_file_id)

    # 仅解除本次一起删除的版本和用料之间的引用，其他单据仍由外键保护。
    targets = Bom.objects.filter(production_task=task, pk__in=bom_ids)
    targets.filter(copied_from_id__in=bom_ids).update(copied_from=None)
    lines.filter(parent_part__section__bom_id__in=bom_ids).update(parent_part=None)
    lines.filter(fabric_source_line__section__bom_id__in=bom_ids).update(fabric_source_line=None)
    try:
        targets.delete()
    except ProtectedError as error:
        raise Conflict("该 BOM 或其明细已被其他业务记录引用，无法删除。") from error

    for bom in boms:
        write_audit_log(
            object_type="BOM", object_id=bom.pk, context_type="PRODUCTION_TASK", context_id=task.pk,
            action="DELETE", actor_employee=actor_employee,
            before_data={"bom_number": bom.bom_number, "status": bom.status,
                         "product_line_id": str(bom.product_line_id), "version_number": bom.version_number},
            after_data={"deleted": True}, request=request,
        )
    expire_task_bom_events(task.pk)
    for file_id in image_files:
        transaction.on_commit(lambda file_id=file_id: delete_business_file_if_unreferenced(file_id))
