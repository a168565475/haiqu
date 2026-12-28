"""BOM 保存、导入、复制和确认共用的材料数量规则。"""
from decimal import Decimal, localcontext
from copy import deepcopy

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError

from apps.products.material_identity import DIRECT_RAW_MATERIAL_SOURCE_KEYS, resolve_bom_line_raw_material, resolve_cutting_fabric_material
from apps.reference_data.models import FabricMaterial
from .component_parts import apply_component_quantities, is_cut_piece, is_sewn_part, is_cut_piece_source
from .import_quantity_policy import apply_unit_line, per_unit_import, purchase_usage_line, recalculate_usage
from .material_flow_calculations import (
    CUTTING_QUANTITY_FIELDS, PIPE_PURCHASE_ALLOWANCE_MODES, PIPE_PURCHASE_ALLOWANCE_RULES,
    MaterialFlowValueError, cutting_quantity_plan, decimal_quantity, packaging_quantity, pipe_plan, pipe_plan_for_line, positive_integer,
)

PIPE_FIELDS = ("cutting_length_mm", "pieces_per_product", "pieces_per_bar", "raw_bar_length_m",
               "suggested_bar_count", "suggested_purchase_meters")


def is_meter_fabric_section(section):
    title = "".join(section.title.split())
    return section.section_type == "FABRIC" and not any(word in title for word in ("裁剪", "裁片")) and any(word in title for word in ("面辅料", "面料", "布料"))


def is_meter_raw_cotton_line(line):
    snapshot = line.material_selection_snapshot or {}
    return (bool(line.material_catalog_id) and line.section.section_type == "FABRIC"
            and line.section.title.strip() == "辅料类"
            and snapshot.get("category_key") == "AUXILIARY"
            and snapshot.get("template_key") == "COTTON"
            and snapshot.get("processing_state") == "RAW"
            and str(snapshot.get("unit_name", "")).strip().lower() in {"米", "m"})


def is_pipe_cutting_line(line):
    return "管材" in f"{line.category} {(line.raw_values or {}).get('cutting_category', '')}"


def cutting_fabric_attributes(source):
    snapshot = source.material_selection_snapshot or {} if source is not None else {}
    attrs = snapshot.get("attributes", {})
    values = source.raw_values or {} if source is not None else {}
    return {key: value for key, value in {
        "material": str(attrs.get("material") or (source.material if source is not None else "") or "").strip(),
        "width": str(attrs.get("width") or values.get("fabric_width") or "").strip(),
        "color": str(attrs.get("color") or values.get("fabric_color_name") or values.get("fabric_color_code") or "").strip(),
        "specification": str(attrs.get("fabric_spec") or (source.specification if source is not None else "") or "").strip(),
    }.items() if value}


def inherit_cutting_fabric_attributes(line):
    if line.section.title.strip() != "裁剪明细" or is_sewn_part(line) or (not is_cut_piece(line) and is_pipe_cutting_line(line)):
        return
    line.raw_values.pop("cutting_material_original", None)
    source = line.fabric_source_line
    inherited = cutting_fabric_attributes(source)
    if is_cut_piece(line) and source is not None and not inherited.get("color"):
        inherited["color"] = str((source.raw_values or {}).get("accessory_color") or "").strip()
    line.material = inherited.get("material", "")
    # 裁剪行只继承原布材质、颜色和门幅；规格是裁片自身尺寸，确认时由 validate_cutting_specification 要求填写，不能被原布规格覆盖。
    line.raw_values["cutting_color"] = inherited.get("color", "")
    line.raw_values["fabric_width"] = inherited.get("width", "")
    from .component_catalog import is_component_catalog_reference
    if (line.material_catalog_id and line.material_selection_snapshot and source is not None
            and not is_component_catalog_reference(line.material_selection_snapshot)):
        from apps.material_catalog.colors import COLOR_FIELDS
        snapshot = deepcopy(line.material_selection_snapshot)
        attrs = {key: value for key, value in snapshot["attributes"].items()
                 if key not in {"material", "width", "color", "fabric_spec", "specification", "size", "model", "process"}}
        attrs.update(inherited)
        if is_cut_piece(line):
            # 新裁片保留实际裁剪尺寸；原布/棉规格只作为来源属性，不能覆盖裁片尺寸。
            attrs.pop("specification", None)
            if source.specification:
                attrs["fabric_spec"] = source.specification
            if line.specification:
                attrs["size"] = line.specification
        snapshot["attributes"] = attrs
        for key in COLOR_FIELDS:
            snapshot.pop(key, None)
        source_snapshot = source.material_selection_snapshot or {}
        if any(source_snapshot.get(key) for key in ("product_color_id", "color_card", "color_code")):
            snapshot.update({key: source_snapshot.get(key, "") for key in COLOR_FIELDS})
        snapshot["display_name"] = " / ".join([snapshot["name"], *attrs.values(), snapshot["unit_name"]])
        line.material_selection_snapshot = snapshot


