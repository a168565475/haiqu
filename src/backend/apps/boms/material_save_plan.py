"""整单原料预检和确认：规划阶段只读，确认凭据不在数据库中落地。"""
from copy import copy, deepcopy
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from uuid import UUID

from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection
from django.db.models import Q
from django.db.models.functions import Trim
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.material_catalog.models import MaterialCatalog
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import (AccessoryColor, AccessoryMaterial, AccessoryProductName,
    AccessorySpecification, FabricMaterial, FabricSpecification, FabricWidth, ProductCategory,
    ProductColor, ProductionUnit)
from .fabric_material_sync import fabric_parameter_values, synchronize_fabric_material, _specification, _width
from .duplicate_lines import validate_duplicate_material_lines
from .models import BomCreationMethod, BomLine, BomSection, BomStatus
from .pipe_allowance_defaults import apply_order_pipe_allowances, line_pipe_identity, set_pipe_allowance_default
from .catalog_selection import LEGACY_SOURCE_FIELDS, apply_catalog_selection, uses_catalog
from .selectors import pipe_dimension_numbers, select_matching_raw_material
from .pipe_material_sync import pipe_parameter_values, synchronize_pipe_material
from .hardware_weight_bom import apply_hardware_weight, validate_hardware_weights
from .unfinished_lines import is_unfinished
from .component_parts import is_cut_piece, is_sewn_part, is_cut_piece_source, validate_component_parts, validate_used_component_structure


SALT = "bom-material-save-confirmation-v1"
SOURCE_FIELDS = ("source_inventory_material_id", "source_raw_material_id",
                 "source_packaging_material_id", "source_cutting_material_id")
REFERENCE_MODELS = (
    ("source_fabric_material_id", FabricMaterial),
    ("source_accessory_material_id", AccessoryMaterial),
    ("source_accessory_product_name_id", AccessoryProductName),
    ("source_accessory_specification_id", AccessorySpecification),
    ("source_accessory_color_id", AccessoryColor),
    ("source_fabric_specification_id", FabricSpecification),
    ("source_fabric_width_id", FabricWidth),
    ("source_product_color_id", ProductColor),
)


class MaterialConfirmationRequired(Conflict):
    api_error_code = "MATERIAL_CREATION_CONFIRMATION_REQUIRED"
    default_detail = "待新增原料尚未确认或预检结果已变化，请重新预检并确认后保存。"


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, cls=DjangoJSONEncoder,
                             separators=(",", ":")).encode()).hexdigest()


def _input_digest(request):
    body = {key: value for key, value in request.data.items() if key != "confirmation_token"}
    body.setdefault("intent", "draft")
    return _digest(body)


def require_save_permissions(request, intent):
    if intent == "verify" and not request.user.has_perm("boms.verify_bom"):
        raise PermissionDenied("当前账号没有确认 BOM 的权限。")


def require_active_catalogs(catalog_ids, *, lock=False):
    ids = {pk for pk in catalog_ids if pk}
    active = MaterialCatalog.objects.filter(pk__in=ids, archived_at__isnull=True)
    if lock:
        # 确认事务锁住有效档案本身，防止检查通过后、确认落库前被并发归档。
        active = active.order_by("pk").select_for_update()
    if ids.difference(active.values_list("pk", flat=True)):
        raise ValidationError({"sections": "档案已归档，请重新选档。请先处理“待核选档”中的归档物料，再确认 BOM。"})


def lock_material_references(sections, *, bom):
    # 和原管材同步使用同一个锁，两个 BOM 同时确认相同新身份也只会建一档。
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('bom-pipe-material-sync-v1', 0))")
    rows = [line for section in sections for line in section["lines"]]
    catalog_ids = {line["material_catalog_id"] for line in rows if line.get("material_catalog_id")}
    # 未改选的行可省略档案 ID。与本次新选档案一起按主键顺序加锁。
    for pk, raw in BomLine.objects.filter(section__bom=bom).values_list("material_catalog_id", "raw_values"):
        rows.append(raw)
        if pk:
            catalog_ids.add(pk)
    list(MaterialCatalog.objects.filter(pk__in=catalog_ids).order_by("pk").select_for_update())
    for field, model in REFERENCE_MODELS:
        ids = {line.get(field) for line in rows if line.get(field)}
        list(model.objects.filter(pk__in=ids).order_by("pk").select_for_update())


