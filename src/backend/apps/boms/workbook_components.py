"""来源面料按采购合并块计一次，部位和裁片只承载制造关系。"""
import re
from collections import defaultdict
from decimal import Decimal

from openpyxl.utils.cell import column_index_from_string, get_column_letter


_DENIER = re.compile(r'\d+(?:D?\s*[*×xX]\s*\d+)?\s*D(?=PE|PU|PVC|[^a-z]|$)', re.I)
_DENSE_CLOTH = re.compile(r'\d+\s*[*×xX]\s*\d+(?=\s*加密)')
_MEASURE = r'\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?(?:\s*(?:cm|mm|厘米|毫米))?'
_DIMENSION = re.compile(rf'(?:长\s*)?{_MEASURE}\s*[*×xX]\s*(?:宽\s*)?{_MEASURE}'
                        rf'(?:\s*[*×xX]\s*{_MEASURE})?|[ΦФφØ∅⌀]\s*{_MEASURE}', re.I)
_WIDTH = re.compile(r'(\d+(?:\.\d+)?)\s*(?:m|米)?\s*[/／]?\s*门幅|门幅\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:m|米)?', re.I)
_COTTON_THICKNESS = re.compile(r'(\d+(?:\.\d+)?)\s*(?:mm|毫米)\s*厚|厚(?:度)?\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)', re.I)
_GRAMS_PER_AREA = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(?:g|克)\s*[/／]\s*(?:平方米|平方|㎡|m[²2])', re.I)
_SOURCE_KINDS = (('珍珠棉', '珍珠棉'), ('网布', '网布'), ('普网', '网布'), ('特斯林', '网布'),
                 ('牛津布', '布料'), ('涤纶布', '布料'), ('涤棉', '布料'), ('帆布', '布料'))
_COLOR = re.compile(r'[黑白灰蓝绿红黄橙紫粉米]{2,6}条纹|黑色六角普网|深碳灰|军绿|墨绿|目绿|深蓝|宝[蓝兰]|藏青|大红|银灰|深灰|浅灰|玫红|桔红|桔黄|果绿|冷灰|油绿|'
                    r'黑灰|黑色|白色|绿色|蓝色|红色|灰色|粉色|黄色|桔色|橘色|米色|任意色')


def _fabric_color(text, color_cell):
    custom = re.search(r'(永前定色)(?:[（(]([A-Za-z0-9_-]+)[）)])?', text)
    artwork = re.search(r'([\u4e00-\u9fff]{1,6}色卡[A-Za-z0-9-]*|黄秀|永前)\s*[/／]?\s*[#＃]?\s*(\d+)\s*[#＃]?', text)
    card = custom.group(1) if custom else artwork.group(1) if artwork else ''
    code = (custom.group(2) if custom else '') or (artwork.group(2) if artwork else '')
    numbered = re.search(r'[#＃]\s*(\d+)|(?<!\d)(\d+)\s*[#＃]', text)
    if not code and numbered:
        code = next(g for g in numbered.groups() if g)
    names = list(dict.fromkeys(m.group() + ('色' if text[m.end():].startswith('色') and not m.group().endswith('色') else '')
                               for m in _COLOR.finditer(text)))
    # 色号后只写一个“灰”等字也是原表颜色，必须位于明确色号和分隔符之间。
    short_colors = re.findall(r'(?:[#＃]\s*\d+\s*号?|\d+\s*[#＃号])\s*([黑白灰蓝绿红黄橙紫粉米])(?=\s*(?:$|[/／；;，,]))', text)
    names = list(dict.fromkeys([*names, *short_colors]))
    if len(names) == 1:
        color = names[0]
    elif re.fullmatch(r'[\u4e00-\u9fff]{1,8}色', color_cell):
        color = color_cell
    else:
        color = ''
    pantones = re.findall(r'潘通\s*([0-9][0-9-]*\s*(?:TCX|TPG|[CU]))', text, re.I)
    if len(pantones) > 1 and '拼接' in text:
        color = '和'.join('潘通' + s for s in pantones) + '拼接'
    return color, card, code


