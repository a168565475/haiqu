import type { RouteLocationRaw } from 'vue-router';
import type { PurchaseWorkbenchCategory, PurchaseWorkbenchRow } from '@/types/purchaseWorkbench';

/** 点单号去哪：有权看采购单就进采购单，否则进采购跟踪或预警并定位到这一行 */
export function itemDestination(category: PurchaseWorkbenchCategory, row: PurchaseWorkbenchRow): RouteLocationRaw {
  const scope = { production_task_id: row.production_task_id, purchase_scope: 'STANDARD' };
  if (category === 'unstarted') return { name: 'purchase-task-order', params: { taskId: row.production_task_id } };
  if ('purchase_order_id' in row && row.actions.some(action => action.kind === 'view_order')) {
    return { name: 'purchase-order-detail', params: { id: row.purchase_order_id } };
  }
  if (row.purchase_group_id && row.actions.some(action => action.kind === 'view_group')) {
    return { name: 'purchase-task-order', params: { taskId: row.production_task_id } };
  }
  return {
    name: 'purchase_order_id' in row ? 'purchase-tracking' : 'purchase-alerts',
    query: { row_key: row.row_key, ...scope }
  };
}