def _identity(source):
    color = ("color", str(source.color_id)) if source.color_id else ("snapshot", source.color_snapshot.strip())
    return (source.item_type, str(source.category_id), source.material_name.strip(),
            _specification(source.specification), source.material.strip(), str(source.unit_id), color,
            source.is_packaging_auxiliary, source.box_shape)


def _source_data(source):
    # 档案 UUID 和追溯备注在确认后建立。
    return {field: getattr(source, field) for field in (
        "item_type", "category_id", "material_name", "specification", "unit_id", "color_id",
        "color_snapshot", "material", "warehouse_number", "warehouse_name", "diameter", "length",
        "width", "thickness", "gram_weight_gsm", "weight_kg", "is_packaging_auxiliary", "box_shape", "source_unique_check",
    )}


def _active(source):
    return (source.archived_at is None and source.category.archived_at is None
            and source.category.status == "ACTIVE" and source.unit.archived_at is None
            and source.unit.status == "ACTIVE")


def _active_import_material_source(line, planned_sources):
    from apps.products.material_identity import resolve_bom_line_raw_material
    material, _ = resolve_bom_line_raw_material(line)
    if material is not None and _active(material):
        return material
    # 新规划的有效原料尚未入库，随后仍须通过建档确认凭据。
    ids = {str(line.raw_values.get(field)) for field in SOURCE_FIELDS if line.raw_values.get(field)}
    return next((item for item in planned_sources if str(item.pk) in ids and _active(item)), None)


def _has_active_import_material_mapping(line, planned_sources):
    if not line.material_catalog_id:
        return _active_import_material_source(line, planned_sources) is not None
    from apps.material_catalog.models import MaterialAllowedUnit, MaterialScope
    snapshot = line.material_selection_snapshot or {}
    from .component_catalog import is_component_catalog_reference
    if is_component_catalog_reference(snapshot):
        return (MaterialCatalog.objects.filter(pk=line.material_catalog_id, archived_at__isnull=True,
                                               category_key="FABRIC_SEMI").exists()
                and ProductionUnit.objects.filter(pk=snapshot.get("unit_id"), unit_name=line.unit,
                                                  status="ACTIVE", archived_at__isnull=True).exists())
    if snapshot.get("scope") not in MaterialScope.values:
        return False
    try:
        unit_id = UUID(str(snapshot.get("unit_id") or ""))
    except ValueError:
        return False
    # 历史快照可继续显示，但已归档目录或停用单位不能解除导入待核状态。
    allowed = MaterialAllowedUnit.objects.select_related("catalog", "unit").filter(
        catalog_id=line.material_catalog_id, scope=snapshot["scope"], unit_id=unit_id,
    ).first()
    return bool(allowed and allowed.archived_at is None and allowed.catalog.archived_at is None
                and allowed.unit.archived_at is None and allowed.unit.status == "ACTIVE")


def _validate_source(source, label):
    try:
        source.full_clean()
    except DjangoValidationError as error:
        raise ValidationError({"sections": f"{label}原料档案参数无效：{'；'.join(error.messages)}"}) from error


def _matching_specifications(source):
    attributes = source.specification_attributes()
    category = source.category.category_name
    if category == "管材":
        for key in ("diameter", "thickness", "length"):
            if key in attributes:
                attributes[key] = pipe_dimension_numbers(attributes[key]) or attributes[key]
    elif category == "面料" and "width" in attributes:
        attributes["width"] = _width(attributes["width"]) or attributes["width"]
    return attributes


def _generic_source(proposed, sources, *, request, label, current_id=""):
    matches = [source for source in sources if _active(source) and _identity(source) == _identity(proposed)]
    selected = _matching_specifications(proposed)
    if selected:
        matches = [source for source in matches if selected.items() <= _matching_specifications(source).items()]
    if proposed.warehouse_number:
        matches = [source for source in matches if (source.warehouse_number, source.warehouse_name)
                   == (proposed.warehouse_number, proposed.warehouse_name)]
    source = select_matching_raw_material(matches, current_id, label)
    if source is not None:
        if proposed.weight_kg:
            try:
                matches_weight = Decimal(source.weight_kg) == Decimal(proposed.weight_kg)
            except InvalidOperation:
                matches_weight = False
            if not matches_weight:
                raise ValidationError({"sections": f"{label}匹配的原料档案单重与提交值不同，请核对后更新档案或修改本行。"})
        return source
    if not request.user.has_perm("products.add_rawmaterialinformation"):
        raise PermissionDenied(f"{label}需要新增原料，当前账号缺少新增原料权限。")
    _validate_source(proposed, label)
    sources.append(proposed)
    return proposed