def validate_cutting_specification(specification, line_number):
    # 与公共库存身份保持同一占位口径，避免保存后才在入库时发现规格缺失。
    if (specification or "").strip() in {"", "/", "—", "-", "--", "–", "N/A", "n/a", "NULL", "null"}:
        raise ValidationError({"sections": f"“裁剪明细”第 {line_number} 行请填写实际规格，不能使用空白或“/”等占位内容。"})


def _apply_workbook_usage(line, evidence, *, require_complete):
    # 采购列可以含损耗、整箱余量，也可以明确为零。只计算制造用量，保留单独的采购字段。
    if "total_consumption" in evidence:
        return
    if not (line.unit_consumption and line.source_order_quantity):
        line.total_consumption = ""
        return
    try:
        rate = decimal_quantity(line.unit_consumption, "unit_consumption", places=18, max_digits=32, allow_zero=True)
        base = decimal_quantity(line.source_order_quantity, "source_order_quantity", places=4, allow_zero=True)
    except MaterialFlowValueError as error:
        if require_complete:
            raise ValidationError({"sections": f"{line.section.title}第 {line.line_number} 行：{error}"}) from error
        line.total_consumption = ""
        return
    with localcontext() as context:
        context.prec = 64
        line.total_consumption = format((rate * base).normalize(), "f")


def validate_workbook_pipe_shape(line):
    raw = line.raw_values or {}
    if line.section.section_type != "PROFILE" or not raw.get("workbook_source_title"):
        return
    from .selectors import pipe_dimension_numbers
    shape = str(raw.get("tube_shape") or "").strip()
    if shape in {"", "/", "-", "—", "待核", "未知"} or (
        shape in {"Φ", "Ф", "φ", "Ø", "圆管"} and len(pipe_dimension_numbers(raw.get("tube_diameter", "")) or ()) != 1
    ):
        raise ValidationError({"sections": f"{line.section.title}第 {line.line_number} 行请核对原表管材截面形状。"})


