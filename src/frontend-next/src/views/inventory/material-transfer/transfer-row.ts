import { createClientUuid } from '@/utils/clientUuid';
import type { catalogOwnOptions } from '@/components/products/materialSelection';
import type {
  MaterialAttributeValue,
  MaterialCatalog,
  MaterialColorSelection,
  MaterialFieldDefinition
} from '@/types/materialCatalog';
import type { SampleMaterialCategory } from '@/types/sampleMaterial';

export interface TransferRow {
  key: string;
  category: SampleMaterialCategory;
  catalogId: string;
  catalog?: MaterialCatalog;
  selectionOptions?: ReturnType<typeof catalogOwnOptions>;
  color: MaterialColorSelection;
  /** 每次重选品名加一，迟到的旧品名资料据此作废 */
  selectionVersion: number;
  selectionLoading: boolean;
  selectionError: string;
  attributes: Record<string, string>;
  unitId: string;
  warehouseId: string;
  zoneId: string;
  quantity: string;
  rawLength: string;
}

export interface CatalogCategory {
  key: string;
  label: string;
  templates: Array<{ key: string; fields: MaterialFieldDefinition[] }>;
}

export const CATEGORY_TO_CATALOG: Record<SampleMaterialCategory, string> = {
  tube: 'TUBE',
  hardware: 'HARDWARE',
  plastic: 'PLASTIC',
  accessory: 'AUXILIARY',
  fabric: 'FABRIC',
  packaging: 'PACKAGING'
};
export const CATEGORY_LABELS: Record<SampleMaterialCategory, string> = {
  tube: '管材类',
  hardware: '五金件',
  plastic: '塑料件类',
  accessory: '辅料类',
  fabric: '面料类',
  packaging: '包材类'
};
export const FIELD_LABELS: Record<string, string> = {
  material: '材质',
  color: '颜色',
  shape: '截面形状',
  section_size: '规格',
  thickness: '厚度',
  length: '长度',
  fabric_spec: '面料规格',
  width: '门幅/宽度',
  gram_weight: '克重',
  finish: '涂层/后处理',
  surface_finish: '表面处理',
  specification: '规格描述',
  size: '尺寸',
  thread: '螺纹规格',
  flow_unit: '流转单位',
  model: '型号/图号',
  tube_size: '适配管材尺寸',
  layers: '层数',
  box_type: '箱子形状',
  bag_type: '袋型/封口方式',
  printing: '印刷版本',
  process: '加工做法/工艺版本'
};
/** 属性列的先后 */
const FIELD_ORDER = Object.keys(FIELD_LABELS);
/** 这几类只收 BOM 上用到的属性，其余类别全部显示 */
const BOM_ATTRIBUTE_FIELDS: Partial<Record<SampleMaterialCategory, string[]>> = {
  hardware: ['material', 'color', 'specification', 'flow_unit'],
  plastic: ['material', 'color', 'specification'],
  fabric: ['material', 'color', 'fabric_spec', 'width']
};
const SPECIFICATION_LABELS: Partial<Record<SampleMaterialCategory, string>> = { hardware: '型号规格', plastic: '规格' };

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

export function createRow(category: SampleMaterialCategory): TransferRow {
  return {
    key: createClientUuid(),
    category,
    catalogId: '',
    attributes: {},
    color: {},
    selectionVersion: 0,
    selectionLoading: false,
    selectionError: '',
    unitId: '',
    warehouseId: '',
    zoneId: '',
    quantity: '',
    rawLength: ''
  };
}

/** 复制品名、属性、单位和库区；数量必须重新填 */
export function duplicateRow(row: TransferRow): TransferRow {
  return {
    ...createRow(row.category),
    catalogId: row.catalogId,
    catalog: row.catalog && clone(row.catalog),
    selectionOptions: row.selectionOptions && clone(row.selectionOptions),
    selectionError: row.selectionError,
    color: clone(row.color),
    attributes: clone(row.attributes),
    unitId: row.unitId,
    warehouseId: row.warehouseId,
    zoneId: row.zoneId,
    rawLength: row.rawLength
  };
}

export const catalogKey = (row: TransferRow) => CATEGORY_TO_CATALOG[row.category];

export const validValue = (value: string) => Boolean(value.trim()) && !['/', '-', '—'].includes(value.trim());

/** 这一行的品名模板定义了哪些属性；长度改由「单根长度」填写 */
export function rowFields(row: TransferRow, categories: CatalogCategory[]): MaterialFieldDefinition[] {
  const templates = categories.find(item => item.key === catalogKey(row))?.templates ?? [];
  const template = templates.find(item => item.key === row.catalog?.template_key);
  const fields = template?.fields ?? templates.flatMap(item => item.fields);
  return fields.filter(field => field.kind !== 'unit' && !['unit', 'length'].includes(field.key));
}

export function hasField(row: TransferRow, key: string, categories: CatalogCategory[]): boolean {
  return Boolean(row.catalog) && rowFields(row, categories).some(field => field.key === key);
}

