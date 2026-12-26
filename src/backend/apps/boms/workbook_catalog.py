"""将原表的明确属性与既有的品名、基础选项逐项核对。"""
import re
import unicodedata
from copy import copy, deepcopy
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.material_catalog.colors import catalog_color_metadata, uses_product_color_identity
from apps.material_catalog.definitions import CATEGORY_TEMPLATES
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.writing import display_value
from .catalog_selection import SECTION_CATEGORIES, apply_catalog_selection


def _key(text):
    value = unicodedata.normalize("NFKC", str(text or "")).strip().casefold()
    value = re.sub(r"\s*([×*])\s*", "*", value).translate(str.maketrans("фø∅⌀", "φφφφ"))
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return format(Decimal(value).normalize(), "f")
    return value


def workbook_unit_key(unit):
    value = _key(unit)
    return {"pcs": "个", "pc": "个", "m": "米", "kg": "千克", "公斤": "千克", "g": "克"}.get(value, value)


def _color_identifier(field, value):
    value = _key(value)
    if field == "color_card":
        return value.removesuffix("色卡")
    return value.strip("#") if re.fullmatch(r"#?\d+#?", value) else value


def _detail_text(detail):
    if isinstance(detail, dict):
        return " ".join(_detail_text(value) for value in detail.values())
    if isinstance(detail, list):
        return " ".join(_detail_text(value) for value in detail)
    return str(detail)


def _source_attributes(line, catalog):
    raw = line.raw_values
    material = line.material if line.material not in {"标准件", "非标件", "定制件", "五金件", "塑料件"} else ""
    attrs = {"material": material}
    category, template = catalog.category_key, catalog.template_key
    if category == "TUBE":
        shape, size = raw.get("tube_shape", ""), raw.get("tube_diameter", "")
        if shape in {"Φ", "Ф", "φ", "Ø", "∅", "⌀", "圆管"}:
            shape = "圆管" if re.fullmatch(r"\d+(?:\.\d+)?", size) else ""
        if material in {"铁", "铁管", "铝", "铝管"}:
            metal = material.removesuffix("管")
            attrs["material"] = f"{metal}-{line.hardness}" if line.hardness else metal
        attrs.update(shape=shape, section_size=size, thickness=raw.get("tube_thickness"))
    else:
        spec_key = ("size" if template in {"CARTON", "BAG", "FABRIC_SEMI"}
                    else "fabric_spec" if template == "FABRIC" else "specification")
        if line.specification:
            attrs[spec_key] = line.specification
        color_key = {"HARDWARE": "hardware_color", "PLASTIC": "plastic_color", "PACKAGING": "packaging_color",
                     "AUXILIARY": "accessory_color", "FABRIC": "fabric_color_name"}.get(category)
        attrs["color"] = raw.get(color_key)
        if category == "FABRIC":
            attrs.update(width=raw.get("fabric_width"), thickness=raw.get("workbook_fabric_thickness"))
        if template == "COTTON" or (category == "FABRIC" and template == "AUXILIARY_GENERAL"):
            attrs["gram_weight"] = raw.get("workbook_gram_weight")
        if template == "PACKAGING_GENERAL":
            attrs.update(width=raw.get("workbook_packaging_width"), thickness=raw.get("workbook_packaging_thickness"))
        if category == "PACKAGING":
            shapes = set(re.findall(r"半盖|全盖|天地盖", line.part_name))
            attrs["box_type"] = raw.get("workbook_box_type") or (shapes.pop() if len(shapes) == 1 else "")
        if category == "PLASTIC":
            attrs["tube_size"] = raw.get("workbook_tube_size") or raw.get("tube_size")
        if category == "AUXILIARY" and line.part_name == "塑粉" and attrs["color"]:
            from apps.reference_data.models import TubeCoatingColor
            color = attrs["color"]
            names = [color, color.removesuffix("喷塑").strip()]
            active = set(TubeCoatingColor.objects.filter(status="ACTIVE", archived_at=None, color_name__in=names)
                         .values_list("color_name", flat=True))
            attrs["color"] = next((name for name in names if name in active), color)
    return {key: str(value).strip() for key, value in attrs.items() if value and str(value).strip() not in {"", "/", "-", "—"}}


