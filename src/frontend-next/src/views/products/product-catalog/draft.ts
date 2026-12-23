import { createClientUuid } from '@/utils/clientUuid';
import { productCatalogFields } from '@/types/productCatalog';
import type { ProductCatalog, ProductCatalogDraftRow, ProductCatalogEditorRow } from '@/types/productCatalog';

const listFields = [
  { key: 'colors', label: '颜色', maxLength: 200 },
  { key: 'materials', label: '材质', maxLength: 200 },
  { key: 'thicknesses', label: '壁厚', maxLength: 80 }
] as const;

type Row = ProductCatalogEditorRow;
const same = (left: unknown, right: unknown) => JSON.stringify(left) === JSON.stringify(right);

export const emptyDraft = (): ProductCatalogDraftRow => ({
  key: createClientUuid(),
  product_code: '',
  item_number: '',
  specification: '',
  unit: '',
  scale: '',
  colors: [],
  materials: [],
  thicknesses: []
});

export const toDraft = (product: ProductCatalog): ProductCatalogDraftRow => ({
  key: product.id,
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

/** 提交给后端的一行，不带页面自己的 key */
export const rowInput = (row: ProductCatalogDraftRow): Row => ({
  ...(row.id ? { id: row.id } : {}),
  product_code: row.product_code,
  item_number: row.item_number,
  specification: row.specification,
  unit: row.unit,
  scale: row.scale,
  colors: [...row.colors],
  materials: [...row.materials],
  thicknesses: [...row.thicknesses]
});

function listIssue(row: Row, old: Row | undefined) {
  const issues = listFields.map(({ key, label, maxLength }) => {
    const values = row[key];
    if (old && same(values, old[key])) return '';
    if (values.some(value => !value)) return `请填写或删除空的${label}输入框。`;
    if (values.some(value => value.length > maxLength)) return `${label}最多 ${maxLength} 个字。`;
    return new Set(values).size === values.length ? '' : `${label}不能重复。`;
  });
  return issues.find(Boolean) ?? '';
}

/** 老资料里已经超长、单位已停用的，没改就不拦 */
function rowIssue(row: Row, old: Row | undefined, units: string[]) {
  const blank =
    productCatalogFields.every(field => !row[field.key].trim()) && listFields.every(({ key }) => !row[key].length);
  if (blank) return '产品行不能为空，请填写信息或点击右侧删除按钮。';
  const tooLong = productCatalogFields.find(
    field => row[field.key].length > field.maxLength && row[field.key] !== old?.[field.key]
  );
  if (tooLong) return `${tooLong.label}最多 ${tooLong.maxLength} 个字。`;
  if (row.unit && row.unit !== old?.unit && !units.includes(row.unit)) return '请选择生产维护中已有的单位。';
  return listIssue(row, old);
}

function trimChangedLists(row: Row, old: Row | undefined): Row {
  const lists = listFields.map(({ key }) => [
    key,
    old && same(row[key], old[key]) ? row[key] : row[key].map(value => value.trim())
  ]);
  return { ...row, ...Object.fromEntries(lists) };
}

export interface ChangedRows {
  rows: Row[];
  /** 第一处填写问题；index 是所在行 */
  issue?: { index: number; message: string };
}

/** 只提交改过的行 */
export function changedRows(drafts: ProductCatalogDraftRow[], baseline: Row[], units: string[]): ChangedRows {
  const previous = new Map(baseline.map(row => [row.id, row]));
  const changed = drafts.flatMap((draft, index) => {
    const old = draft.id ? previous.get(draft.id) : undefined;
    const row = trimChangedLists(rowInput(draft), old);
    return old && same(row, old) ? [] : [{ index, row, message: rowIssue(row, old, units) }];
  });
  const invalid = changed.find(item => item.message);
  return {
    rows: changed.map(item => item.row),
    issue: invalid && {
      index: invalid.index,
      message: `第 ${invalid.index + 1} 条产品：${invalid.message}`
    }
  };
}