/** 这一行需要选择的属性 */
export function selectionFields(row: TransferRow, categories: CatalogCategory[]): MaterialFieldDefinition[] {
  if (!row.catalog) return [];
  const keys = BOM_ATTRIBUTE_FIELDS[row.category];
  const hidden = row.category === 'packaging' ? ['layers', 'printing'] : [];
  const specification = SPECIFICATION_LABELS[row.category];
  return rowFields(row, categories)
    .filter(field => (!keys || keys.includes(field.key)) && !hidden.includes(field.key))
    .map(field => (field.key === 'specification' && specification ? { ...field, label: specification } : field));
}

const baseValues = (row: TransferRow, key: string) =>
  (row.selectionOptions?.values ?? []).filter(
    item => item.scope === 'BASE' && item.field_key === key && validValue(item.value)
  );

/** 某属性的可选值；规格只给所选截面形状下的 */
export function valuesFor(row: TransferRow, key: string): string[] {
  const shape = row.selectionOptions?.values.find(
    item => item.field_key === 'shape' && item.value === row.attributes.shape
  );
  const values = baseValues(row, key).filter(
    item => key !== 'section_size' || (shape !== undefined && item.parent_id === shape.id)
  );
  return [...new Set(values.map(item => item.value))];
}

export const colorRows = (row: TransferRow) => baseValues(row, 'color');

export function colorLabel(color: MaterialAttributeValue): string {
  return [color.color_card, color.color_code, color.color_name || color.value].filter(Boolean).join(' - ');
}

export function setColor(row: TransferRow, color?: MaterialAttributeValue) {
  row.attributes.color = color?.value || '';
  row.color = color
    ? {
        product_color_id: color.product_color_id ?? null,
        color_card: color.color_card || '',
        color_code: color.color_code || '',
        color_name: color.color_name || color.value
      }
    : {};
}

/** 色卡、色号、色名都对得上才算同一个颜色，不同色卡的同名颜色不能混 */
export function selectedColor(row: TransferRow): MaterialAttributeValue | undefined {
  return colorRows(row).find(
    color =>
      (color.product_color_id ?? null) === row.color.product_color_id &&
      color.value === row.attributes.color &&
      (color.color_card || '') === row.color.color_card &&
      (color.color_code || '') === row.color.color_code &&
      (color.color_name || color.value) === row.color.color_name
  );
}

export function unitsFor(row: TransferRow) {
  return (row.selectionOptions?.units ?? []).filter(
    unit => validValue(unit.unit_name) && (row.category !== 'tube' || unit.unit_name === '根')
  );
}

/** 只有一个可选值的属性和单位自动带出 */
export function setSingleValues(row: TransferRow, categories: CatalogCategory[]) {
  selectionFields(row, categories).forEach(({ key }) => {
    if (row.attributes[key]) return;
    if (key === 'color' && row.category === 'fabric') {
      const colors = colorRows(row);
      if (colors.length === 1) setColor(row, colors[0]);
      return;
    }
    const values = valuesFor(row, key);
    if (values.length === 1) row.attributes[key] = values[0];
  });
  const units = unitsFor(row);
  if (units.length === 1 && !row.unitId) row.unitId = units[0].id;
}

/** 有可选值、已经填过，或者要先选形状才有规格的属性才显示 */
export function displayedFields(row: TransferRow, categories: CatalogCategory[]): MaterialFieldDefinition[] {
  return selectionFields(row, categories).filter(({ key }) => {
    if (valuesFor(row, key).length || row.attributes[key]) return true;
    return key === 'section_size' && !row.attributes.shape && valuesFor(row, 'shape').length > 0;
  });
}

/** 整张表的属性列：各行合并，同一属性叫法不同时用通用名称 */
export function mergeFields(fieldsByRow: MaterialFieldDefinition[][]): MaterialFieldDefinition[] {
  const merged = new Map<string, MaterialFieldDefinition>();
  fieldsByRow.flat().forEach(field => {
    const existing = merged.get(field.key);
    const conflict = existing && existing.label !== field.label;
    merged.set(field.key, conflict ? { ...field, label: FIELD_LABELS[field.key] || field.label } : field);
  });
  const position = (key: string) => (FIELD_ORDER.includes(key) ? FIELD_ORDER.indexOf(key) : FIELD_ORDER.length);
  return [...merged.values()].sort((a, b) => position(a.key) - position(b.key));
}

export const fieldLabel = (field: MaterialFieldDefinition) => field.label || FIELD_LABELS[field.key] || field.key;

export function tubeLengthMeters(row: TransferRow): string {
  const meters = row.rawLength.trim();
  if (!/^\d{1,14}(\.\d{1,3})?$/.test(meters) || Number(meters) <= 0) return '';
  return Number(meters)
    .toFixed(3)
    .replace(/\.?0+$/, '');
}

/** 提交的材料属性；管材长度由单根长度换算成毫米 */
export function materialSelection(row: TransferRow, categories: CatalogCategory[]) {
  const entries = Object.entries(row.attributes)
    .filter(([key, value]) => key !== 'length' && hasField(row, key, categories) && value.trim())
    .map(([key, value]) => [key, value.trim()]);
  const attributes: Record<string, string> = Object.fromEntries(entries);
  if (row.category === 'tube') attributes.length = (Number(tubeLengthMeters(row)) * 1000).toFixed(0);
  return {
    catalog_version: row.catalog!.updated_at,
    scope: 'BASE' as const,
    processing_state: 'RAW' as const,
    attributes,
    ...(row.category === 'fabric' ? clone(row.color) : {}),
    unit_id: row.unitId
  };
}
