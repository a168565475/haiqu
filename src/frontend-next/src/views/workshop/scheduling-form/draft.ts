import { planValidationMessage, productPlan } from '@/components/productionScheduling/productPlan';
import type { ProductPlan } from '@/components/productionScheduling/productPlan';
import type {
  ScheduleProduct,
  ScheduleTaskCandidate,
  ScheduleTaskProduct,
  ScheduleWriteItem
} from '@/types/productionScheduling';

export interface TaskDraft extends ScheduleTaskCandidate {
  /** 整张任务统一填写的日期和工艺；旧单各产品不同的字段不在里面 */
  sharedPlan: Partial<ProductPlan>;
}

export interface Draft extends Pick<ScheduleWriteItem, 'product_line_id' | 'planned_quantity'> {
  selected: boolean;
  source_quantity: number;
  task: TaskDraft;
  product: ScheduleTaskProduct;
  /** 已保存过的产品自己的日期和工艺 */
  originalPlan?: ProductPlan;
}

export interface ProductRow {
  item: Draft;
  plan: ProductPlan;
}

/** 新增时默认只勾选 BOM 已确认的产品 */
export function newDraft(task: TaskDraft, product: ScheduleTaskProduct): Draft {
  return {
    product_line_id: product.id,
    planned_quantity: product.quantity,
    selected: product.bom_status === 'VERIFIED',
    source_quantity: product.quantity,
    task,
    product
  };
}

/** 编辑时按原单勾选，原单没有的产品可以补排 */
export function savedDraft(task: TaskDraft, product: ScheduleTaskProduct, saved?: ScheduleProduct): Draft {
  return {
    ...newDraft(task, product),
    planned_quantity: saved?.planned_quantity ?? product.quantity,
    selected: Boolean(saved),
    originalPlan: saved ? productPlan(saved) : undefined
  };
}

export function resolvedPlan(item: Draft): ProductPlan {
  return { ...(item.originalPlan ?? productPlan()), ...item.task.sharedPlan };
}

export function productBlocker({ product }: Draft) {
  if (product.bom_status === 'VERIFIED') return '';
  return product.bom_status === 'NOT_CREATED' ? '未建立 BOM，暂不可排产' : '最新 BOM 未确认，暂不可排产';
}

function taskMessage(tasks: TaskDraft[], selected: Draft[]) {
  const blocked = tasks.find(task => task.scheduling_ready === false);
  if (blocked) return blocked.scheduling_blockers?.join('，') || '该任务暂不可排产。';
  const empty = tasks.find(task => !selected.some(item => item.task.id === task.id));
  return empty ? `生产任务单 ${empty.task_number} 至少勾选一个产品。` : '';
}

function itemMessage(item: Draft, index: number) {
  const { planned_quantity: quantity, source_quantity: limit, product } = item;
  if (product.bom_status !== 'VERIFIED') return `${product.product_name}：${productBlocker(item)}。`;
  if (!Number.isInteger(quantity) || quantity < 1 || quantity > limit) {
    return `第 ${index + 1} 个产品的排产数量必须是 1 到 ${limit} 的整数。`;
  }
  const message = planValidationMessage(resolvedPlan(item));
  return message ? `${product.product_name}：${message}` : '';
}

/** 返回第一条不满足的保存条件，全部满足返回空字符串 */
export function validationMessage(tasks: TaskDraft[], selected: Draft[]) {
  if (!tasks.length) return '请选择生产任务单。';
  if (!selected.length) return '请至少勾选一个产品。';
  return taskMessage(tasks, selected) || selected.map(itemMessage).find(Boolean) || '';
}

function present(values: Array<string | null | undefined>) {
  return [...new Set(values.filter((value): value is string => Boolean(value)))];
}

export function uniqueText(values: Array<string | null | undefined>) {
  const unique = present(values);
  if (!unique.length) return '—';
  return unique.length > 2 ? `${unique.slice(0, 2).join('、')}等 ${unique.length} 项` : unique.join('、');
}

export function dateRange(values: Array<string | null | undefined>) {
  const unique = present(values).sort();
  if (!unique.length) return '—';
  return unique.length === 1 ? unique[0]! : `${unique[0]} 至 ${unique.at(-1)}`;
}