def _auxiliary_source(line, sources, request):
    raw = line.raw_values
    fields = ("source_accessory_product_name_id", "source_accessory_specification_id",
              "source_accessory_color_id", "source_accessory_material_id")
    if not all(raw.get(field) for field in fields):
        return None
    label = f"辅料类第 {line.line_number} 行"
    category = ProductCategory.objects.filter(category_name="辅料", item_type="MATERIAL",
        status="ACTIVE", archived_at__isnull=True).first()
    unit = ProductionUnit.objects.filter(unit_name=line.unit, status="ACTIVE", archived_at__isnull=True).first()
    if category is None or unit is None:
        raise ValidationError({"sections": f"{label}须使用有效的辅料类别和生产单位。"})
    proposed = RawMaterialInformation(item_type="MATERIAL",
        category=category, unit=unit, material_name=line.part_name, specification=_specification(line.specification),
        material=line.material, color_snapshot=str(raw.get("accessory_color") or "").strip())
    matches = [source for source in sources if _active(source) and _identity(source) == _identity(proposed)]
    if not matches:
        warehouses = list(RawMaterialInformation.objects.filter(item_type="MATERIAL", category=category,
            archived_at__isnull=True, warehouse_name="辅料仓").exclude(warehouse_number="").order_by()
            .values_list("warehouse_number", "warehouse_name").distinct())
        if len(warehouses) != 1:
            raise ValidationError({"sections": f"{label}未找到唯一有效的辅料仓，请先核对原料仓库资料。"})
        proposed.warehouse_number, proposed.warehouse_name = warehouses[0]
    return _generic_source(proposed, sources, request=request, label=label,
                           current_id=raw.get("source_inventory_material_id"))


def validate_deferred_import_matching(*, bom, intent, defer_import_material_matching):
    if defer_import_material_matching and (
        bom is None or bom.creation_method != BomCreationMethod.IMPORT
        or bom.status != BomStatus.PENDING_CONFIRMATION or intent != "draft"
    ):
        raise ValidationError({"defer_import_material_matching": "只有待确认的 Excel 导入 BOM 草稿可以暂缓物料匹配。"})


def _unselected_import(line, data, old):
    """全单分次处理时，原格尚未选档的导入行。"""
    origin = (line.raw_values or {}).get("import_plan")
    return (old and not old.component_kind and isinstance(origin, dict)
            and origin.get("pending_new") and not uses_catalog(data, old))


def _needs_raw_material_matching(section, data, old, *, deferred):
    """只有手填原料，或管材、面料、辅料分区里没选新目录的行，才按材质和名称匹配原料档案。"""
    if data.get("_pending_raw_source") is not None:
        return True
    if deferred or uses_catalog(data, old) or (old and _unselected_import(old, data, old)):
        return False
    return section["section_type"] == "PROFILE" or section["title"] in {"面料类", "辅料类"}