def fabric_merge_ranges(grid, first_row, last_row):
    return sorted(span for span in grid.merges if first_row <= span[0] <= span[1] <= last_row)


def _integer(value):
    text = str(value or '').strip()
    if re.fullmatch(r'\d+(?:\.0+)?', text) and Decimal(text) > 0:
        return int(Decimal(text))
    return None


def _material_name(description):
    for token, name in _SOURCE_KINDS:
        if token in description:
            return name
    return '布料' if _DENIER.search(description) or _DENSE_CLOTH.search(description) else ''


def _source_fabric(line, name, description, color_cell, overrides, *, generated):
    spec = (_DENIER.search(description) or _DENSE_CLOTH.search(description)) if name == '布料' else None
    width = _WIDTH.search(description)
    material = re.search(r'(?<![a-z])(?:PVC|PE|PU)(?![a-z])', _DENIER.sub(' ', description), re.I)
    raw = dict(line['raw_values'])
    color, card, code = _fabric_color(description, color_cell)
    fabric_width = overrides.get('width') or (next(g for g in width.groups() if g) if width else '')
    thickness = _COTTON_THICKNESS.search(description) if name == '珍珠棉' else None
    if name == '珍珠棉':
        thickness = overrides.get('thickness', next(g for g in thickness.groups() if g) if thickness else '')
        if thickness:
            raw['workbook_fabric_thickness'] = str(thickness)
    raw.update(workbook_component_key=f"fabric:{line['source_row_number']}", workbook_generated=generated,
               workbook_component_status='material',
               fabric_width=fabric_width, fabric_color_name=overrides.get('color') or color,
               fabric_color_card=card, fabric_color_code=code)
    if name == '网布':
        weights = set(_GRAMS_PER_AREA.findall(description + ' ' + str(line.get('notes') or '')))
        if len(weights) == 1:
            raw['workbook_gram_weight'] = weights.pop()
        elif weights:
            raw.setdefault('import_review_reasons', []).append('同一网布的平方米克重不一致，请核实。')
    mesh = re.search('六角普网|三明治网布|特斯林|(?:加厚)?(?:粗孔(?:网布)?|摇篮网)', description) if name == '网布' else None
    actual_material = (mesh.group() if mesh else '') if name == '网布' else (
        material.group().upper() if material and name == '布料' else '涤棉' if name == '布料' and '涤棉' in description else '')
    if mesh and mesh.group() == '特斯林':
        spec = re.search(r'\d+\s*[*×xX]\s*\d+(?=\s*特斯林)', description)
    if name == '布料' and not spec and not actual_material and not overrides.get('source_specification'):
        raw.setdefault('import_review_reasons', []).append('请确认该块布料的规格与材质。')
    return {**line, 'part_name': name, 'specification': overrides.get('source_specification') or (spec.group().strip() if spec else ''),
            'material': actual_material, 'raw_material': description, 'raw_values': raw,
            'category': '面料', 'cut_piece_quantity': ''}


def _manufacturing_line(line, key, kind, name, spec, unit, **fields):
    values = dict(line, category='裁片' if kind == 'CUT_PIECE' else '车缝部位', material='', raw_material='',
                  specification=spec, component_kind=kind, part_name=name, unit=unit,
                  cut_piece_quantity='', unit_consumption='', total_consumption='', source_order_quantity='',
                  purchase_consumption='', total_purchase_quantity='', budget_quantity='', inventory_quantity='',
                  raw_values={**line['raw_values'], 'purchase_required': False, 'workbook_component_key': key,
                              'workbook_generated': kind == 'SEWN_PART'})
    values.update(fields)
    return values


