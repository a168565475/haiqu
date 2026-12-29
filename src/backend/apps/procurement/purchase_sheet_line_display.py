"""采购合同明细的规格、物料属性与颜色分栏，不修改历史快照。"""
from .set_pricing import sheet_set_description


COLOR_KEYS = {
    "hardware_color", "plastic_color", "fabric_color_name", "accessory_color", "packaging_color",
}


def _text(value):
    return str(value).strip() if value is not None else ""


def purchase_sheet_line_display(line, *, sample_source=False):
    specification = _text(line.get("specification"))
    material = _text(line.get("material"))
    remark = _text(line.get("remark"))
    attributes = [f"材质：{material}"] if material else []
    if description := sheet_set_description(line):
        attributes.append(description)
    colors = [remark] if sample_source and remark else []
    selected = line.get("material_selection_snapshot")
    if line.get("material_catalog_id") and isinstance(selected, dict):
        from apps.material_catalog.saved_selection import validate_saved_material
        from apps.material_catalog.definitions import CATEGORY_TEMPLATES, SPRAY_FIELDS
        selected = validate_saved_material(selected, material_catalog_id=line["material_catalog_id"])
        labels = {field["key"]: field["label"] for field in [*CATEGORY_TEMPLATES[selected["category_key"]][selected["template_key"]]["fields"], *SPRAY_FIELDS]}
        for key, value in selected["attributes"].items():
            if key == "color":
                colors.append(value)
            elif key not in {"material", "flow_unit", "unit"}:
                attributes.append(f"{labels.get(key, key)}：{value}")
        if remark and not sample_source:
            attributes.append(f"要求：{remark}")
        return {"specification": specification, "attributes": "；".join(attributes), "color": " / ".join(dict.fromkeys(colors))}
    snapshot = line.get("material_attributes_snapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    fields = snapshot.get("fields")
    for field in fields if isinstance(fields, list) else []:
        if not isinstance(field, dict):
            continue
        key, label, value = (_text(field.get(name)) for name in ("key", "label", "value"))
        if not label or not value or key == "tube_coating_color" or label == "喷塑颜色":
            continue
        if key in {"part_name", "material", "specification", "flow_unit", "unit"} or label in {"品名", "部件名称", "材质", "规格", "流转单位", "可用单位"}:
            continue
        is_color = not sample_source and (key in COLOR_KEYS or label == "颜色")
        target = colors if is_color else attributes
        text = value if is_color else f"{label}：{value}"
        if text not in target:
            target.append(text)
    if not sample_source and remark and f"要求：{remark}" not in attributes:
        attributes.append(f"要求：{remark}")
    return {"specification": specification, "attributes": "；".join(attributes), "color": " / ".join(colors)}
