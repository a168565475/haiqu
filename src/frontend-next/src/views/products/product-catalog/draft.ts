import { productCatalogFields } from '@/types/productCatalog';
import type { ProductCatalog, ProductCatalogEditorRow } from '@/types/productCatalog';

export const listFields = [
  { key: 'colors', label: '颜色', maxLength: 200 },
  { key: 'materials', label: '材质', maxLength: 200 },
  { key: 'thicknesses', label: '壁厚', maxLength: 80 }
] as const;

type Row = ProductCatalogEditorRow;
const same = (left: unknown, right: unknown) => JSON.stringify(left) === JSON.stringify(right);

export const emptyRow = (): Row => ({
  product_code: '',
  item_number: '',
  specification: '',
  unit: '',
  scale: '',
  colors: [],
  materials: [],
  thicknesses: []
});

export const toRow = (product: ProductCatalog): Row => ({
  id: product.id,
  product_code: product.product_code,
  item_number: product.item_number,
  specification: product.specification,
  unit: product.unit,
  scale: product.scale,
  colors: product.colors.map(color => color.value),
  materials: [...(product.materials ?? [])],
  thicknesses: [...(product.thicknesses ?? [])]
});

function listIssue(row: Row, old: Row | undefined): Record<string, string> {
  const issues = listFields.map(({ key, label, maxLength }) => {
    const values = row[key];
    if (old && same(values, old[key])) return [key, ''];
    if (values.some(value => !value)) return [key, `请填写或删除空的${label}输入框。`];
    if (values.some(value => value.length > maxLength)) return [key, `${label}最多 ${maxLength} 个字。`];
    return [key, new Set(values).size === values.length ? '' : `${label}不能重复。`];
  });
  return Object.fromEntries(issues.filter(([, message]) => message));
}

/** 按“字段：提示”返回填写问题；老资料里单位已停用的，没改就不拦 */
export function rowIssues(row: Row, old: Row | undefined, units: string[]): Record<string, string> {
  const blank =
    productCatalogFields.every(field => !row[field.key].trim()) && listFields.every(({ key }) => !row[key].length);
  if (blank) return { specification: '编码、货号、规格、单位、颜色等至少填一项。' };
  if (row.unit && row.unit !== old?.unit && !units.includes(row.unit)) return { unit: '请选择生产维护中已有的单位。' };
  return listIssue(row, old);
}

/** 改过的多值字段去掉首尾空格，没改的原样提交 */
export function trimChangedLists(row: Row, old: Row | undefined): Row {
  const lists = listFields.map(({ key }) => [
    key,
    old && same(row[key], old[key]) ? row[key] : row[key].map(value => value.trim())
  ]);
  return { ...row, ...Object.fromEntries(lists) };
}
