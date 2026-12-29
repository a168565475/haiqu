import { compactDecimal } from '@/utils/compactDecimal';
import { materialAttributeFields } from '@/utils/materialAttributes';
import { materialCategory } from '@/utils/receiptMaterialTables';
import {
  purchaseMaterialColor,
  purchaseMaterialColumns,
  purchaseMaterialSpecification
} from '@/views/procurement/purchaseMaterialDisplay';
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
  place: CellSpan;
  attributes: Record<string, CellSpan>;
}

const NAME = '品名';
const SHAPE = '截面形状';
const LENGTH = '单根长度';
export const SPECIFICATION = '规格';
const NONE = '—';

const single: CellSpan = { size: 1, brace: false, fan: false };
/** 不合并的表，每格都占一行 */
export const singleSpans: RowSpans = { name: single, supplier: single, place: single, attributes: {} };

/** 收货表里的列，对应合并规则里的哪一项；单根长度每样各写各的 */
const columnFields: [label: string, field: MaterialField | undefined][] = [
  [NAME, 'name'],
  [SHAPE, 'material'],
  ['材质', 'material'],
  [SPECIFICATION, 'specification'],
  [LENGTH, undefined],
  ['颜色', 'color']
];
/** 这几列各有自己的写法，剩下的属性都算在规格里 */
const ownKeys = ['part_name', 'unit', 'material', 'shape', 'tube_shape', 'color', 'color_card', 'color_code'];

/** 材质、规格、颜色和采购单写得一样；管材的截面形状单独一列，放在品名后面 */
export function materialCells(line: ReceivingLine): Map<string, string> {
  const fields = materialAttributeFields(line);
  const shape =
    materialCategory(line) === 'TUBE' ? fields.find(field => ['shape', 'tube_shape'].includes(field.key)) : undefined;
  const material = shape
    ? fields.find(field => field.key === 'material')?.value
    : purchaseMaterialColumns(line).material;
  return new Map([
    [NAME, materialTitle(line)],
    [SHAPE, shape?.value || NONE],
    ['材质', material || NONE],
    [SPECIFICATION, purchaseMaterialSpecification(line)],
    [LENGTH, line.raw_bar_length_m ? `${compactDecimal(line.raw_bar_length_m)} 米` : NONE],
    ['颜色', purchaseMaterialColor(line)]
  ]);
}

/** 截面形状、单根长度有才列 */
export const materialColumns = (cells: Map<string, string>[]) =>
  columnFields
    .map(([label]) => label)
    .filter(label => label !== NAME)
    .filter(label => ![SHAPE, LENGTH].includes(label) || cells.some(cell => cell.get(label) !== NONE));

/** 比较用的内容：规格列没写出来的属性（比如面料厚度）不一样，也不能当成一样的 */
function comparedCells(line: ReceivingLine): Map<string, string> {
  const cells = materialCells(line);
  const rest = materialAttributeFields(line)
    .filter(field => !ownKeys.includes(field.key))
    .map(field => `${field.key}:${field.value}`)
    .sort();
  return new Map([...cells, [SPECIFICATION, JSON.stringify([cells.get(SPECIFICATION), rest])]]);
}

/** 同一个分类里一样的料排到一起，跟着最先出现的那一样；其余的顺序不动 */
export function gatherAlike(lines: ReceivingLine[]): ReceivingLine[] {
  const cells = new Map(lines.map(line => [line, comparedCells(line)]));
  const gather = (group: ReceivingLine[], labels: string[]): ReceivingLine[] => {
    const [label, ...rest] = labels;
    if (!label) return group;
    return groupBy(group, line => cells.get(line)!.get(label)!).flatMap(part => gather(part, rest));
  };
  return groupBy(lines, materialCategory).flatMap(group => {
    const { order } = mergeRuleOf(materialCategory(group[0]!));
    const labels = order.flatMap(field => columnFields.filter(item => item[1] === field).map(([label]) => label));
    return gather(group, labels);
  });
}

interface MergedTable {
  category: string;
  columns: string[];
  lines: ReceivingLine[];
  /** 供应商、存放位置这两列各占几行 */
  suppliers: CellSizes;
  places: CellSizes;
}

/** 一张表里每一行的品名、属性、供应商、位置各占几行，要不要画括号 */
export function rowSpans({ category, columns, lines, suppliers, places }: MergedTable): RowSpans[] {
  const { merged } = mergeRuleOf(category);
  /** 面料连品名都合并，由左往右越分越细，左边分开了右边写的一样也不合 */
  const fansOut = merged.includes('name');
  const labels = [NAME, ...columns];
  const fields = new Map(columnFields);
  const shown = lines.map(materialCells);
  const compared = lines.map(comparedCells);
  const sizes = labels.map((label, position) => {
    const field = fields.get(label);
    if (!field || !merged.includes(field)) return lines.map(() => 1);
    const keys = fansOut ? labels.slice(0, position + 1) : [label];
    return mergeRows(
      lines.length,
      (above, below) =>
        isKnown(shown[above]!.get(label)!) && keys.every(key => compared[above]!.get(key) === compared[below]!.get(key))
    );
  });
  const alone = lines.map(() => 1);
  const all = [...sizes, suppliers];
  const span = (column: number, row: number): CellSpan => {
    const beside = (other: number) => Boolean(all[other]) && needsBrace(all[column]!, all[other]!, row);
    return {
      size: all[column]![row]!,
      brace: beside(column - 1),
      fan: fansOut && column < sizes.length && beside(column + 1)
    };
  };
  return lines.map((_, row) => ({
    name: span(0, row),
    supplier: span(sizes.length, row),
    // 位置左边是每行一个的到货数量
    place: { size: places[row]!, brace: needsBrace(places, alone, row), fan: false },
    attributes: Object.fromEntries(columns.map((label, index) => [label, span(index + 1, row)]))
  }));
}
