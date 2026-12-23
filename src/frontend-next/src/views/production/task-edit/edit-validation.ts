import type { ProductionTask } from '@/types/productionTask';
import { taxRates } from '../task-labels';
import type { EditForm, EditableProduct } from './edit-model';

interface Subject {
  form: EditForm;
  products: EditableProduct[];
  task: ProductionTask;
  planOnly: boolean;
  sourceLocked: boolean;
}

const isPercent = (text: string) => {
  const value = Number(text);
  return text.trim() !== '' && Number.isFinite(value) && value >= 0 && value <= 100;
};
const isPrice = (text: string) => text.trim() !== '' && Number.isFinite(Number(text)) && Number(text) >= 0;

function planProblem(form: EditForm) {
  if (Boolean(form.planned_start_date) !== Boolean(form.planned_end_date)) return '请同时填写计划开工和计划完工。';
  if (form.planned_start_date && form.planned_end_date < form.planned_start_date) return '计划完工不能早于计划开工。';
  return '';
}

function orderProblem(form: EditForm) {
  if (!form.salesperson_id || !form.order_date) return '请选择业务员和下单日期。';
  if (form.includes_tax && !(taxRates as readonly (number | null)[]).includes(form.tax_rate))
    return '含税时请选择税率。';
  if (!isPercent(form.order_tolerance_percent)) return '订单误差必须是0到100的百分比。';
  return planProblem(form);
}

const lacksDetailType = (row: EditableProduct) =>
  !row.originalPayload &&
  (!row.payload.details.length || row.payload.details.some(detail => !detail.detail_type.trim()));

function productProblem(row: EditableProduct) {
  if (!/^[1-9]\d*$/.test(row.quantity)) {
    return `${row.productName} / ${row.colorLabel} 的数量必须是大于 0 的整数。`;
  }
  const { maxQuantity } = row;
  if (row.sourceLocked && maxQuantity !== null && maxQuantity !== undefined && Number(row.quantity) > maxQuantity) {
    return `${row.productName} 的本次生产量不能超过 ${maxQuantity}。`;
  }
  return row.sourceLocked || isPrice(row.unitPriceCny) ? '' : '请填写正确的人民币单价。';
}

/** 早期数据缺颜色和产品资料，后端无法据此改数量 */
function hasIncompleteHistory(task: ProductionTask) {
  return task.products.some(
    row =>
      !row.product_catalog_id &&
      !row.product_selection_snapshot?.entry_draft &&
      !row.product_color_id &&
      !(
        row.customer_product_name?.trim() &&
        row.customer_specification?.trim() &&
        row.unit_id &&
        row.details.length &&
        row.details.every(detail => detail.detail_type.trim())
      )
  );
}

/** 保存前的检查，返回第一条问题 */
export function editProblem({ form, products, task, planOnly, sourceLocked }: Subject): string {
  if (!form.follower_ids.length) return '请选择至少一名跟单员。';
  if (planOnly) return planProblem(form);
  const problem = orderProblem(form);
  if (problem) return problem;
  if (!products.length) return '请至少保留一个产品。';
  if (products.some(lacksDetailType)) return '请补全产品的生产明细类型。';
  if (!form.delivery_date) return '请选择预计交期。';
  if (form.delivery_date < form.order_date) return '预计交期不能早于下单日期。';
  const invalid = products.map(productProblem).find(Boolean);
  if (invalid) return invalid;
  const quantityChanged = products.some(row => row.quantity !== row.originalQuantity);
  if (!sourceLocked && quantityChanged && hasIncompleteHistory(task)) {
    return '存在缺少有效颜色的历史产品行，暂不能批量修改数量。';
  }
  return '';
}
