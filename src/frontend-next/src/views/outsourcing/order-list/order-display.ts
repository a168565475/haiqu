import { unifiedProductAttribute } from '@/utils/unifiedOutsourcingDisplay';
import type { UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing';

export function productName(row: UnifiedOutsourcingOrder): string {
  const name = row.product.product_name || '—';
  return row.product_count > 1 ? `${name}等${row.product_count}款` : name;
}

export function factoryName(row: UnifiedOutsourcingOrder): string {
  const name = row.factory_names[0] || '—';
  return row.factory_count > 1 ? `${name}等${row.factory_count}家` : name;
}

/** 名称下面的小字；多款时后端不给出单一的材质和货号 */
export function productNote(row: UnifiedOutsourcingOrder): string {
  const material = unifiedProductAttribute(row, 'material');
  const itemNumber = unifiedProductAttribute(row, 'item_number');
  return `材质 ${material}，货号 ${itemNumber}`;
}

export type WarehouseAction = 'dispatch' | 'return';

/** 厂里没有待交的货时不能办理入库 */
export function offersWarehouseAction(row: UnifiedOutsourcingOrder, action: WarehouseAction) {
  if (!row.warehouse_actions?.includes(action)) return false;
  const remaining = row.plan_summary?.receivable_quantity;
  return action !== 'return' || remaining === undefined || Number(remaining) > 0;
}