def apply_line_quantities(line, order_quantity, *, require_complete=False, tolerate_legacy=False, recalculate_pipe=False,
                          recalculate_tube_metrics=False, expected_tube_formula_version=None):
    """旧展示字段只是新规则的投影；导入缺参留待补齐，不能猜每根切割支数。"""
    label = f"{line.section.title}第 {line.line_number} 行"
    raw_values = line.raw_values or {}
    mode, rule = raw_values.get("purchase_allowance_mode"), raw_values.get("purchase_allowance_rule")
    if mode not in (None, "") or rule not in (None, ""):
        if line.section.section_type != "PROFILE":
            raise ValidationError({"sections": f"{label}采购余量只能填写在管材类。"})
        if mode not in PIPE_PURCHASE_ALLOWANCE_MODES or (rule not in (None, "") and rule not in PIPE_PURCHASE_ALLOWANCE_RULES):
            raise ValidationError({"sections": f"{label}采购余量模式或选项无效。"})
        if mode == "MANUAL" and rule not in PIPE_PURCHASE_ALLOWANCE_RULES:
            raise ValidationError({"sections": f"{label}手动采购余量必须选择有效选项。"})
    if require_complete and mode == "AUTO" and (raw_values.get("task_pipe_allowance") or {}).get("pending"):
        raise ValidationError({"sections": f"{label}同种原管的基础根数未齐，请补齐后再确认整单余量。"})
    if require_complete and line.section.title.strip() == "待核分类":
        raise ValidationError({"sections": f"{label}请先确认此行的实际分类。"})
    if require_complete:
        validate_workbook_pipe_shape(line)
    if require_complete and (line.raw_values or {}).get("import_material_matching_deferred"):
        raise ValidationError({"sections": f"{label}的导入物料尚未核对，请完成物料匹配后再确认 BOM。"})
    if apply_component_quantities(line, order_quantity, require_complete=require_complete):
        return
    if require_complete and line.section.section_type == "PROFILE" and (line.raw_values or {}).get("pipe_source_sync_pending"):
        raise ValidationError({"sections": f"{label}请补齐材质、形状、截面、厚度及切割参数，保存后再确认 BOM。"})
    if require_complete and is_meter_fabric_section(line.section) and (line.raw_values or {}).get("fabric_source_sync_pending"):
        raise ValidationError({"sections": f"{label}请补齐材质、规格、门幅和颜色并保存，自动关联原料后再确认 BOM。"})
    if require_complete and line.section.title.strip() == "裁剪明细":
        validate_cutting_specification(line.specification, line.line_number)
    cutting_values = {field: getattr(line, field) for field in CUTTING_QUANTITY_FIELDS}
    if any(value is not None for value in cutting_values.values()) and line.section.title.strip() != "裁剪明细":
        raise ValidationError({"sections": f"{label}只有裁剪明细可以填写每套片数和每成品套数。"})
    try:
        cutting_plan = cutting_quantity_plan(**cutting_values, order_quantity=order_quantity)
    except MaterialFlowValueError as error:
        # 新字段错误即使在复制或同步时也不能当成旧资料缺参而静默清除。
        raise ValidationError({"sections": f"{label}：{error}"}) from error
    material, _ = resolve_bom_line_raw_material(line)
    catalog_material = bool(line.material_catalog_id)
    expected = ("管材", "根") if line.section.section_type == "PROFILE" else (("面料", "米") if is_meter_fabric_section(line.section) else None)
    if expected and material and not tolerate_legacy and not catalog_material:
        if (material.item_type != "MATERIAL" or material.category.category_name != expected[0]
                or material.unit.unit_name != expected[1] or material.unit.status != "ACTIVE"
                or material.unit.archived_at is not None or material.category.status != "ACTIVE"
                or material.category.archived_at is not None):
            raise ValidationError({"sections": f"{label}须关联有效的{expected[0]}原料，库存单位为{expected[1]}。"})
    try:
        if line.section.section_type == "PROFILE":
            previous_bar_count = line.suggested_bar_count
            inputs = {"cutting_length_mm": line.length_value, "pieces_per_product": line.unit_consumption,
                      "pieces_per_bar": (line.raw_values or {}).get("tube_cut_piece_count", "")}
            for field, value in inputs.items():
                if str(value or "").strip():
                    positive_integer(value, field)
            line.total_consumption = str(positive_integer(positive_integer(inputs["pieces_per_product"], "pieces_per_product") * positive_integer(order_quantity, "order_quantity"), "demand_pieces")) if str(inputs["pieces_per_product"] or "").strip() else ""
            fixed_purchase = raw_values.get("workbook_pipe_fixed_quantity")
            pending_color = raw_values.get("color_allocation") and raw_values.get("workbook_pipe_allocation_pending")
            purchase_needs_allocation = pending_color or fixed_purchase and (
                not line.total_consumption or Decimal(fixed_purchase["demand_pieces"]) != Decimal(line.total_consumption)
                or not inputs["pieces_per_bar"] or Decimal(fixed_purchase["pieces_per_bar"]) != Decimal(inputs["pieces_per_bar"])
                or not mode)
            if require_complete and purchase_needs_allocation:
                raise ValidationError({"sections": f"{label}只有原表整行的采购支数，请确认本款的采购分配。"})
            if not all(str(value or "").strip() for value in inputs.values()):
                if require_complete:
                    raise ValidationError({"sections": f"{label}请补齐整数切割长度、单耗和每根切割支数。"})
                snapshot = None
            else:
                inputs_changed = any(positive_integer(value, field) != getattr(line, field)
                                     for field, value in inputs.items())
                saved_version = (line.raw_values or {}).get("pipe_plan_version", 2)
                if mode or saved_version in (4, 5):
                    version = 4 if saved_version == 4 and not (recalculate_pipe or inputs_changed) else 5
                else:
                    version = 3 if recalculate_pipe or inputs_changed else saved_version
                snapshot = pipe_plan(**inputs, order_quantity=order_quantity, calculation_version=version,
                    source_purchase_allowance_percent=(line.raw_values or {}).get("source_purchase_allowance_percent"),
                    source_raw_bar_length_m=(line.raw_values or {}).get("source_raw_bar_length_m"),
                    purchase_allowance_mode=mode, purchase_allowance_rule=rule,
                    purchase_allowance_custom_bar_count=raw_values.get("purchase_allowance_custom_bar_count"),
                    task_pipe_allowance=raw_values.get("task_pipe_allowance"))
            for field in PIPE_FIELDS:
                setattr(line, field, snapshot[field] if snapshot else None)
            line.branch_count = str(snapshot["suggested_bar_count"]) if snapshot else ""
            line.original_material_length = snapshot["raw_bar_length_m"] if snapshot else ""
            line.total_purchase_quantity = snapshot["suggested_purchase_meters"] if snapshot else ""
            line.raw_values = {**(line.raw_values or {}), "tube_cut_length_m": line.original_material_length}
            for field in ("base_purchase_bar_count", "purchase_allowance_bar_count"):
                line.raw_values.pop(field, None)
            if snapshot:
                if snapshot.get("calculation_version", 2) in (3, 4, 5):
                    line.raw_values["pipe_plan_version"] = snapshot["calculation_version"]
                if snapshot.get("calculation_version") in (4, 5):
                    line.raw_values.update({field: snapshot[field] for field in (
                        "base_purchase_bar_count", "purchase_allowance_bar_count",
                        "purchase_allowance_mode", "purchase_allowance_rule",
                    )})
                line.length_value = str(snapshot["cutting_length_mm"])
                line.unit_consumption = str(snapshot["pieces_per_product"])
                line.total_consumption = str(snapshot["demand_pieces"])
                line.raw_values["tube_cut_piece_count"] = str(snapshot["pieces_per_bar"])
            from .tube_metrics import apply_tube_metrics
            if not line.raw_values.get("import_material_matching_deferred") or line.raw_values.get("tube_metrics_manual") is True:
                apply_tube_metrics(line, recalculate=recalculate_tube_metrics, require_complete=require_complete,
                                   recalculate_total=previous_bar_count != line.suggested_bar_count,
                                   expected_formula_version=expected_tube_formula_version)
            if purchase_needs_allocation:
                line.raw_values.setdefault("workbook_pipe_allocation_pending", "原表采购支数与当前款的需求基数不一致，须核对分配。")
                line.suggested_bar_count = line.suggested_purchase_meters = None
                if raw_values.get("color_allocation"):
                    # 分款支数未核实时，六个计算列须同时为空。原切长、切支数保留供经办人核对。
                    for field in PIPE_FIELDS:
                        setattr(line, field, None)
                line.branch_count = line.total_purchase_quantity = ""
                for key in ("long_material_total_weight_kg", "base_purchase_bar_count", "purchase_allowance_bar_count"):
                    line.raw_values.pop(key, None)
            else:
                line.raw_values.pop("workbook_pipe_allocation_pending", None)
            line.unit = "根"
        else:
            for field in PIPE_FIELDS:
                setattr(line, field, None)
            if cutting_plan is not None:
                line.cut_piece_quantity = str(cutting_plan["cutting_pieces_per_set"])
                line.unit = "套"
                # 历史耗米保留供旧单据追溯；裁片数量不再计算或覆盖原料米数。
                line.total_purchase_quantity = ""
            # FABRIC 同时包括辅料和裁片，只有明确的面料类按米计算。
            workbook_quantity = raw_values.get("workbook_quantity")
            if per_unit_import(line):
                apply_unit_line(line, order_quantity, require_complete=require_complete)
            elif purchase_usage_line(line):
                recalculate_usage(line, order_quantity, require_complete=require_complete)
            elif workbook_quantity is not None and line.section.title.strip() not in {"裁剪明细", "包材类"}:
                _apply_workbook_usage(line, workbook_quantity, require_complete=require_complete)
            elif is_meter_fabric_section(line.section):
                line.unit = "米"
                if line.unit_consumption.strip():
                    consumption = decimal_quantity(line.unit_consumption, "unit_consumption")
                    with localcontext() as ctx:
                        ctx.prec = 64
                        total = decimal_quantity(consumption * Decimal(order_quantity), "total_purchase_quantity")
                    line.total_consumption = format(total, "f")
                    line.total_purchase_quantity = format(total, "f")
                elif require_complete:
                    raise ValidationError({"sections": f"{label}请填写每个成品的面料耗米。"})
                else:
                    line.total_consumption = line.total_purchase_quantity = ""
            elif line.section.title.strip() == "包材类":
                units_per_box = str((line.raw_values or {}).get("units_per_box", "")).strip()
                if units_per_box:
                    quantity = packaging_quantity(units_per_box=units_per_box, order_quantity=order_quantity)
                    line.total_consumption = line.total_purchase_quantity = str(quantity)
                elif require_complete or not tolerate_legacy:
                    raise ValidationError({"sections": f"{label}请填写用量（多少成品用一份）。"})
                else:
                    line.total_consumption = line.total_purchase_quantity = ""
    except MaterialFlowValueError as error:
        if not tolerate_legacy or any((line.raw_values or {}).get(field) not in (None, "")
                                     for field in ("source_purchase_allowance_percent", "source_raw_bar_length_m", "purchase_allowance_mode")):
            raise ValidationError({"sections": f"{label}：{error}"}) from error
        for field in PIPE_FIELDS:
            setattr(line, field, None)
        line.branch_count = line.original_material_length = line.total_purchase_quantity = ""
        line.raw_values = {**(line.raw_values or {}), "tube_cut_length_m": ""}
        if line.section.title.strip() == "包材类":
            line.total_consumption = line.total_purchase_quantity = ""
    if catalog_material and line.section.section_type != "PROFILE":
        from .workbook_catalog import workbook_unit_key
        selected_unit = line.material_selection_snapshot["unit_name"]
        source_unit = (raw_values.get("workbook_quantity") or {}).get("unit")
        if source_unit and workbook_unit_key(source_unit) != workbook_unit_key(selected_unit):
            raise ValidationError({"sections": f"{label}的原表用量单位是「{source_unit}」，所选原料单位是「{selected_unit}」，请核对数量和单位。"})
        line.unit = selected_unit
    if require_complete and not catalog_material and line.section.title.strip() != "裁剪明细":
        if line.section.title.strip() == "辅料类" and material is None:
            raise ValidationError({"sections": f"{label}尚未关联库存原料，请保存 BOM 以自动关联原料。"})
        if (expected and (material is None or material.item_type != "MATERIAL")) or not line.unit.strip() or line.unit.strip() in {"-", "—", "/"}:
            if line.section.section_type == "PROFILE" and material is None:
                raise ValidationError({"sections": f"{label}尚未关联有效管材原料，请补齐管材参数并保存，系统会自动关联原料。"})
            if is_meter_fabric_section(line.section) and material is None:
                raise ValidationError({"sections": f"{label}尚未关联有效面料原料，请补齐材质、规格、门幅和颜色并保存，系统会自动关联原料。"})
            raise ValidationError({"sections": f"{label}请关联有效原材料并补齐单位。"})


