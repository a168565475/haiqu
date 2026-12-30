import { plainPrice, wageTotal } from '@/utils/wage-total';
import type {
  PartVariant,
  ReportingContext,
  WageScheme,
  WageSchemeLine,
  WageSchemeLineInput
} from '@/types/workshopReporting';

export type FormLine = WageSchemeLineInput & {
  /** 由方案带出的工序；没有改动过的行不算已填写 */
  seededOperationId?: string;
  /** 单价和每件做几次；declared_price 是两者相乘，填写时一起更新 */
  price: string;
  times: string;
  /** 方案带出来的单价和次数，用来看用户改过没有 */
  seededPrice?: string;
  seededTimes?: string;
  /** 自动选上的部位；没改过就不算用户填的 */
  seededBomLineId?: string;
  /** 方案里的单价是整套的，几个部位分开裁时不能照搬，由用户按部位填 */
  wholeSetPrice?: boolean;
};
export type PartProduct = PartVariant['products'][number];
export type BomOption = ReportingContext['bom_items'][number];
export type Operation = ReportingContext['operations'][number];

/** 计算需完成次数要用到的当前范围 */
export interface QuantityScope {
  context: ReportingContext | null;
  orderQuantity: string | number | undefined;
  usesBomName: boolean;
  planCategory: string;
  bomItems: BomOption[];
}

/** 方案里定好的单价和次数 */
export function defaultPrice(operation: Operation | undefined) {
  const price = plainPrice(operation?.unit_price);
  const times = price ? String(operation?.times_per_product ?? 1) : '1';
  return { price, times, declared_price: wageTotal(price, times), seededPrice: price, seededTimes: times };
}

/** 已经填过的明细；次数只有一次时单价就是工价 */
export function linePrice(line: Pick<WageSchemeLine, 'declared_price' | 'unit_price' | 'times_per_product'>) {
  const price = plainPrice(line.unit_price ?? line.declared_price);
  const times = String(line.times_per_product ?? 1);
  return { price, times, declared_price: wageTotal(price, times) || line.declared_price };
}

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

function partQuantity(part: BomOption, orderQuantity: number, planCategory: string) {
  if (planCategory === 'METAL') return part.pieces_per_product ? orderQuantity * part.pieces_per_product : null;
  return part.internal_sewing_quantity ?? (part.parts_per_product ? orderQuantity * part.parts_per_product : null);
}

/** 需完成次数；BOM 用量不全时返回 null，不能提交 */
export function requiredQuantityOf(line: WageSchemeLineInput, scope: QuantityScope): number | null {
  const orderQuantity = Number(scope.context?.task_quantity ?? scope.orderQuantity);
  if (!Number.isFinite(orderQuantity)) return null;
  if (!scope.usesBomName) return orderQuantity;
  const part = scope.bomItems.find(item => item.id === line.bom_line_id);
  if (!part) return null;
  const covered = part.task_quantities ? sum(Object.values(part.task_quantities)) : orderQuantity;
  return partQuantity(part, covered, scope.planCategory);
}

/** 这一行做的是哪些款色、各多少；还没选部位时没有 */
export function lineProducts(line: WageSchemeLineInput, scope: QuantityScope, all: PartProduct[]): PartProduct[] {
  if (!scope.usesBomName) return all;
  const part = scope.bomItems.find(item => item.id === line.bom_line_id);
  if (!part) return [];
  if (!part.variants) return all;
  const products = part.variants.flatMap(variant => variant.products);
  return [...new Map(products.map(product => [product.id, product])).values()];
}

/** 订单数量，各款单位一样才合计 */
export function orderText(products: PartProduct[]) {
  if (!products.length) return '—';
  const units = new Set(products.map(product => product.unit));
  const total = sum(products.map(product => product.quantity)).toLocaleString('zh-CN');
  return units.size === 1 ? `${total} ${products[0]!.unit}`.trim() : '分款查看';
}

export function quantityText(value: number | null) {
  return value === null ? '待完善 BOM' : value.toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

/** 历史工价对应到当前 BOM 的部件 */
export function historyBomOption(line: WageSchemeLine, bomItems: BomOption[]): BomOption | undefined {
  const byIdentity = line.bom_component_identity
    ? bomItems.filter(item => item.component_identity === line.bom_component_identity)
    : [];
  if (byIdentity.length) return byIdentity.length === 1 ? byIdentity[0] : undefined;
  // 不同产品的 BOM 部件编号不同；仅完整名称唯一相同时自动对应，不能按行号或近似名称套价
  const byName = bomItems.filter(item => item.label === line.display_name.trim());
  return byName.length === 1 ? byName[0] : undefined;
}

/** 已有方案的明细转成表单行；变更已批准的方案时，原申报工价成为以往工价 */
export function savedLine(line: WageSchemeLine, status: WageScheme['status']): FormLine {
  const approved = status === 'APPROVED';
  return {
    work_item_id: line.work_item_id,
    bom_line_id: null,
    craft_id: line.craft_id,
    operation_id: line.operation_id,
    display_name: line.display_name,
    counting_mode: line.counting_mode,
    production_description: line.production_description,
    previous_price: approved ? line.declared_price : line.previous_price,
    revised_price: approved ? null : line.revised_price,
    ...linePrice(line),
    status: line.status,
    note: line.note
  };
}

/** 以前按裁片算的裁剪工价：现在按部位算，部位和单价要重新填，原来的价放在“以往工价” */
export function byPart(line: FormLine): FormLine {
  if (line.counting_mode === 'SET') return line;
  const { work_item_id: _old, ...rest } = line;
  const previous = line.previous_price ?? (line.declared_price || null);
  return {
    ...rest,
    bom_line_id: null,
    counting_mode: 'SET',
    previous_price: previous,
    price: '',
    times: '1',
    declared_price: ''
  };
}

export function historyOperationCount(lines: WageSchemeLine[]) {
  return new Set(lines.filter(line => line.status === 'ACTIVE').map(line => line.operation_id)).size;
}
