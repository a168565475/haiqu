import { formatQuantity } from '@/utils/format';
import type { FinishedGoodsReceipt, FinishedStockProduct, FinishedTaskStock } from '@/types/inventory';

/** 列表行以库存标识作为主键 */
export type StockRow = FinishedTaskStock & { id: string };

export interface StockScope {
  warehouse_id?: string;
  zone_id?: string;
}

/** 一行有几种单位时逐个列出，不相加 */
export function stockQuantity(row: FinishedTaskStock) {
  if (row.inventory_quantity === null || row.inventory_quantity === undefined) {
    return row.quantity_totals.map(item => formatQuantity(item.quantity, item.unit)).join('、') || '—';
  }
  return formatQuantity(row.inventory_quantity, row.unit_name);
}

export function stockProduct(item: FinishedStockProduct) {
  return {
    name: item.product_name,
    specification: item.specification,
    color: item.actual_color || '—',
    material: item.material,
    quantity: formatQuantity(item.quantity, item.unit_name)
  };
}

/** 有生产任务的按任务加当前仓库、库区取库存；没有任务的旧库存按入库批次取 */
export function stockScope(row: FinishedTaskStock, applied: StockScope) {
  return row.production_task_id ? { production_task_id: row.production_task_id, ...applied } : row.receipt_ids;
}

/** 带进出库页的参数 */
export function outboundQuery(row: FinishedTaskStock, applied: StockScope) {
  const scope = stockScope(row, applied);
  return Array.isArray(scope) ? { receipt_ids: scope.join(',') } : { ...scope };
}

export function remainingTotal(rows: FinishedGoodsReceipt[]) {
  const quantities = new Map<string, number>();
  for (const row of rows) {
    quantities.set(row.unit_name, (quantities.get(row.unit_name) || 0) + row.remaining_quantity);
  }
  return [...quantities].map(([unit, quantity]) => formatQuantity(quantity, unit)).join('、') || '—';
}

export const notCalculated = (value: number | null | undefined) =>
  value === null || value === undefined ? '未计算' : formatQuantity(value);
