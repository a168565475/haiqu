import { materialAttributeTable } from '@/utils/materialAttributes';
import { materialCategory } from '@/utils/receiptMaterialTables';
import { groupBy, isKnown, mergeRuleOf } from '@/views/procurement/task-order/merge-rules';
import type { MaterialField } from '@/views/procurement/task-order/merge-rules';
import { mergeRows, needsBrace } from '@/views/procurement/task-order/merged-cells';
import type { CellSizes } from '@/views/procurement/task-order/merged-cells';
import type { ReceivingLine } from './receiving-line';
import { materialTitle } from './receiving-text';

/** 一格占几行；0 是并进上面那格了。brace 括住左边几行，fan 由这一格分到右边几行 */
export interface CellSpan {
  size: number;
  brace: boolean;
  fan: boolean;
}
export interface RowSpans {
  name: CellSpan;
  supplier: CellSpan;
  attributes: Record<string, CellSpan>;
}

const NAME = 'name';
const single: CellSpan = { size: 1, brace: false, fan: false };
/** 不合并的表，每格都占一行 */
export const singleSpans: RowSpans = { name: single, supplier: single, attributes: {} };

const colorLabels = ['颜色', '色卡', '色号'];
/** 收货表按属性分列；除了材质和颜色，尺寸、门幅、厚度这些都按规格算 */
function fieldOf(label: string): MaterialField {
  if (label === '材质') return 'material';
  return colorLabels.includes(label) ? 'color' : 'specification';
}
const fieldOrder: MaterialField[] = ['material', 'specification', 'color'];
/** 和采购单一样的顺序：材质、规格、颜色 */
export const orderedColumns = (labels: string[]) =>
  fieldOrder.flatMap(field => labels.filter(label => fieldOf(label) === field));

/** 同一个分类里一样的料排到一起，跟着最先出现的那一样；其余的顺序不动 */
export function gatherAlike(lines: ReceivingLine[]): ReceivingLine[] {
  const { cells } = materialAttributeTable(lines);
  const texts = new Map(
    lines.map((line, index) => {
      const joined = (field: MaterialField) =>
        JSON.stringify([...cells[index]!].filter(([label]) => fieldOf(label) === field).sort());
      return [
        line,
        {
          name: materialTitle(line),
          material: joined('material'),
          specification: joined('specification'),
          color: joined('color')
        }
      ];
    })
  );
  const gather = (group: ReceivingLine[], order: MaterialField[]): ReceivingLine[] => {
    const [field, ...rest] = order;
    if (!field) return group;
    return groupBy(group, line => texts.get(line)![field]).flatMap(part => gather(part, rest));
  };
  return groupBy(lines, materialCategory).flatMap(group =>
    gather(group, mergeRuleOf(materialCategory(group[0]!)).order)
  );
}

interface MergedTable {
  category: string;
  /** 已经排好顺序的属性列 */
  columns: string[];
  rows: { line: ReceivingLine; attributes: Map<string, string> }[];
  /** 供应商这一列占几行 */
  suppliers: CellSizes;
}

/** 一张表里每一行的品名、属性、供应商各占几行，要不要画括号 */
export function rowSpans({ category, columns, rows, suppliers }: MergedTable): RowSpans[] {
  const { merged } = mergeRuleOf(category);
  /** 面料连品名都合并，由左往右越分越细，左边分开了右边写的一样也不合 */
  const fansOut = merged.includes(NAME);
  const labels = [NAME, ...columns];
  const textOf = (index: number, label: string) => {
    const { line, attributes } = rows[index]!;
    return label === NAME ? materialTitle(line) : (attributes.get(label) ?? '—');
  };
  const merges = (label: string) => merged.includes(label === NAME ? NAME : fieldOf(label));
  const sizes = labels.map((label, position) => {
    if (!merges(label)) return rows.map(() => 1);
    const compared = fansOut ? labels.slice(0, position + 1) : [label];
    return mergeRows(
      rows.length,
      (above, below) =>
        isKnown(textOf(above, label)) && compared.every(key => textOf(above, key) === textOf(below, key))
    );
  });
  const all = [...sizes, suppliers];
  const span = (column: number, row: number): CellSpan => {
    const beside = (other: number) => Boolean(all[other]) && needsBrace(all[column]!, all[other]!, row);
    return {
      size: all[column]![row]!,
      brace: beside(column - 1),
      fan: fansOut && column < sizes.length && beside(column + 1)
    };
  };
  return rows.map((_, row) => ({
    name: span(0, row),
    supplier: span(sizes.length, row),
    attributes: Object.fromEntries(columns.map((label, index) => [label, span(index + 1, row)]))
  }));
}