def build_material_save_plan(*, bom, sections, request, for_update=False, defer_import_material_matching=False):
    from .services import _editable_model_values, _merged_raw_values, _tube_specification
    from .material_flow_bom import apply_line_quantities, inherit_cutting_fabric_attributes, is_meter_fabric_section, is_pipe_cutting_line
    from .material_flow_calculations import CUTTING_QUANTITY_FIELDS

    validate_deferred_import_matching(bom=bom, intent="draft", defer_import_material_matching=defer_import_material_matching)

    existing = {line.pk: line for line in BomLine.objects.filter(section__bom=bom).select_related("section")}
    source_ids, materials, names, needs_matching = set(), set(), set(), False
    for section in sections:
        for data in section["lines"]:
            old = existing.get(data.get("id"))
            if data.get("id") and old is None:
                raise ValidationError({"sections": "存在不属于当前 BOM 的用料明细。"})
            if is_unfinished(data):
                continue
            source_ids.update(data.get(field) for field in SOURCE_FIELDS if data.get(field))
            needs_matching = needs_matching or _needs_raw_material_matching(
                section, data, old, deferred=defer_import_material_matching)
            if old:
                source_ids.update((old.raw_values or {}).get(field) for field in SOURCE_FIELDS if (old.raw_values or {}).get(field))
            materials.add(str(data.get("material", old.material if old else "")).strip())
            names.add(str(data.get("part_name", old.part_name if old else "")).strip())
    for field, model in REFERENCE_MODELS[:2]:
        ids = {line.get(field) for section in sections for line in section["lines"] if line.get(field)}
        ids.update(line.raw_values.get(field) for line in existing.values() if line.raw_values.get(field))
        source_ids.update(model.objects.filter(pk__in=ids).exclude(inventory_raw_material=None)
                          .values_list("inventory_raw_material_id", flat=True))
    materials.discard("")
    names.discard("")
    # 全部明细都已选目录时只读被引用的档案；同材质、同名档案动辄数千条，读出来也用不上。
    queryset = RawMaterialInformation.objects.filter(pk__in=source_ids)
    if needs_matching:
        queryset = RawMaterialInformation.objects.annotate(
            normalized_material=Trim("material"), normalized_name=Trim("material_name"),
        ).filter(Q(pk__in=source_ids) | Q(normalized_material__in=materials) | Q(normalized_name__in=names))
    queryset = queryset.select_related("category", "unit", "color").order_by("pk")
    if for_update:
        queryset = queryset.select_for_update(of=("self",))
    sources = list(queryset)
    pipe_sources = [source for source in sources if _active(source) and source.item_type == "MATERIAL"
                    and source.category.item_type == "MATERIAL" and source.category.category_name == "管材" and source.unit.unit_name == "根"]
    fabric_sources = [source for source in sources if _active(source) and source.item_type == "MATERIAL"
                      and source.category.item_type == "MATERIAL" and source.category.category_name == "面料" and source.unit.unit_name == "米"]
    planned_lines, locations, inputs, lines_by_client_key = {}, {}, {}, {}
    for section_index, section_data in enumerate(sections):
        section = BomSection(bom=bom, title=section_data["title"], section_type=section_data["section_type"])
        for line_number, data in enumerate(section_data["lines"], 1):
            if is_unfinished(data):
                continue
            old = existing.get(data.get("id"))
            line = copy(old) if old else BomLine()
            line.section, line.line_number = section, line_number
            values, calculated = _editable_model_values(data, section.section_type, bom.order_quantity,
                                                        existing_line=old, section_title=section.title)
            for field, value in values.items():
                setattr(line, field, value)
            for field in CUTTING_QUANTITY_FIELDS:
                if field in data:
                    setattr(line, field, data[field])
            line.raw_values = _merged_raw_values(deepcopy(old.raw_values) if old else {}, data,
                                                section.section_type, section.title, calculated)
            planned_lines[(section_index, line_number)] = line
            inputs[line.pk] = (data, old)
            if data.get("client_key"):
                lines_by_client_key[data["client_key"]] = line
    lines_by_id = {line.pk: line for line in planned_lines.values()}
    for line in planned_lines.values():
        data, old = inputs[line.pk]
        parent_key = data.get("parent_part_client_key")
        parent_id = data.get("parent_part_id", None if parent_key else line.parent_part_id)
        if parent_key and parent_id:
            raise ValidationError({"sections": "所属部位不能同时指定已保存行和未保存行。"})
        parent = lines_by_client_key.get(parent_key) if parent_key else lines_by_id.get(parent_id)
        if (parent_key or parent_id) and parent is None:
            raise ValidationError({"sections": "所属部位已移除或不属于当前 BOM。"})
        line.parent_part = parent
    catalog_versions = {}
    # 先规划面料，再按同次保存的来源属性规划裁片，不能用裁片自填属性判重或建档。
    for line in sorted(planned_lines.values(), key=lambda row: row.section.title.strip() == "裁剪明细"):
        data, old = inputs[line.pk]
        section, line_number = line.section, line.line_number
        pending = data.get("_pending_raw_source")
        if (is_cut_piece(line) or is_sewn_part(line)) and pending is not None:
            raise ValidationError({"sections": "部位和裁片不能直接新建原料，请在来源用料分区选择原料。"})
        if section.title.strip() == "裁剪明细":
            source_key = data.get("fabric_source_client_key")
            source_id = data.get("fabric_source_line_id", None if source_key else line.fabric_source_line_id)
            if source_key and source_id:
                raise ValidationError({"sections": "来源面料不能同时指定已保存行和未保存行。"})
            fabric = lines_by_client_key.get(source_key) if source_key else lines_by_id.get(source_id)
            allowed_source = is_cut_piece_source(fabric) if is_cut_piece(line) or is_sewn_part(line) else fabric is not None and is_meter_fabric_section(fabric.section)
            if (source_key or source_id) and not allowed_source:
                raise ValidationError({"sections": f"裁剪第 {line_number} 行须选择本 BOM 保留的有效来源原料行。"})
            line.fabric_source_line = fabric
            inherit_cutting_fabric_attributes(line)
            if pending is not None and not is_pipe_cutting_line(line):
                pending = copy(pending)
                pending.material = line.material
                pending.color_id = (fabric.raw_values or {}).get("source_product_color_id") if fabric else None
                pending.color_snapshot = line.raw_values["cutting_color"]
        source = None
        origin = line.raw_values.get("import_plan")
        # 全单可分次处理。原格尚未选档时，不让其进入旧原料同步或新增原料流程。
        unselected = _unselected_import(line, data, old)
        if unselected and (pending is not None or any(data.get(key) for key in LEGACY_SOURCE_FIELDS)):
            raise ValidationError({"sections": f"{section.title}第 {line_number} 行请通过待核选档选择目录，不能自动新增原料。"})
        deferred = defer_import_material_matching or unselected
        if deferred:
            # 导入草稿先保留原表数据；未核对的材料不自动建档，也不套用几何重量公式。
            line.raw_values["import_material_matching_deferred"] = True
        elif uses_catalog(data, old):
            apply_catalog_selection(line, data, old=old, request=request, persist=for_update,
                                    versions=catalog_versions, require_tube_length=False, require_catalog_options=True,
                                    require_fabric_meter=True, inherit_fabric_source=True)
        elif pending is not None:
            source = _generic_source(pending, sources, request=request,
                                     label=f"{section.title}第 {line_number} 行")
        elif section.section_type == "PROFILE":
            if synchronize_pipe_material(line, bom=bom, actor_employee=None, request=request, sources=pipe_sources,
                had_parameters=bool(old and any(pipe_parameter_values(old.raw_values or {}).values()))):
                line.specification = _tube_specification(pipe_parameter_values(line.raw_values))
        elif section.title == "面料类":
            synchronize_fabric_material(line, bom=bom, actor_employee=None, request=request, sources=fabric_sources,
                                        previous_parameters=fabric_parameter_values(old) if old else None)
        elif section.title == "辅料类":
            source = _auxiliary_source(line, sources, request)
        if source:
            if str(line.raw_values.get("source_inventory_material_id") or "") != str(source.pk) or pending is not None:
                line.raw_material = ""
            line.raw_values["source_inventory_material_id"] = str(source.pk)
            line.category, line.unit = source.category.category_name, source.unit.unit_name
            # 暂存新增行也保留各分区已有来源字段，刷新后的编辑和图片流程继续使用真实 UUID。
            if pending is not None:
                key = {"五金件": "source_raw_material_id", "塑料件类": "source_raw_material_id",
                       "包材类": "source_packaging_material_id", "裁剪明细": "source_cutting_material_id"}.get(section.title)
                if key:
                    line.raw_values[key] = str(source.pk)
                if section.title == "裁剪明细":
                    line.raw_values["cutting_material_number"] = ""
                if section.title == "五金件":
                    line.raw_values["hardware_flow_unit"] = source.flow_unit or ""
        apply_hardware_weight(line, data, old=old)
        if ((pending is not None or data.get("hardware_weight_mode") == "AUTO") and section.title.strip() == "五金件"
                and line.raw_values.get("hardware_flow_unit", "").strip().upper() == "KG"
                and Decimal(line.raw_values.get("unit_material_weight_kg") or "0") <= 0):
            raise ValidationError({"sections": f"五金件第 {line_number} 行按公斤流转，须填写大于 0 的单个材料重量。"})
        if not deferred and (line.raw_values.get("import_material_matching_deferred")
                             or line.raw_values.get("workbook_catalog_issue")):
            can_clear = _has_active_import_material_mapping(line, [*sources, *pipe_sources, *fabric_sources])
            if section.title.strip() == "裁剪明细" and not is_sewn_part(line) and (is_cut_piece(line) or not is_pipe_cutting_line(line)):
                fabric = line.fabric_source_line
                can_clear = bool(fabric and not fabric.raw_values.get("import_material_matching_deferred")
                                 and _has_active_import_material_mapping(fabric, [*sources, *fabric_sources]))
            if can_clear:
                line.raw_values.pop("import_material_matching_deferred", None)
                line.raw_values.pop("workbook_catalog_issue", None)
                if isinstance(origin, dict) and origin.get("pending_new"):
                    origin["pending_new"] = False
        # 只认编辑接口校验过的选档变更，预检只修改行副本。复制、普通保存不能冒充人工点选。
        if (old and isinstance(origin, dict) and origin.get("source_catalog")
                and bom.creation_method == BomCreationMethod.IMPORT and bom.status == BomStatus.PENDING_CONFIRMATION
                and data.get("material_selection") and line.material_catalog_id
                and line.material_catalog_id != old.material_catalog_id):
            origin["manual_catalog"] = {
                "employee_id": str(request.employee.pk), "line_id": str(old.pk),
                "bom_id": str(bom.pk), "catalog_id": str(line.material_catalog_id),
            }
        from .tube_metrics import supports_tube_metrics, tube_metric_inputs
        manual_long_weight = section.section_type == "PROFILE" and (
            line.raw_values.get("tube_metrics_manual") is True or not supports_tube_metrics(tube_metric_inputs(line)["tube_shape"])
        )
        if old is not None and manual_long_weight and "long_material_unit_weight_kg" not in data:
            geometry_changed = tube_metric_inputs(old) != tube_metric_inputs(line) or any(
                str((old.raw_values or {}).get(field) or "") != str(line.raw_values.get(field) or "")
                for field in ("tube_cut_piece_count", "source_raw_bar_length_m")
            ) or old.material != line.material or old.material_catalog_id != line.material_catalog_id
            if geometry_changed:
                # 规格或每根长度变化后，省略字段的旧客户端也必须重新核实长料单重。
                line.raw_values["long_material_unit_weight_kg"] = ""
                line.raw_values["long_material_total_weight_kg"] = ""
        if (section.section_type == "PROFILE" and not deferred and line.purchase_required
                and not data.get("purchase_allowance_mode")
                and line.raw_values.get("source_purchase_allowance_percent") in (None, "")
                and not line.raw_values.get("workbook_pipe_fixed_quantity")
                and (old is None or line_pipe_identity(line) != line_pipe_identity(old))):
            set_pipe_allowance_default(line)
        restore_automatic_metrics = old is not None and (old.raw_values or {}).get("tube_metrics_manual") is True and data.get("manual_tube_metrics") is False
        recalculate_metrics = old is None or restore_automatic_metrics or data.get("recalculate_tube_metrics", False) or tube_metric_inputs(old) != tube_metric_inputs(line)
        changed_allowance = old is not None and old.raw_values.get("pipe_plan_version") == 4 and (
            old.raw_values.get("purchase_allowance_mode", "AUTO") != line.raw_values.get("purchase_allowance_mode", "AUTO")
            or (line.raw_values.get("purchase_allowance_mode") == "MANUAL"
                and old.raw_values.get("purchase_allowance_rule") != line.raw_values.get("purchase_allowance_rule")))
        apply_line_quantities(line, bom.order_quantity, recalculate_pipe=changed_allowance, recalculate_tube_metrics=recalculate_metrics,
                              expected_tube_formula_version=data.get("expected_tube_formula_version")
                              if data.get("recalculate_tube_metrics") else None)
        source_id = line.raw_values.get("source_inventory_material_id")
        if source_id:
            locations.setdefault(str(source_id), []).append({"section_title": section.title, "line_number": line_number})
    apply_order_pipe_allowances(bom, planned_lines.values())
    validate_component_parts(list(planned_lines.values()))
    validate_used_component_structure(bom, existing.values(), planned_lines.values())
    all_sources = {str(source.pk): source for source in [*sources, *pipe_sources, *fabric_sources]}
    for line in planned_lines.values():
        data, old = inputs[line.pk]
        source_id = str(line.raw_values.get("source_inventory_material_id") or "")
        source = all_sources.get(source_id)
        if not source or line.material_catalog_id:
            if data.get("refresh_inventory_specification"):
                raise ValidationError({"sections": f"{line.section.title}第 {line.line_number} 行须先选择库存档案，再刷新规格属性。"})
            line.raw_values.pop("inventory_specification_attributes", None)
            continue
        old_values = old.raw_values if old else {}
        if (data.get("refresh_inventory_specification") or "inventory_specification_attributes" not in old_values
                or source_id != str(old_values.get("source_inventory_material_id") or "")):
            line.raw_values["inventory_specification_attributes"] = source.specification_attributes()
    new_sources = {key: source for key, source in all_sources.items() if source._state.adding}
    entries = []
    for source_id, source in new_sources.items():
        data = _source_data(source)
        entries.append({"key": _digest(data), "item_type": source.item_type, "category_name": source.category.category_name,
            "material_name": source.material_name, "specification": source.specification,
            "color_name": source.color.color_name if source.color_id else source.color_snapshot,
            "color_label": " / ".join(part for part in (source.color.color_card, source.color.color_code,
                source.color.color_name) if part) if source.color_id else source.color_snapshot,
            "width": source.width if source.item_type == "MATERIAL" and source.category.category_name == "面料" else "",
            "weight_kg": source.weight_kg,
            "material": source.material, "unit_name": source.unit.unit_name, "warehouse_name": source.warehouse_name,
            "locations": locations[source_id]})
    attributes = [{"position": position, "part_name": line.part_name, "material": line.material,
        "specification": line.specification, "unit": line.unit,
        "component_kind": line.component_kind, "parent_part_id": line.parent_part_id,
        "pieces_per_part": line.pieces_per_part, "parts_per_product": line.parts_per_product,
        "attributes": {key: value for key, value in line.raw_values.items() if key not in SOURCE_FIELDS
            and not key.endswith("material_number")}}
        for position, line in planned_lines.items()]
    return {"lines": planned_lines, "sources": list(new_sources.values()), "new_materials": entries,
            "attributes_digest": _digest(attributes)}


