import { receiptLineUnit } from '@/composables/useSemiReceiptColors';
import type { ReceiptInputLine } from '@/composables/useSemiReceiptColors';
import type { ReceiptProduct } from '@/types/internalReceipt';

export const number = (value: string) => Number(value).toLocaleString('zh-CN');

/** 不同单位分开汇总，不能把“件”和“片”加在一起 */
export function total(entries: Array<[string, string]>) {
  const totals = new Map<string, number>();
  for (const [unit, value] of entries) totals.set(unit, (totals.get(unit) || 0) + Number(value));
  return [...totals].map(([unit, quantity]) => `${quantity.toLocaleString('zh-CN')} ${unit}`.trim()).join('、');
}

/** 同名颜色重复时补上产品、材质、规格和行号，避免选错款 */
export function receiptColorOptions(choices: ReceiptProduct[]) {
  const multipleProducts = new Set(choices.map(row => row.product.product_name)).size > 1;
  const color = (row: ReceiptProduct) => row.product.color_name || row.product.color_code || '未填颜色';
  return choices.map(row => {
    const repeated = choices.some(other => other.id !== row.id && color(other) === color(row));
    const label = [
      color(row),
      (multipleProducts || repeated) && row.product.product_name,
      repeated && row.product.material,
      repeated && (row.product.specification_display || row.product.specification),
      repeated && `第${row.line_number}行`
    ]
      .filter(Boolean)
      .join(' · ');
    const name = repeated ? `${color(row)} · 第${row.line_number}行` : label;
    return { id: row.id, name, label: `${label} · ${row.planned_quantity.toLocaleString('zh-CN')} ${row.unit_name}` };
  });
}

export function lineSpecification(row: ReceiptInputLine) {
  const { specification, tube_diameter, tube_thickness, cutting_length_mm } = row.attributes;
  if (specification) return specification;
  return tube_diameter ? `${tube_diameter}×${tube_thickness}×${cutting_length_mm}mm` : '—';
}

export function remainingTitle(row: ReceiptInputLine) {
  const unit = receiptLineUnit(row);
  return `应入库 ${row.required} ${unit}，累计已入库 ${row.received} ${unit}；剩余可入已扣车间直发及待发预留`;
}

export function receiptColumns(isCutting: boolean, multi: boolean) {
  return [
    ...(multi ? [{ key: 'productColor', label: '产品颜色', width: 120 }] : []),
    { key: 'part', label: isCutting ? '裁片' : '部位', width: 120 },
    { key: 'material', label: '材质', width: 100 },
    { key: 'specification', label: '规格', width: 150 },
    { key: 'color', label: '颜色', width: 100 },
    { key: 'stage', label: '加工阶段', width: 100 },
    { key: 'unit', label: '单位', width: 60 },
    { key: 'usage', label: '单个用量', width: 90, num: true },
    { key: 'required', label: '应入库', width: 90, num: true },
    { key: 'received', label: '已入库', width: 90, num: true },
    { key: 'can_receive', label: '剩余可入', width: 90, num: true },
    { key: 'quantity', label: '本次入库', width: 144 }
  ];
}
