import { componentOwnAttributes, componentReferenceSelection } from '@/utils/bomComposition';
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

/** 新行沿用的管材选料：只带属性，不带原行的编号 */
function tubeSelection(current: BomLineInput): BomLineInput['material_selection'] {
  const selected = current.material_selection ?? current.material_selection_snapshot;
  if (!selected) return undefined;
  const attributes: Record<string, string> = {};
  for (const key of ['material', 'color', 'shape', 'section_size', 'thickness']) {
    const value = selected.attributes[key];
    if (value) attributes[key] = value;
  }
  return {
    catalog_version: selected.catalog_version,
    scope: 'BASE',
    processing_state: 'RAW',
    attributes,
    unit_name: '根',
    product_color_id: selected.product_color_id,
    color_card: selected.color_card,
    color_code: selected.color_code,
    color_name: selected.color_name
  };
}

function followingTube(current: BomLineInput): BomLineInput {
  const selection = tubeSelection(current);
  const attributes = selection?.attributes ?? {};
  return {
    ...blankLine('根'),
    purchase_allowance_mode: 'AUTO',
    material_selection: selection,
    tube_shape: attributes.shape ?? current.tube_shape,
    material: attributes.material ?? current.material,
    tube_diameter: attributes.section_size ?? current.tube_diameter,
    tube_thickness: attributes.thickness ?? current.tube_thickness,
    tube_coating_color: current.tube_coating_color
  };
}

const pickFields = <Key extends keyof BomLineInput>(line: BomLineInput, fields: readonly Key[]) =>
  Object.fromEntries(fields.map(field => [field, line[field]])) as Pick<BomLineInput, Key>;

const copiedTubeFields = [
  'part_name',
  'material_catalog_id',
  'material',
  'tube_shape',
  'tube_diameter',
  'tube_thickness',
  'tube_coating_color',
  'hardness',
  'length_value',
  'unit_consumption',
  'tube_cut_piece_count',
  'source_raw_bar_length_m',
  'purchase_required',
  'purchase_allowance_mode',
  'purchase_allowance_rule',
  'purchase_allowance_custom_bar_count',
  'purchase_allowance_user_selected',
  'manual_tube_metrics',
  'coating_unit_area_sqm',
  'purchase_unit_weight_kg',
  'long_material_unit_weight_kg',
  'notes'
] as const;

/** 「复制」出的管材行：材料、数量和余量都一样，图片不带；原料版本用刚读到的 */
export function copiedTube(current: BomLineInput, catalogVersion: string): BomLineInput {
  const selection = tubeSelection(current);
  return {
    ...blankLine('根'),
    ...pickFields(current, copiedTubeFields),
    purchase_allowance_mode: current.purchase_allowance_mode || 'AUTO',
    material_selection: selection && { ...selection, catalog_version: catalogVersion }
  };
}

const copiedMaterialFields = [
  'part_name',
  'material_catalog_id',
  'material',
  'specification',
  'unit',
  'unit_consumption',
  'units_per_box',
  'purchase_required',
  'notes',
  'hardware_color',
  'hardware_flow_unit',
  'unit_material_weight_kg',
  'hardware_weight_mode',
  'powder_coating_color',
  'powder_coating_unit_area_sqm',
  'plastic_color',
  'accessory_color',
  'packaging_color',
  'cutting_color',
  'fabric_width',
  'fabric_color_card',
  'fabric_color_code',
  'fabric_color_name'
] as const;
/** 包材已停用的属性，旧快照里可能还有，新行带上会被后端拒绝 */
const retiredPackagingAttributes = new Set(['box_type', 'model', 'printing']);

/** 「复制」出的五金、塑料、辅料、面料、包材行；重量由新行自己重算 */
export function copiedMaterial(current: BomLineInput, catalogVersion: string): BomLineInput {
  const selected = current.material_selection ?? current.material_selection_snapshot;
  const packaging = current.material_selection_snapshot?.category_key === 'PACKAGING' || Boolean(current.units_per_box);
  const attributes = Object.entries(selected?.attributes ?? {}).filter(
    ([key]) => !packaging || !retiredPackagingAttributes.has(key)
  );
  return {
    ...blankLine(current.unit),
    ...pickFields(current, copiedMaterialFields),
    hardware_weight_input: current.hardware_weight_input ? { ...current.hardware_weight_input } : undefined,
    material_selection: selected && {
      catalog_version: catalogVersion,
      scope: selected.scope,
      processing_state: selected.processing_state,
      attributes: Object.fromEntries(attributes),
      unit_id: selected.unit_id,
      unit_name: selected.unit_id ? undefined : selected.unit_name,
      completed_craft: selected.completed_craft,
      semi_kind: selected.semi_kind,
      product_color_id: selected.product_color_id,
      color_card: selected.color_card,
      color_code: selected.color_code,
      color_name: selected.color_name
    }
  };
}

const copiedComponentFields = [
  'component_kind',
  'specification',
  'unit',
  'parts_per_product',
  'pieces_per_part',
  'parent_part_id',
  'parent_part_client_key',
  'fabric_source_line_id',
  'fabric_source_client_key',
  'notes'
] as const;

/** 「复制」出的部位或裁片；没有关联资料的旧品名不能沿用，留空让人重选 */
export function copiedComponent(current: BomLineInput, catalogVersion?: string): BomLineInput {
  const copy = { ...blankLine(current.unit), ...pickFields(current, copiedComponentFields) };
  if (!current.material_catalog_id || !catalogVersion) return copy;
  return {
    ...copy,
    part_name: current.part_name,
    material_catalog_id: current.material_catalog_id,
    material_selection: {
      catalog_version: catalogVersion,
      scope: 'BASE',
      processing_state: 'PROCESSED',
      attributes: componentOwnAttributes(componentReferenceSelection(current)?.attributes),
      unit_name: current.unit
    }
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
