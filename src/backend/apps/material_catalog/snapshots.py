"""新业务创建时冻结所选材料内容；下游复制快照，不能重新读取目录覆盖。"""
import hashlib
import json
from uuid import UUID

from rest_framework.exceptions import ValidationError

from .definitions import RETIRED_PACKAGING_FIELDS, SPRAY_FIELDS, CATEGORY_TEMPLATES
from .colors import COLOR_FIELDS, catalog_color_metadata, color_metadata, uses_product_color_identity
from .models import MaterialScope
from .selectors import require_catalog_unit


def build_material_snapshot(*, catalog, scope, processing_state, attributes, unit_id, required_fields, completed_craft=None,
                            semi_kind=None, product_color=None, color_option=None, inherited_attributes=()):
    if catalog.archived_at is not None:
        raise ValidationError({"material_catalog_id": "原料品名已归档。"})
    if scope not in MaterialScope.values or (scope == MaterialScope.SPRAY and not catalog.spray_enabled):
        raise ValidationError({"scope": "该品名未启用所选属性组。"})
    fields = {field["key"]: MaterialScope.BASE for field in CATEGORY_TEMPLATES[catalog.category_key][catalog.template_key]["fields"] if field["kind"] != "unit"}
    if catalog.category_key == "PACKAGING":
        fields = {key: value for key, value in fields.items() if key not in RETIRED_PACKAGING_FIELDS}
    if scope == MaterialScope.SPRAY:
        fields.update({field["key"]: MaterialScope.SPRAY for field in SPRAY_FIELDS if field["kind"] != "unit"})
    if not isinstance(attributes, dict) or not attributes or any(key not in fields for key in attributes):
        raise ValidationError({"attributes": "包含当前品名不支持的属性。"})
    selected = {}
    for key, value in attributes.items():
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 300:
            raise ValidationError({"attributes": f"{key}必须为非空属性文字，且不超过300字。"})
        selected[key] = value.strip()
    # 维护档案允许逐步补选项；业务入口沿用自己的必要字段，不能把可选字段全部强制必填。
    if not set(required_fields).issubset(fields):
        raise ValueError("调用方的必要属性不属于当前模板。")
    missing = [key for key in required_fields if not selected.get(key) or selected[key] in {"/", "-", "—"}]
    if missing:
        raise ValidationError({"attributes": "缺少具体材料必要属性：" + "、".join(missing)})
    values = list(catalog.attribute_values.filter(archived_at__isnull=True))
    metadata = catalog_color_metadata(color_option) if color_option else color_metadata(product_color) if product_color else {}
    if metadata and (not uses_product_color_identity(catalog, scope)
            or metadata["color_name"] != selected.get("color")):
        raise ValidationError({"product_color_id": "普通颜色与当前基础属性不匹配。"})
    shape = next((row for row in values if row.scope == MaterialScope.BASE and row.field_key == "shape" and row.value == selected.get("shape")), None)
    for key, value in selected.items():
        if catalog.category_key in {"FABRIC_SEMI", "PACKAGING"} and key in inherited_attributes:
            continue
        if key == "color" and color_option is not None:
            if not any(row.pk == color_option.pk and row.scope == fields[key] and row.field_key == key for row in values):
                raise ValidationError({"color": "请选择当前品名的有效颜色。"})
            continue
        if not any(row.scope == fields[key] and row.field_key == key and
                   (row.product_color_id == product_color.pk if key == "color" and product_color is not None
                    else row.product_color_id is None and row.value == value and not row.color_card and not row.color_code) and
                   (key != "section_size" or (shape is not None and row.parent_id == shape.pk)) for row in values):
            raise ValidationError({"attributes": f"{key}不是当前品名/形状的有效选项，请在当前品名中补充后重选。"})
    unit = require_catalog_unit(catalog, scope, unit_id=unit_id)
    if processing_state not in {"RAW", "PROCESSED"}:
        raise ValidationError({"processing_state": "请选择明确的原料或加工结果状态。"})
    if catalog.category_key == "FABRIC_SEMI" and processing_state != "PROCESSED":
        raise ValidationError({"processing_state": "裁片须保留实际加工结果状态。"})
    processed = processing_state == "PROCESSED"
    # 目录范围不是已完成工艺；加工调用方沿用既有库存工艺校验及车缝归并规则。
    craft = None
    if processed:
        if not isinstance(completed_craft, dict) or set(completed_craft) != {"id", "craft_type", "code"}:
            raise ValidationError({"completed_craft": "半成品须提供既有工艺ID、类型和代码。"})
        try:
            craft_id = str(UUID(str(completed_craft["id"])))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValidationError({"completed_craft": "已完成工艺ID无效。"}) from exc
        if completed_craft["craft_type"] not in {"INTERNAL", "EXTERNAL"} or not isinstance(completed_craft["code"], str) or not completed_craft["code"].strip():
            raise ValidationError({"completed_craft": "已完成工艺类型或代码无效。"})
        if semi_kind not in {"PIPE", "CUTTING", "HARDWARE"}:
            raise ValidationError({"semi_kind": "半成品须提供既有种类。"})
        craft = {"id": craft_id, "craft_type": completed_craft["craft_type"], "code": completed_craft["code"].strip()}
    elif completed_craft is not None or semi_kind is not None:
        raise ValidationError({"completed_craft": "原料不能伪造已完成工艺。"})
    display_values = [" ".join(filter(None, (metadata["color_card"], metadata["color_code"], metadata["color_name"])))
                      if key == "color" and metadata else value for key, value in selected.items()]
    return {
        "schema_version": 1, "catalog_id": str(catalog.pk), "catalog_version": catalog.updated_at.isoformat(),
        "category_key": catalog.category_key, "template_key": catalog.template_key, "name": catalog.name,
        "scope": scope, "processing_state": "PROCESSED" if processed else "RAW",
        "processing_stage": craft["code"] if craft else "RAW", "completed_craft": craft, "semi_kind": semi_kind,
        "attributes": selected, "unit_id": str(unit.pk), "unit_name": unit.unit_name,
        "display_name": " / ".join([catalog.name, *display_values, unit.unit_name]), **metadata,
    }


def material_identity_key(snapshot):
    """仓库、库区、品质仍由库存层作为独立维度；来源与目录版本不参与材料身份。"""
    content = {key: snapshot[key] for key in ("catalog_id", "processing_state", "processing_stage", "completed_craft", "semi_kind", "attributes", "unit_id")}
    if snapshot.get("product_color_id") or snapshot.get("color_card") or snapshot.get("color_code"):
        # 新颜色身份参与区分；旧快照没有此标识时仍使用原算法，不能重算改变旧库存身份。
        content.update({key: snapshot.get(key, "") for key in COLOR_FIELDS})
    encoded = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf8")).hexdigest()


def renamed_catalogs(catalog_ids):
    """已归档并改用别的品名的档案：旧编号 → 现在用的编号。料没变，只是换了档案。"""
    from .models import MaterialCatalog
    current = {str(pk): str(pk) for pk in catalog_ids if pk}
    for _ in range(10):  # 可能先后改过几次名
        moved = {str(old): str(new) for old, new in MaterialCatalog.objects.filter(
            pk__in=set(current.values()), replacement_catalog__isnull=False).values_list("pk", "replacement_catalog_id")}
        if not moved:
            break
        current = {old: moved.get(new, new) for old, new in current.items()}
    return {old: new for old, new in current.items() if old != new}
