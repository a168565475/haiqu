import {
  purchaseMaterialCategory,
  purchaseMaterialColor,
  purchaseMaterialColumns,
  purchaseMaterialSpecification
} from '../purchaseMaterialDisplay';
import { categoryOf, setMembers, setOf } from './task-lines';
import type { TaskLineDraft } from './task-lines';

export type MaterialField = 'name' | 'material' | 'specification' | 'color';

interface MergeRule {
  /** 上下一样就合成一格的列 */
  merged: MaterialField[];
  /** 按哪几列把一样的料排到一起，前面的先排 */
  order: MaterialField[];
}

/** 每个分类里通常共用的内容不一样：管材、五金共用材质，塑料件共用规格，面料连品名都一样 */
const byMaterial: MergeRule = { merged: ['material', 'color'], order: ['material', 'specification'] };
const rules: Record<string, MergeRule> = {
  TUBE: byMaterial,
  HARDWARE: byMaterial,
  PLASTIC: { merged: ['specification', 'color'], order: ['specification', 'material'] },
  FABRIC: { merged: ['name', 'material', 'specification'], order: ['name', 'material', 'specification'] }
};
const otherRule: MergeRule = { ...byMaterial, merged: ['material', 'specification', 'color'] };
const ruleOf = (line: TaskLineDraft) => rules[purchaseMaterialCategory(line)] ?? otherRule;

/** 没写清楚的内容不算一样 */
const isKnown = (text: string) => text !== '—' && text !== '未知';

/** 表格里分列显示的物料资料 */
export function materialText(line: TaskLineDraft): Record<MaterialField, string> {
  return {
    ...purchaseMaterialColumns(line),
    specification: purchaseMaterialSpecification(line),
    color: line.material_color || purchaseMaterialColor(line)
  };
}

/** 面料连品名都合并，由左往右越分越细，括号画在右边 */
export const fansOut = (line: TaskLineDraft) => ruleOf(line).merged.includes('name');

/** 上下两行的这一列能不能合成一格。面料左边已经分开的，右边写的一样也不合 */
export function sharesText(a: TaskLineDraft, b: TaskLineDraft, field: MaterialField): boolean {
  const { merged } = ruleOf(a);
  if (categoryOf(a) !== categoryOf(b) || !merged.includes(field)) return false;
  const [above, below] = [materialText(a), materialText(b)];
  const compared = fansOut(a) ? merged.slice(0, merged.indexOf(field) + 1) : [field];
  return isKnown(above[field]) && compared.every(key => above[key] === below[key]);
}

const materialKey = (line: TaskLineDraft) => {
  const { material, specification } = materialText(line);
  return JSON.stringify([categoryOf(line), material, specification]);
};
/** 材质和规格都一样的料，通常向同一家一起买 */
export const isSameMaterial = (a: TaskLineDraft, b: TaskLineDraft) => materialKey(a) === materialKey(b);

function groupBy<Item>(items: Item[], keyOf: (item: Item) => string): Item[][] {
  const groups = new Map<string, Item[]>();
  for (const item of items) groups.set(keyOf(item), [...(groups.get(keyOf(item)) ?? []), item]);
  return [...groups.values()];
}

/** 共用内容一样的料排到一起，跟着最先出现的那一样；其余的顺序不动 */
function gatherAlike(lines: TaskLineDraft[], depth = 0): TaskLineDraft[] {
  const field = ruleOf(lines[0]).order[depth];
  if (!field) return lines;
  return groupBy(lines, line => materialText(line)[field]).flatMap(group => gatherAlike(group, depth + 1));
}

/** 不想被拆散的一块料：管材、五金按材质，塑料件按规格，面料按品名和材质 */
function blockOf(line: TaskLineDraft): string {
  const text = materialText(line);
  const values = ruleOf(line)
    .order.slice(0, -1)
    .map(field => text[field]);
  return JSON.stringify([categoryOf(line), ...values, values.every(isKnown) ? '' : line.purchase_group_line_id]);
}

/**
 * 一套的料必须连着放。一套里有两块料时，把这一套放在两块的交界处，
 * 前一块剩下的排在它前面，后一块剩下的跟在它后面，两块都还是整的。
 */
function placeSets(units: TaskLineDraft[][]): TaskLineDraft[] {
  const blocks = new Map(units.flat().map(line => [line, blockOf(line)]));
  const has = (unit: TaskLineDraft[], block?: string) => unit.some(line => blocks.get(line) === block);
  const left = units.slice();
  const placed: TaskLineDraft[] = [];
  while (left.length) {
    const last = blocks.get(placed.at(-1)!);
    const block = left.some(unit => has(unit, last)) ? last : blocks.get(left[0][0]);
    const near = left.filter(unit => has(unit, block));
    const next = near.find(unit => unit.every(line => blocks.get(line) === block)) ?? near[0];
    left.splice(left.indexOf(next), 1);
    const following = next
      .map(line => blocks.get(line))
      .find(other => other !== block && left.some(unit => has(unit, other)));
    const isIn = (wanted?: string) => (line: TaskLineDraft) => blocks.get(line) === wanted;
    const [first, end] = [next.filter(isIn(block)), following ? next.filter(isIn(following)) : []];
    placed.push(...first, ...next.filter(line => !first.includes(line) && !end.includes(line)), ...end);
  }
  return placed;
}

/** 采购明细的顺序：分类里一样的料排到一起，一套的料连着放，归在发起按套计价那一行的分类 */
export function arrangeLines(lines: TaskLineDraft[]): TaskLineDraft[] {
  const sorted = groupBy(lines, categoryOf).flatMap(group => gatherAlike(group));
  const units = sorted.flatMap(line => {
    if (!setOf(line)) return [{ home: line, members: [line] }];
    const { anchor, members } = setMembers(sorted, line);
    return anchor === line ? [{ home: line, members }] : [];
  });
  return groupBy(units, unit => categoryOf(unit.home)).flatMap(section => placeSets(section.map(unit => unit.members)));
}
