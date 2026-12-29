export type MaterialField = 'name' | 'material' | 'specification' | 'color';

export interface MergeRule {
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

/** 采购单和收货表用同一套合并规则 */
export const mergeRuleOf = (category: string) => rules[category] ?? otherRule;

/** 没写清楚的内容不算一样 */
export const isKnown = (text: string) => text !== '—' && text !== '未知';

export function groupBy<Item>(items: Item[], keyOf: (item: Item) => string): Item[][] {
  const groups = new Map<string, Item[]>();
  for (const item of items) groups.set(keyOf(item), [...(groups.get(keyOf(item)) ?? []), item]);
  return [...groups.values()];
}
