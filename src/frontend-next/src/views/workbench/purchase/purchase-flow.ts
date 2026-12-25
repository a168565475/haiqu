import type { RouteLocationNamedRaw } from 'vue-router';
import type { PurchaseUnstartedTask, PurchaseWorkbenchSummary } from '@/types/purchaseWorkbench';
import type { RankItem } from '../components/rank-list.vue';

/** 去下单：打开这张任务单的采购单 */
export const orderPage = (task: PurchaseUnstartedTask): RouteLocationNamedRaw => ({
  name: 'purchase-task-order',
  params: { taskId: task.production_task_id }
});

const shortDate = (value: string) => value.slice(5, 10).replace('-', '/');

export function taskNote(task: PurchaseUnstartedTask) {
  return [
    task.material_count ? `${task.material_count} 项物料` : '',
    task.latest_purchase_date ? `最晚 ${shortDate(task.latest_purchase_date)} 下单` : '',
    task.order_delivery_date ? `交期 ${shortDate(task.order_delivery_date)}` : ''
  ]
    .filter(Boolean)
    .join(' · ');
}

export const supplierLabel = (name: string) => name || '供应商待核对';

/** 欠得最多的供应商排第一，条形按项数对比 */
export function supplierRanks(suppliers: PurchaseWorkbenchSummary['overdue_suppliers'] = []): RankItem[] {
  const largest = Math.max(1, ...suppliers.map(item => item.count));
  return suppliers.map(item => ({
    key: item.supplier_name,
    name: supplierLabel(item.supplier_name),
    note: item.days > 0 ? `最久晚 ${item.days} 天` : undefined,
    value: `${item.count} 项`,
    percent: (item.count / largest) * 100
  }));
}