def material_save_preview(*, bom, sections, request, intent, defer_import_material_matching=False):
    require_save_permissions(request, intent)
    validate_deferred_import_matching(bom=bom, intent=intent, defer_import_material_matching=defer_import_material_matching)
    plan = build_material_save_plan(bom=bom, sections=sections, request=request,
                                   defer_import_material_matching=defer_import_material_matching)
    if intent == "verify":
        require_active_catalogs(line.material_catalog_id for line in plan["lines"].values())
        validate_hardware_weights(bom, plan["lines"].values())
        validate_duplicate_material_lines(plan["lines"].values())
    token = None
    if plan["new_materials"]:
        token = signing.dumps({"bom": str(bom.pk), "user": str(request.user.pk), "etag": etag_for_instance(bom),
            "intent": intent, "input": _input_digest(request), "attributes": plan["attributes_digest"],
            "approved": [item["key"] for item in plan["new_materials"]]}, salt=SALT, compress=True)
    return {"confirmation_token": token, "new_materials": plan["new_materials"]}


def persist_material_plan(*, plan, bom, request, actor_employee, intent, confirmation_token):
    if confirmation_token:
        try:
            confirmation = signing.loads(confirmation_token, salt=SALT, max_age=1800)
        except signing.BadSignature as error:
            raise MaterialConfirmationRequired() from error
        expected = {"bom": str(bom.pk), "user": str(request.user.pk), "etag": etag_for_instance(bom),
                    "intent": intent, "input": _input_digest(request), "attributes": plan["attributes_digest"]}
        if any(confirmation.get(key) != value for key, value in expected.items()):
            raise MaterialConfirmationRequired()
        if not {item["key"] for item in plan["new_materials"]}.issubset(set(confirmation.get("approved", []))):
            raise MaterialConfirmationRequired()
    elif plan["new_materials"]:
        raise MaterialConfirmationRequired()
    for source in plan["sources"]:
        source.save()
        write_audit_log(object_type="RAW_MATERIAL_INFORMATION", object_id=source.pk, action="CREATED",
            context_type="BOM", context_id=bom.pk, actor_employee=actor_employee, request=request,
            after_data=_source_data(source))