class WorkbookCatalogMatcher:
    def __init__(self, request):
        self.request = request
        self.catalogs = {}
        self.versions = {}

    def match(self, line, *, attributes=None):
        """在内存中更新该行；返回空串表示已匹配。调用方保存 BOM 行。"""
        if line.material_catalog_id:
            return ""
        if not self.request or not self.request.user.has_perm("material_catalog.view_materialcatalog"):
            reason = "当前操作身份没有选择品名目录的权限。"
        else:
            reason = self._match(line, attributes)
        if reason:
            line.raw_values["workbook_catalog_issue"] = reason
        else:
            line.raw_values.pop("workbook_catalog_issue", None)
            if not line.raw_values.get("import_review_reasons"):
                line.raw_values.pop("import_material_matching_deferred", None)
        return reason

    def _match(self, line, overrides):
        category = SECTION_CATEGORIES.get(line.section.title.strip())
        if not category:
            return "请先确认原料类别。"
        key = (category, line.part_name.strip())
        if key not in self.catalogs:
            self.catalogs[key] = MaterialCatalog.objects.filter(category_key=key[0], name__in={key[1], display_value(key[1])},
                archived_at__isnull=True).prefetch_related("attribute_values__product_color", "allowed_units__unit").first()
        catalog = self.catalogs[key]
        if catalog is None:
            return f"当前类别缺少同名品名「{line.part_name}」。"
        rows = [row for row in catalog.attribute_values.all() if row.archived_at is None and row.scope == "BASE"]
        if category == "FABRIC_SEMI":
            if not line.component_kind:
                return "请核实裁片或车缝部位及对应的面料。"
            # 部位/裁片的品名引用沿用组件规则，尺寸等身份属性必须与原表相符。
            attrs = {"size": line.specification} if line.specification else {}
        else:
            attrs = _source_attributes(line, catalog)
        attrs.update(overrides or {})
        fields = {item["key"]: item["label"] for item in CATEGORY_TEMPLATES[category][catalog.template_key]["fields"]}
        if category == "TUBE":
            missing = [fields[k] for k in ("shape", "section_size", "thickness", "material") if not attrs.get(k)]
            if missing:
                return "管材缺少已确定的" + "、".join(missing) + "。"
        selected, color_identity, shape = {}, {}, None
        for field, value in attrs.items():
            wanted = _key(value)
            matches = [row for row in rows if row.field_key == field and _key(row.value) == wanted]
            if field == "section_size":
                matches = [row for row in matches if shape and row.parent_id == shape.pk]
            if field == "color" and uses_product_color_identity(catalog):
                card, code = line.raw_values.get("fabric_color_card"), line.raw_values.get("fabric_color_code")
                matches = [row for row in matches if (row.product_color is None or
                        (row.product_color.status == "ACTIVE" and row.product_color.archived_at is None)) and
                    all(not expected or _color_identifier(key, catalog_color_metadata(row)[key]) == _color_identifier(key, expected)
                        for key, expected in (("color_card", card), ("color_code", code)))]
            if len(matches) != 1:
                return f"品名「{catalog.name}」的{fields.get(field, field)}「{value}」未找到唯一有效选项。"
            option = matches[0]
            selected[field] = option.value
            if field == "shape":
                shape = option
            if field == "color" and uses_product_color_identity(catalog):
                color_identity = catalog_color_metadata(option)
        if category not in {"FABRIC_SEMI", "TUBE"} and "color" not in selected and any(
            row.field_key == "color" and row.value.strip() not in {"", "/", "-", "无颜色"} for row in rows
        ):
            return f"品名「{catalog.name}」有颜色选项，原表尚未确定该行颜色。"
        selection = {"scope": "BASE", "processing_state": "RAW", "attributes": selected,
                     "catalog_version": catalog.updated_at.isoformat(), **color_identity}
        if category == "FABRIC_SEMI":
            selection.update(unit_name=line.unit, processing_state="PROCESSED")
        else:
            source_unit = "根" if category == "TUBE" else line.unit
            units = [r.unit for r in catalog.allowed_units.all() if r.scope == "BASE" and r.archived_at is None
                     and r.unit.status == "ACTIVE" and r.unit.archived_at is None
                     and workbook_unit_key(r.unit.unit_name) == workbook_unit_key(source_unit)]
            units = [u for u in units if _key(u.unit_name) == _key(source_unit)] or units
            if len(units) != 1:
                return f"品名「{catalog.name}」未找到唯一与原件单位「{line.unit}」等价的选项。"
            selection["unit_id"] = units[0].pk
        data = {"material_catalog_id": catalog.pk, "material_selection": selection}
        candidate = copy(line)
        candidate.raw_values = deepcopy(line.raw_values)
        try:
            apply_catalog_selection(candidate, data, old=None, request=self.request, persist=False,
                versions=self.versions, allow_public_creation=False, require_catalog_options=True,
                require_tube_length=False, require_fabric_meter=True)
        except ValidationError as error:
            return f"品名「{catalog.name}」待核，{_detail_text(error.detail)}"
        for field in ("material_catalog_id", "material_selection_snapshot", "material_quantity", "part_name",
                      "material", "unit", "category", "raw_material", "raw_values"):
            setattr(line, field, getattr(candidate, field))
        if category != "TUBE":
            line.specification = candidate.specification
        return ""
