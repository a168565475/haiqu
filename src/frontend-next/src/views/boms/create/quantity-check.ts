import { formatQuantity } from '@/utils/format';
import type { BomProductionTaskProduct } from '@/types/bom';

/** 生产批次合计与本次产品数量不一致时，须说明按哪个数量执行；一致或没有批次时返回空 */
export function batchDifferenceMessage(product: BomProductionTaskProduct | null, unit: string) {
  if (!product || product.batch_quantity === null || product.batch_quantity === undefined) return '';
  const quantity = Number(product.order_quantity || 0);
  const difference = Number(product.batch_quantity) - quantity;
  if (!difference) return '';
  const compared = `${difference > 0 ? '多' : '少'} ${formatQuantity(Math.abs(difference), unit)}`;
  return `生产批次合计 ${formatQuantity(product.batch_quantity, unit)}，比本次生产数量 ${formatQuantity(quantity, unit)} ${compared}。`;
}
