import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { blankLine, createDraftKey } from '../bomEditorHelpers';

/** 编辑用的副本，图片和重量参数不与表格行共用 */
export function copyLine(line: BomLineInput): BomLineInput {
  return {
    ...line,
    hardware_weight_input: line.hardware_weight_input ? { ...line.hardware_weight_input } : undefined,
    images: [...(line.images || [])],
    draft_images: [...(line.draft_images || [])]
  };
}

const inheritedTubeFields = [
  'tube_shape',
  'material',
  'tube_diameter',
  'tube_thickness',
  'tube_coating_color',
  'unit'
] as const;

/** 编辑下一条管材时，没有填的管型参数沿用上一条 */
export function inheritTubeValues(next: BomLineInput, previous: BomLineInput) {
  for (const field of inheritedTubeFields) next[field] ||= previous[field];
  next.unit ||= 'PCS';
}

function followingTube(current: BomLineInput): BomLineInput {
  const selected = current.material_selection ?? current.material_selection_snapshot;
  const attributes: Record<string, string> = {};
  for (const key of ['material', 'color', 'shape', 'section_size', 'thickness']) {
    const value = selected?.attributes[key];
    if (value) attributes[key] = value;
  }
  return {
    ...blankLine('根'),
    purchase_allowance_mode: 'AUTO',
    material_selection: selected
      ? {
          catalog_version: selected.catalog_version,
          scope: 'BASE',
          processing_state: 'RAW',
          attributes,
          unit_name: '根',
          product_color_id: selected.product_color_id,
          color_card: selected.color_card,
          color_code: selected.color_code,
          color_name: selected.color_name
        }
      : undefined,
    tube_shape: attributes.shape ?? current.tube_shape,
    material: attributes.material ?? current.material,
    tube_diameter: attributes.section_size ?? current.tube_diameter,
    tube_thickness: attributes.thickness ?? current.tube_thickness,
    tube_coating_color: current.tube_coating_color
  };
}

/** 「保存新增下一条」带出的新行：沿用材料和规格，清空数量、图片和备注 */
export function followingLineDraft(
  section: BomSectionInput,
  current: BomLineInput,
  sourceOptions: BomLineInput[]
): BomLineInput {
  if (section.section_type === 'PROFILE') return followingTube(current);
  const next: BomLineInput = {
    ...current,
    purchase_required: true,
    hardware_weight_input: current.hardware_weight_input ? { ...current.hardware_weight_input } : undefined,
    id: undefined,
    client_key: createDraftKey(),
    length_value: '',
    unit_consumption: '',
    total_consumption: '',
    branch_count: '',
    budget_quantity: '',
    inventory_quantity: '',
    weight_grams: '',
    cut_piece_quantity: '',
    purchase_consumption: '',
    source_order_quantity: '',
    total_purchase_quantity: '',
    notes: '',
    coating_unit_area_sqm: '',
    purchase_unit_weight_kg: '',
    long_material_unit_weight_kg: '',
    tube_cut_piece_count: '',
    source_purchase_allowance_percent: '',
    source_raw_bar_length_m: '',
    powder_coating_color: '',
    powder_coating_unit_area_sqm: '',
    units_per_box: '',
    cutting_color: '',
    images: [],
    draft_key: '',
    draft_images: []
  };
  if (section.title === '五金件') {
    next.hardware_weight_saved = undefined;
    next.hardware_weight_preview = undefined;
    next.hardware_weight_snapshot = undefined;
  }
  if (section.title === '面料类') {
    next.part_name = '';
    next.unit = '米';
  }
  if (current.material_catalog_archived) {
    next.material_catalog_id = null;
    next.material_catalog_archived = false;
    next.part_name = '';
    next.material_selection = undefined;
    next.material_selection_snapshot = undefined;
  }
  if (section.title === '裁剪明细' && current.component_kind) {
    next.part_name = '';
    next.material_catalog_id = null;
    next.material_selection = undefined;
    next.material_selection_snapshot = undefined;
    next.parts_per_product = current.component_kind === 'SEWN_PART' ? 1 : null;
    next.pieces_per_part = current.component_kind === 'CUT_PIECE' ? 1 : null;
    if (
      !sourceOptions.some(
        line => (line.id || line.client_key) === (current.fabric_source_line_id || current.fabric_source_client_key)
      )
    ) {
      next.fabric_source_line_id = null;
      next.fabric_source_client_key = null;
    }
  } else if (section.title === '裁剪明细') {
    next.unit = '套';
    next.cutting_pieces_per_set = null;
    next.fabric_meters_per_piece = null;
    next.cutting_sets_per_product = 1;
    next.fabric_meters_per_set = null;
  }
  return next;
}
