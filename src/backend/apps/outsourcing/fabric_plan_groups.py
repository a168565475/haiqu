from .services import _json_hash


def _material(line):
    snapshot = line.material_selection_snapshot or {}
    attributes = {key: value for key, value in snapshot.get('attributes', {}).items() if key != 'color'}
    return (line.material_catalog_id, snapshot.get('name'), snapshot.get('template_key'), attributes,
            snapshot.get('processing_state'), snapshot.get('completed_craft'), line.material, line.specification, line.unit)


def _component(line):
    source = line.fabric_source_line
    fabric = (_material(source), source.part_name, source.weight_grams,
              (source.raw_values or {}).get('fabric_width')) if source else None
    return (_material(line), line.part_name, line.notes, line.pieces_per_part, line.parts_per_product,
            line.cutting_pieces_per_set, line.cutting_sets_per_product, line.fabric_meters_per_piece,
            line.fabric_meters_per_set, fabric)


def fabric_plan_part_key(line):
    """仅供建单表格跨款色比较。来源行 ID 和颜色不参与，库存与保存仍使用原身份。"""
    if line.component_kind == 'SEWN_PART':
        children = sorted(_json_hash(_component(piece)) for piece in line.cut_pieces.all())
        return _json_hash([line.component_kind, _component(line), children]) if children else None
    if not line.fabric_source_line_id or (line.component_kind == 'CUT_PIECE' and not line.parent_part_id):
        return None
    parent = line.parent_part if line.component_kind == 'CUT_PIECE' else None
    return _json_hash([line.component_kind, _component(line),
                       (parent.part_name, parent.specification, parent.parts_per_product, parent.unit) if parent else None])