def _missing_source_details(piece):
    """仓库靠来源原料的这几项分清裁片是哪一种货。缺了就说清楚是哪一行、缺什么。"""
    from apps.inventory.public_stock_identity import _EMPTY_VALUES
    source = piece.fabric_source_line
    checks = [("specification", "还没选规格")]
    if not source.material_catalog_id:
        checks += [("material", "还没填材质"), ("unit", "还没选单位")]
    title = source.section.title.strip().removesuffix("类")
    return {(source.section.line_number, source.line_number, order): f"{title}第 {source.line_number} 行“{source.part_name}”{text}"
            for order, (field, text) in enumerate(checks) if str(getattr(source, field) or "").strip() in _EMPTY_VALUES}


def validate_fabric_links(lines, *, require_complete=False):
    current = {line.pk: line for line in lines}
    missing = {}
    for line in lines:
        if is_cut_piece(line) or is_sewn_part(line):
            label = "部位" if is_sewn_part(line) else "裁片"
            source = current.get(line.fabric_source_line_id)
            if line.fabric_source_line_id:
                if source is None or source.section.bom_id != line.section.bom_id or not is_cut_piece_source(source):
                    raise ValidationError({"sections": f"{label}第 {line.line_number} 行须选择本 BOM 保留的面料或辅料原料。"})
                line.fabric_source_line = source
            if require_complete:
                if source is None:
                    # 旧部位可不选归属面布；裁片仍须有实际裁剪原料。
                    if is_sewn_part(line):
                        continue
                    raise ValidationError({"sections": f"裁片第 {line.line_number} 行请选择来源原料。"})
                if source.material_catalog_id:
                    from apps.material_catalog.saved_selection import validate_saved_material
                    validate_saved_material(source.material_selection_snapshot, material_catalog_id=source.material_catalog_id)
                else:
                    material, _ = resolve_bom_line_raw_material(source)
                    if (material is None or material.item_type != "MATERIAL" or material.unit.status != "ACTIVE"
                            or material.unit.archived_at is not None):
                        raise ValidationError({"sections": f"{label}第 {line.line_number} 行的来源尚未关联有效库存原料。"})
                # 确认时与后续库存使用相同实物属性校验，避免确认后才发现原料规格缺失。
                if is_cut_piece(line):
                    if found := _missing_source_details(line):
                        missing.update(found)  # 几个裁片用同一块料，只说一次
                        continue
                    from apps.inventory.part_flow_identity import _piece_properties
                    _piece_properties(line)
            continue
        if line.section.title.strip() != "裁剪明细":
            if line.fabric_source_line_id:
                raise ValidationError({"sections": "只有裁剪明细可以设置来源面料。"})
            continue
        if line.fabric_source_line_id:
            source = current.get(line.fabric_source_line_id)
            if (source is None or source.section.bom_id != line.section.bom_id
                    or not (is_meter_fabric_section(source.section) or is_meter_raw_cotton_line(source))):
                raise ValidationError({"sections": f"裁剪第 {line.line_number} 行须选择本 BOM 保留的面料或米制棉类原料行。"})
            line.fabric_source_line = source
            if source.material_catalog_id:
                snapshot = source.material_selection_snapshot
                if not (is_meter_raw_cotton_line(source) or (
                        snapshot.get("category_key") == "FABRIC" and snapshot.get("processing_state") == "RAW")):
                    raise ValidationError({"sections": "来源必须是本 BOM 的基础面料或米制棉类原料。"})
                continue
            material, error = resolve_cutting_fabric_material(line)
            if error or material is None:
                source_values = source.raw_values or {}
                # 草稿允许尚未建立库存映射；已填但失效的原料、错误来源及正式确认仍须拦截。
                unmapped_draft = (not require_complete and not source.fabric_source_line_id
                                  and not any(source_values.get(key) for key in DIRECT_RAW_MATERIAL_SOURCE_KEYS)
                                  and not source_values.get("source_accessory_material_id"))
                if unmapped_draft and source_values.get("source_fabric_material_id"):
                    try:
                        unmapped_draft = FabricMaterial.objects.filter(
                            pk=source_values["source_fabric_material_id"], archived_at__isnull=True,
                            inventory_raw_material_id__isnull=True,
                        ).exists()
                    except (DjangoValidationError, TypeError, ValueError):
                        unmapped_draft = False
                if not unmapped_draft:
                    raise ValidationError({"sections": f"裁剪第 {line.line_number} 行的来源面料第 {source.line_number} 行未关联有效米制面料原料，请补齐该面料行的材质、规格、门幅和颜色后保存。"})
        if require_complete and not line.fabric_source_line_id:
            raise ValidationError({"sections": f"裁剪第 {line.line_number} 行请关联来源面料。"})
    if missing:
        raise ValidationError({"sections": "；".join(missing[key] for key in sorted(missing)) + "，请补上再确认。"})