def split_fabric_components(section, *, overrides=None):
    """保留原行号。overrides 按本张原表行号提供有来源的单据答复。"""
    from .workbook_sections import is_auxiliary_name

    lines = section['lines']
    headers = section.get('headers', {})
    if not any('裁片名称' in h for h in headers.values()):
        return [('', line) for line in lines]

    def column(label, default):
        return next((key for key, title in headers.items() if label in ''.join(title.split())), default)

    part_col = column('配件名称', 'B')
    size_col = column('裁片尺寸', 'H')
    desc_col = column('原材料', 'H')
    color_col = column('颜色', 'I')
    width_col = column('门幅', 'J')
    material_col = column('材质', '')
    weight_col = column('克重', '') or column('重量', '')
    qty_col = column('总采购量', 'N')
    columns = {part_col, size_col, desc_col, color_col, width_col, qty_col, column('单采购量', 'L')}
    if material_col:
        columns.add(material_col)
    if weight_col:
        columns.add(weight_col)
    by_row = {line['source_row_number']: line for line in lines}
    anchors = {}
    for r1, r2, c1, c2 in section.get('fabric_merges', []):
        for c in columns:
            if c1 <= column_index_from_string(c) <= c2:
                for r in range(r1, r2 + 1):
                    anchors[r, c] = (r1, get_column_letter(c1))

    def value(row, col):
        anchor, letter = anchors.get((row, col), (row, col))
        return str(by_row.get(anchor, {}).get('raw_values', {}).get(letter, '')).strip()

    outputs, sources, parts = [], {}, {}
    faces = defaultdict(set)
    shared_qty = {r for r in by_row if (r, qty_col) in anchors and anchors[r, qty_col][0] != r}
    shared_qty.update(anchors[r, qty_col][0] for r in tuple(shared_qty))
    for row, line in by_row.items():
        settings = (overrides or {}).get(row, {})
        name = line['part_name'].strip()
        if is_auxiliary_name(name) or '喷胶棉' in name:
            outputs.append(('', {**line, 'raw_values': {**line['raw_values'], 'workbook_component_status': 'material'}}))
            continue
        if not name:
            outputs.append(('', line))
            continue
        grp = settings.get('source_row') or anchors.get((row, qty_col), (row, qty_col))[0]
        if grp not in by_row:
            outputs.append(('', line))
            continue
        if settings.get('source_row'):
            description_row = grp
        else:
            description_row = row
        descriptors = list(dict.fromkeys(value(description_row, c) for c in (desc_col, color_col, width_col)))
        material_cell = value(description_row, material_col) if material_col else ''
        if material_cell and (_material_name(material_cell) or _COTTON_THICKNESS.search(material_cell)):
            descriptors.append(material_cell)
        if weight_col and _GRAMS_PER_AREA.search(value(description_row, weight_col)):
            descriptors.append(value(description_row, weight_col))
        description = ' / '.join(s for s in descriptors if s)
        kind = settings.get('source_name') or _material_name(name) or _material_name(description)
        if not kind and grp in sources:
            kind = sources[grp]['part_name']
        if not kind and '粗孔' in description and _WIDTH.search(description):
            kind = '网布'
        if not kind and '布' in name and _WIDTH.search(description) and _DIMENSION.search(value(row, size_col)):
            kind = '布料'
        if not kind:
            outputs.append(('', line))
            continue
        size_text = value(row, size_col)
        # 300×300D 是织物规格；单格中两个独立尺寸也不能推作一片。
        size_match = _DIMENSION.search(name) if not _DENIER.search(name) else None
        if not size_match and not (_DENIER.search(size_text) or _DENSE_CLOTH.search(size_text)) and len(_DIMENSION.findall(size_text)) == 1:
            size_match = _DIMENSION.search(size_text)
        size = size_match.group().strip() if size_match else ''
        piece_name = name[:size_match.start()].strip('/- ：') if size_match and size_match.string == name else name
        qty = settings.get('pieces_per_product') or _integer(line.get('cut_piece_quantity'))
        shared = row in shared_qty
        make_piece = bool(size or settings.get('source_row') or qty and '裁片' in name or
                          shared and qty and name not in {'布料', '面料', '网布', '珍珠棉'})
        if settings.get('keep_material_only') or not make_piece or not piece_name:
            if settings.get('keep_material_only') or _material_name(name) or (kind and line.get('total_purchase_quantity') not in ('', None)):
                src = _source_fabric(line, kind, ' / '.join([name, description]), value(row, color_col), settings, generated=False)
                outputs.append(('面料类', src))
                sources[row] = src
            else:
                outputs.append(('', line))
            continue

        if grp not in sources:
            original = by_row[grp]
            source_settings = (overrides or {}).get(grp, {})
            src = _source_fabric(original, kind, description, value(description_row, color_col), source_settings, generated=True)
            sources[grp] = src
            outputs.append(('面料类', src))
        part_name = settings.get('part', '') or ('外袋' if piece_name.startswith('外袋') else value(row, part_col))
        if '辅料' in part_name:
            part_name = part_name.split('辅料')[0].strip('与及/ ')
            part_name = '/'.join(dict.fromkeys(s.strip() for s in re.split(r'[/／]', part_name) if s.strip()))
        if part_name in {'配件', '合计', '材料', '面料'}:
            part_name = ''
        parent_key = f"part:{section['source_title_row']}:{part_name}"
        source_key = sources[grp]['raw_values']['workbook_component_key']
        if part_name and parent_key not in parts:
            part = _manufacturing_line(line, parent_key, 'SEWN_PART', part_name, '', '个',
                                       parts_per_product=settings.get('parts_per_product'))
            parts[parent_key] = part
            outputs.append(('裁剪明细', part))
        if part_name and settings.get('parts_per_product'):
            parts[parent_key]['parts_per_product'] = settings['parts_per_product']
        piece = _manufacturing_line(line, f'cut:{row}', 'CUT_PIECE', piece_name, size, '片',
                                    pieces_per_part=settings.get('pieces_per_part'))
        piece['raw_values']['workbook_fabric_key'] = source_key
        if part_name:
            piece['raw_values']['workbook_parent_key'] = parent_key
            faces[parent_key].add(source_key)
        if qty:
            piece['raw_values']['workbook_pieces_per_product'] = qty
        outputs.append(('裁剪明细', piece))
    for key, source_keys in faces.items():
        if len(source_keys) == 1:
            parts[key]['raw_values']['workbook_fabric_key'] = next(iter(source_keys))
    for _, line in outputs:
        raw = line['raw_values']
        if line.get('component_kind') == 'SEWN_PART' and not line['parts_per_product']:
            raw.setdefault('import_review_reasons', []).append('本部位每件成品有几件？')
        if line.get('component_kind') == 'CUT_PIECE':
            parent = parts.get(raw.get('workbook_parent_key'))
            if line['pieces_per_part'] is None and parent and parent.get('parts_per_product') == 1:
                line['pieces_per_part'] = raw.get('workbook_pieces_per_product')
            if not parent:
                raw.setdefault('import_review_reasons', []).append('裁片的所属部位待核。')
            if not raw.get('workbook_pieces_per_product') and line['pieces_per_part'] is None:
                raw.setdefault('import_review_reasons', []).append('请核对裁片数量。')
            if not line['specification']:
                raw.setdefault('import_review_reasons', []).append('请补裁片的实际裁剪尺寸。')
    return outputs


def link_workbook_components(bom):
    """按本 BOM 幂等解析导入行的来源/部位键，拒绝把同名外部物料挂进来。"""
    from .models import BomLine

    lines = BomLine.objects.filter(section__bom=bom, raw_values__has_key='workbook_component_key').order_by()
    keyed = {}
    for line in lines:
        key = line.raw_values.get('workbook_component_key')
        if key:
            if key in keyed:
                raise ValueError(f'重复的导入组成键 {key}')
            keyed[key] = line
    changed = []
    for line in keyed.values():
        raw = line.raw_values
        desired = {field: keyed[raw[key]].id for field, key in (
            ('parent_part_id', 'workbook_parent_key'), ('fabric_source_line_id', 'workbook_fabric_key')) if raw.get(key)}
        if any(getattr(line, field) != value for field, value in desired.items()):
            for field, value in desired.items():
                setattr(line, field, value)
            changed.append(line)
    if changed:
        BomLine.objects.bulk_update(changed, ('parent_part', 'fabric_source_line'))
