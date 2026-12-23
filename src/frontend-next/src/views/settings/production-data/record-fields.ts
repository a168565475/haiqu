import type { ProductItemType } from '@/types/productionData';

export type ChoiceSource = 'itemTypes' | 'productCategories' | 'accessoryNames' | 'rawMaterials';

export interface RecordField {
  key: string;
  label: string;
  required?: boolean;
  maxlength?: number;
  placeholder?: string;
  hint?: string;
  choices?: ChoiceSource;
}

export interface RecordColumn {
  key: string;
  label: string;
  width?: number;
  minWidth?: number;
}

export interface RecordCategory {
  fields: RecordField[];
  columns: RecordColumn[];
  /** 必填项没填时的提示 */
  missing: string;
}

export const itemTypeOptions: Array<{ value: ProductItemType; label: string }> = [
  { value: 'FINISHED', label: '成品' },
  { value: 'SEMI_FINISHED', label: '半成品' },
  { value: 'MATERIAL', label: '材料' }
];

const text = (key: string, label: string, limit: Pick<RecordField, 'maxlength' | 'placeholder'>): RecordField => ({
  key,
  label,
  required: true,
  ...limit
});

const rawMaterial: RecordField = {
  key: 'inventory_raw_material',
  label: '库存原料',
  choices: 'rawMaterials',
  placeholder: '请选择明确对应的库存原料',
  hint: '不按名称自动匹配；未关联时，相关 BOM 会在领料和委外发料前安全阻断。'
};
const accessoryName = (kind: string): RecordField => ({
  key: 'product_name',
  label: `${kind}所属品名`,
  required: true,
  choices: 'accessoryNames',
  placeholder: `请选择已有${kind}分组`,
  hint: `这里选择已有${kind}的所属分组；新增原料品名请使用左侧“品名维护”。`
});

/** 只有一个名称的资料 */
const single = (field: RecordField, column: string, missing: string): RecordCategory => ({
  fields: [field],
  columns: [{ key: field.key, label: column, minWidth: 320 }],
  missing
});
const materialWithStock = (missing: string): RecordCategory => ({
  fields: [text('material_name', '材质', { maxlength: 150 }), rawMaterial],
  columns: [
    { key: 'material_name', label: '材质', minWidth: 180 },
    { key: 'inventory_raw_material', label: '库存原料', minWidth: 320 }
  ],
  missing
});

export const recordCategories: Record<string, RecordCategory> = {
  category: {
    fields: [
      { key: 'item_type', label: '品号类型', choices: 'itemTypes', required: true },
      text('category_name', '品号类别', { maxlength: 150 })
    ],
    columns: [
      { key: 'item_type_label', label: '品号类型', width: 130 },
      { key: 'category_name', label: '品号类别', minWidth: 220 },
      { key: 'reference_count', label: '货号引用', width: 100 }
    ],
    missing: '请填写品号类别。'
  },
  unit: {
    fields: [
      text('unit_code', '单位编号', { maxlength: 20, placeholder: '例如：01' }),
      text('unit_name', '单位名称', { maxlength: 80 })
    ],
    columns: [
      { key: 'unit_code', label: '单位编号', width: 150 },
      { key: 'unit_name', label: '单位名称', minWidth: 220 }
    ],
    missing: '请填写单位编号和单位名称。'
  },
  color: {
    fields: [
      { key: 'color_card', label: '色卡', maxlength: 100 },
      { key: 'color_code', label: '色号', maxlength: 100 },
      text('color_name', '颜色名称', { maxlength: 200 })
    ],
    columns: [
      { key: 'image_url', label: '图片', width: 92 },
      { key: 'color_card', label: '色卡', minWidth: 130 },
      { key: 'color_code', label: '色号', minWidth: 150 },
      { key: 'color_name', label: '颜色名称', minWidth: 260 }
    ],
    missing: '请填写颜色名称。'
  },
  item: {
    fields: [
      {
        key: 'category',
        label: '产品类别',
        choices: 'productCategories',
        placeholder: '请选择启用中的类别',
        required: true
      },
      text('item_number', '货号', { maxlength: 100 })
    ],
    columns: [
      { key: 'item_number', label: '货号', width: 170 },
      { key: 'category_name', label: '产品类别', minWidth: 200 },
      { key: 'item_type_label', label: '品号类型', width: 120 }
    ],
    missing: '请填写货号并选择产品类别。'
  },
  'fabric-material': materialWithStock('请填写面料材质。'),
  'fabric-specification': single(text('specification_name', '规格', { maxlength: 150 }), '规格', '请填写面料规格。'),
  'fabric-width': single(
    text('width_value', '门幅', { maxlength: 50, placeholder: '例如：1.7' }),
    '门幅',
    '请填写面料门幅。'
  ),
  'accessory-specification': {
    fields: [
      accessoryName('规格'),
      text('specification_value', '规格', { maxlength: 300 }),
      { key: 'weight', label: '克重', maxlength: 100 }
    ],
    columns: [
      { key: 'product_name_label', label: '规格所属品名', minWidth: 180 },
      { key: 'specification_value', label: '规格', minWidth: 260 },
      { key: 'weight', label: '克重', width: 120 }
    ],
    missing: '请选择规格所属品名并填写规格。'
  },
  'accessory-color': {
    fields: [accessoryName('颜色'), text('color_name', '颜色', { maxlength: 200 })],
    columns: [
      { key: 'product_name_label', label: '颜色所属品名', minWidth: 200 },
      { key: 'color_name', label: '颜色', minWidth: 260 }
    ],
    missing: '请选择颜色所属品名并填写颜色。'
  },
  'accessory-material': materialWithStock('请填写辅料材质。'),
  'tube-thickness': single(
    text('thickness_value', '厚度', { maxlength: 50, placeholder: '例如：1.2' }),
    '厚度',
    '请填写管材厚度。'
  ),
  'tube-diameter': single(
    text('diameter_value', '规格', { maxlength: 50, placeholder: '例如：25*15' }),
    '规格',
    '请填写管材规格。'
  ),
  'tube-material': single(text('material_name', '材质', { maxlength: 150 }), '材质', '请填写管材材质。'),
  'tube-shape': single(text('shape_name', '形状', { maxlength: 150 }), '形状', '请填写管材形状。'),
  'tube-coating-color': single(text('color_name', '喷塑颜色', { maxlength: 200 }), '喷塑颜色', '请填写喷塑颜色。')
};

export type RecordForm = Record<string, string> & { description: string };

export function emptyRecordForm(categoryKey: string): RecordForm {
  const values = Object.fromEntries(recordCategories[categoryKey].fields.map(field => [field.key, '']));
  if ('item_type' in values) values.item_type = 'FINISHED';
  return { ...values, description: '' };
}

export function validateRecord(categoryKey: string, form: RecordForm, sortOrder: number): string {
  const { fields, missing } = recordCategories[categoryKey];
  if (fields.some(field => field.required && !form[field.key]?.trim())) return missing;
  if (!Number.isInteger(sortOrder) || sortOrder < 0) return '排序必须是大于或等于 0 的整数。';
  return '';
}

export function recordPayload(categoryKey: string, form: RecordForm, sortOrder: number): Record<string, unknown> {
  const values = recordCategories[categoryKey].fields.map(field => {
    const value = (form[field.key] ?? '').trim();
    // 没选库存原料要明确传空，后端据此解除关联
    return [field.key, field.choices === 'rawMaterials' ? value || null : value];
  });
  return { sort_order: sortOrder, description: form.description.trim(), ...Object.fromEntries(values) };
}
