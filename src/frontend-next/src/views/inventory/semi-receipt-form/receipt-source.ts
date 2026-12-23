import type { LocationQuery } from 'vue-router';
import { receiptCategoryLabels } from '@/utils/internalReceipt';

const sourceId = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const isSourceId = (value: unknown) => typeof value === 'string' && sourceId.test(value);

/** 三种来源只能带一种：排产单（裁剪、车缝）、整单（金工）、排产产品 */
export function validReceiptSource(query: LocationQuery, warehouseDirect: boolean) {
  const { plan_category, production_task_id, schedule_product_id, schedule_id } = query;
  const sewn = plan_category === 'CUTTING' || plan_category === 'SEWING';
  const metal = plan_category === 'METAL';
  if (schedule_id !== undefined) {
    return sewn && production_task_id === undefined && schedule_product_id === undefined && isSourceId(schedule_id);
  }
  if (production_task_id !== undefined) {
    return metal && schedule_product_id === undefined && isSourceId(production_task_id);
  }
  if (warehouseDirect && !metal) return false;
  return isSourceId(schedule_product_id) && (metal || sewn);
}

export function sourceCategoryLabel(category: unknown) {
  if (category === 'METAL' || category === 'CUTTING' || category === 'SEWING') return receiptCategoryLabels[category];
  return '金工、裁剪或车缝';
}
