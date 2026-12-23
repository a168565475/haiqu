import type { SalesOrderBatchLine } from '@/types/salesOrder';
import { taxRates } from '../task-labels';
import { formatQuantity } from './create-model';
import type { ColorProductionLine, ManualProduct, Plan } from './create-model';

/** 以下检查都返回第一条问题；没有问题返回空字符串 */

export function linesProblem(lines: ColorProductionLine[], sources: Map<string, SalesOrderBatchLine>) {
  if (!lines.length) return '当前批次没有可安排的产品，请检查已分配数量。';
  const totals = new Map<string, number>();
  const pairs = new Set<string>();
  for (const [index, line] of lines.entries()) {
    const pair = `${line.sourceLineId}:${line.productColorId}`;
    if (!sources.has(line.sourceLineId)) return `第 ${index + 1} 行的来源产品无效。`;
    if (!Number.isInteger(line.quantity) || line.quantity < 1) {
      return `第 ${index + 1} 行生产数量必须是大于 0 的整数。`;
    }
    if (pairs.has(pair)) return `第 ${index + 1} 行与已有产品颜色重复。`;
    pairs.add(pair);
    totals.set(line.sourceLineId, (totals.get(line.sourceLineId) || 0) + line.quantity);
  }
  for (const [sourceId, quantity] of totals) {
    const source = sources.get(sourceId);
    if (source && quantity > Number(source.remaining_quantity)) {
      const limit = `${formatQuantity(source.remaining_quantity)} ${source.unit_code}`;
      return `${source.product_name} 本次合计不能超过可安排数量 ${limit}。`;
    }
  }
  return '';
}

function isPriced({ item }: ManualProduct) {
  const price = String(item.target_unit_price).trim();
  const hasUnit = Boolean(item.product_unit_id || item.product_selection?.draft?.unit_name.trim());
  return (
    /^[1-9]\d*$/.test(String(item.quantity)) &&
    hasUnit &&
    price !== '' &&
    Number.isFinite(Number(price)) &&
    Number(price) >= 0
  );
}

export function manualProductsProblem(products: ManualProduct[], hasCny: boolean, importing: boolean) {
  if (!products.length) return '请录入产品。';
  if (!hasCny) return '基础资料缺少人民币币种。';
  for (const row of products) {
    const draft = row.item.product_selection?.draft;
    if (importing && draft && !draft.category_name.trim()) return '请逐条编辑导入产品，确认分类和产品信息。';
    if (!isPriced(row)) return '请检查产品数量、单位和人民币单价。';
  }
  return '';
}

function toleranceValid(text: string) {
  const value = Number(text);
  return text.trim() !== '' && Number.isFinite(value) && value >= 0 && value <= 100;
}

function scheduleProblem({ plannedStartDate, plannedEndDate }: Plan) {
  if (Boolean(plannedStartDate) !== Boolean(plannedEndDate)) return '计划开始和计划完工日期需同时填写或同时留空。';
  if (plannedStartDate && plannedEndDate < plannedStartDate) return '计划完工日期不能早于计划开始日期。';
  return '';
}

export function planProblem(plan: Plan, taskNumberSuffix: string, manualProducts: ManualProduct[]) {
  const lacksDetailType = manualProducts.some(
    row => !row.details.length || row.details.some(detail => !detail.detail_type.trim())
  );
  if (lacksDetailType) return '请补齐各产品的生产任务单明细类型。';
  if (!/^[0-9]+(?:-[0-9]+)*$/.test(taskNumberSuffix) || taskNumberSuffix.length > 48) {
    return '请填写有效生产任务单号，例如 26199 或 26199-1。';
  }
  if (!plan.followerIds.length) return '请选择生产跟单员。';
  if (!plan.orderDate || !plan.deliveryDate || plan.deliveryDate < plan.orderDate) {
    return '请填写下单日期及不早于下单日期的交期。';
  }
  if (!plan.salespersonId) return '请选择业务员。';
  if (plan.includesTax && !(taxRates as readonly (number | null)[]).includes(plan.taxRate)) return '含税时请选择税率。';
  if (!toleranceValid(plan.tolerance)) return '订单误差必须是0到100的百分比。';
  return scheduleProblem(plan);
}
