import { materialAttributeFields } from '@/utils/materialAttributes';
import type { SemiReceiptLine } from '@/types/internalReceipt';

export interface AttributeValue {
  label: string;
  value: string;
}

const receiptAttributeLabels: Record<string, string> = {
  category: '品类',
  material: '材质',
  shape: '截面形状',
  section_size: '截面尺寸',
  thickness: '厚度',
  length: '长度',
  hardness: '硬度',
  specification: '规格',
  color: '颜色',
  color_card: '色卡',
  color_code: '色号',
  model: '型号/图号',
  size: '尺寸',
  process: '工艺版本'
};

/** 优先用产出材料的快照；旧单据没有时用属性里保存的那一份 */
function lineSnapshot(line: SemiReceiptLine) {
  const output = line.output_material_selection_snapshot;
  return output?.schema_version === 1 ? output : line.attributes.material_selection_snapshot;
}

/** 单据自己保存的实物属性，优先于材料档案 */
function physicalFields(line: SemiReceiptLine) {
  const { attributes } = line;
  const snapshot = lineSnapshot(line);
  const length = String(attributes.cutting_length_mm ?? '').trim();
  return {
    category: attributes.category,
    material: attributes.material,
    shape: attributes.tube_shape,
    section_size: attributes.tube_diameter,
    thickness: attributes.tube_thickness || attributes.thickness,
    length: length && `${length} mm`,
    hardness: attributes.hardness,
    specification: attributes.specification,
    color: attributes.color || snapshot?.color_name,
    color_card: snapshot?.color_card,
    color_code: snapshot?.color_code
  };
}

/** 一条入库明细里有值的属性，先到先得，不重复 */
export function receiptLineAttributes(line: SemiReceiptLine): Map<string, AttributeValue> {
  const fields = new Map<string, AttributeValue>();
  function add(key: string, value: string | number | null | undefined, label = receiptAttributeLabels[key] || key) {
    const text = String(value ?? '').trim();
    if (text && !fields.has(key)) fields.set(key, { label, value: text });
  }

  Object.entries(physicalFields(line)).forEach(([key, value]) => {
    add(key, value, key === 'length' ? '下料长度' : undefined);
  });
  const snapshot = lineSnapshot(line);
  if (snapshot?.schema_version === 1) {
    materialAttributeFields({ material_selection_snapshot: snapshot }).forEach(({ key, label, value }) => {
      if (key !== 'part_name' && key !== 'unit') add(key, value, receiptAttributeLabels[key] || label);
    });
  }
  const component = {
    ...line.component_material_selection_snapshot?.attributes,
    ...line.attributes.component_attributes
  };
  Object.entries(component).forEach(([key, value]) => {
    add(`component:${key}`, value, `部位${receiptAttributeLabels[key] || key}`);
  });
  return fields;
}

/** 明细表按单据实际有的属性分列，没有任何一条填写的属性不出现 */
export function attributeColumns(rows: Array<Map<string, AttributeValue>>) {
  const columns = new Map<string, string>();
  rows.forEach(fields => {
    fields.forEach(({ label }, key) => {
      if (!columns.has(key)) columns.set(key, label);
    });
  });
  return Array.from(columns, ([key, label]) => ({ key, label }));
}
