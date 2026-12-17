from apps.boms.models import BomLine

from .services import _json_hash


def sewing_specification(value):
    text = (value or '').strip()
    return '未知' if text in {'', '/', '—', '-', '--', '–', 'N/A', 'n/a', 'NULL', 'null'} else text


def _processing_attributes(snapshot, specification):
    # 同一尺寸可能同时出现在主规格、size 和 specification，重复填写不代表另一种做法。
    attrs = snapshot.get('attributes') or {}
    sizes = sorted({str(attrs[key]).strip() for key in ('size', 'specification') if attrs.get(key)}
                   - {str(specification or '').strip(), '未知', '—', ''})
    return (sizes, {key: value for key, value in attrs.items() if key not in {'color', 'size', 'specification'}})


def _material(line, specification=None):
    snapshot = line.material_selection_snapshot or {}
    if specification is None:
        specification = line.specification
    attributes = _processing_attributes(snapshot, specification)
    return (line.material_catalog_id, snapshot.get('name'), snapshot.get('template_key'), attributes,
            snapshot.get('processing_state'), snapshot.get('completed_craft'), line.material, specification, line.unit)


def _component(line, specification=None):
    source = line.fabric_source_line
    fabric = (_material(source), source.part_name, source.weight_grams,
              (source.raw_values or {}).get('fabric_width')) if source else None
    return (_material(line, specification), line.part_name, line.notes, line.pieces_per_part, line.parts_per_product,
            line.cutting_pieces_per_set, line.cutting_sets_per_product, line.fabric_meters_per_piece,
            line.fabric_meters_per_set, fabric)


def _sewing_part_key(line, *, normalize):
    def component(item):
        return _component(item, sewing_specification(item.specification) if normalize else item.specification)

    children = sorted(_json_hash(component(piece)) for piece in line.cut_pieces.all())
    return 'v2:' + _json_hash([line.component_kind, component(line), children]) if children else None


def fabric_plan_part_key(line, *, normalize=True):
    """仅供建单表格跨款色比较。来源行 ID 和颜色不参与，库存与保存仍使用原身份。"""
    if line.component_kind == 'SEWN_PART':
        return _sewing_part_key(line, normalize=normalize)
    if not line.fabric_source_line_id or (line.component_kind == 'CUT_PIECE' and not line.parent_part_id):
        return None
    parent = line.parent_part if line.component_kind == 'CUT_PIECE' else None
    # 旧版裁片指纹包含部位原始规格，但没有另外保存该规格。
    normalized_piece = parent is not None and normalize
    def spec(item):
        return sewing_specification(item.specification) if normalized_piece else item.specification
    return ('v3:' if normalized_piece else 'v2:') + _json_hash([line.component_kind, _component(line, spec(line)),
                       (parent.part_name, spec(parent), parent.parts_per_product, parent.unit) if parent else None])


def legacy_fabric_part_keys(order):
    printing = order.source_snapshot.get('screen_print_pieces')
    kind = 'CUT_PIECE' if printing else 'SEWN_PART'
    rows = {row['component_identity']: row for row in order.source_snapshot.get('rows', [])
            if (row.get('fabric_plan_part_key') or '').startswith('v2:')
            and row.get('snapshot', {}).get('component_kind') == kind
            and (printing or any(p.get('specification') != sewing_specification(p.get('specification'))
                    for p in (row, *row['snapshot'].get('pieces', []))))}
    if not rows:
        return {}
    # 旧哈希包含加工备注等未另存的字段。只有原 BOM 完整复现冻结哈希时，才换算空规格。
    lines = BomLine.objects.filter(section__bom_id=order.bom_id, component_identity__in=rows,
            component_kind=kind).select_related('fabric_source_line')
    lines = lines.select_related('parent_part') if printing else lines.prefetch_related('cut_pieces__fabric_source_line')
    return {str(line.component_identity): fabric_plan_part_key(line) for line in lines
            if fabric_plan_part_key(line, normalize=False) == rows[str(line.component_identity)]['fabric_plan_part_key']}


def saved_fabric_plan_key(row, legacy_keys=None):
    key = row.get('fabric_plan_part_key')
    if key and key.startswith(('v2:', 'v3:')):
        return (legacy_keys or {}).get(row.get('component_identity'), key)
    # 已保存的单据只比较当时冻结的裁片、布料和加工属性，不用现行 BOM 重算。
    def component(part):
        selection = part.get('component_material_selection_snapshot') or {}
        fabrics = part.get('component_source_materials') or []
        sources = sorted(tuple(str(fabric.get(k) or '') for k in ('name', 'material', 'fabric_spec', 'width', 'unit'))
                         for fabric in fabrics)
        spec = part.get('specification')
        if snapshot.get('component_kind') in {'SEWN_PART', 'CUT_PIECE'}:
            spec = sewing_specification(spec)
        return (part.get('part_name'), spec, part.get('unit'), part.get('pieces_per_part'),
                selection.get('name'), _processing_attributes(selection, spec), sources)

    snapshot = row.get('snapshot') or {}
    if not row.get('component_source_materials') or not row.get('part_name'):
        return key
    children = sorted(_json_hash(component(piece)) for piece in snapshot.get('pieces', []))
    return _json_hash([snapshot.get('component_kind'), row.get('parent_name') or snapshot.get('parent_name'),
                       component(row), children])