def validate_used_components(bom, lines):
    """确认只检查已使用额度，不提前建账；即使删除全部管材也必须检查谱系。"""
    from apps.material_issues.models import OrderMaterialRequirement
    components = {line.component_identity: line for line in lines if line.section.section_type == "PROFILE"}
    if len(components) != sum(line.section.section_type == "PROFILE" for line in lines):
        raise ValidationError({"sections": "当前 BOM 存在重复部位编号。"})
    for requirement in OrderMaterialRequirement.objects.select_for_update().filter(production_task_id=bom.production_task_id).order_by("pk"):
        used = requirement.internal_issued_quantity + requirement.outsourcing_issued_quantity
        if not used:
            continue
        if requirement.measurement_kind == "OTHER" and requirement.section_code == "PROFILE":
            raise ValidationError({"sections": "存在旧口径管材发料，无法自动继承部位，请先处理历史来源。"})
        if requirement.measurement_kind != "PIPE" or requirement.product_line_id != bom.product_line_id:
            continue
        line = components.get(requirement.component_identity)
        if line is None:
            raise ValidationError({"sections": "不能删除已经发料的管材部位，也不能用新部位替代其历史额度。"})
        material, _ = resolve_bom_line_raw_material(line)
        previous = requirement.contributions.order_by("-created_at").first()
        old_length = (previous.calculation_basis or {}).get("cutting_length_mm") if previous else None
        if (material is None or material.pk != requirement.raw_material_id
                or line.pieces_per_bar != requirement.pieces_per_bar
                or Decimal(line.raw_bar_length_m) != requirement.raw_bar_length_m
                or old_length != line.cutting_length_mm
                or pipe_plan_for_line(line, order_quantity=bom.order_quantity)["allowance_pieces"] < used):
            raise ValidationError({"sections": "该部位已经发料，不能修改原料、切割参数或将额度减至已发支数以下。"})
