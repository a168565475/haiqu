import type { StatusTone } from '@/components/list/status-tone';
import type { PurchaseOrderReadDetail } from '@/types/purchaseOrderReadDetail';
import { formatMoney } from '../purchaseOrderDetailDisplay';

export function statusTone(status: string): StatusTone {
  if (['COMPLETED', 'CONFIRMED'].includes(status)) return 'done';
  return ['DRAFT', 'PENDING_QUALITY', 'QUALITY_GENERATED'].includes(status) ? 'waiting' : 'active';
}

/** 采购批次以后端算出的履约状态为准（入库齐了就是完成），其余订单用采购状态 */
export function headerStatus(order: PurchaseOrderReadDetail): { label: string; tone: StatusTone } {
  const batch = Boolean(order.purchase_group_id);
  const status = batch ? (order.display_status ?? order.status) : order.status;
  return { label: batch && status === 'COMPLETED' ? '采购完成' : order.status_display, tone: statusTone(status) };
}

/** 打样单显示打样单号，其余显示生产任务单号 */
export function sourceFact(order: PurchaseOrderReadDetail): { label: string; value: string } {
  if (order.source_type === 'SAMPLE') return { label: '打样单号', value: order.source_number || '—' };
  return { label: '生产任务单号', value: order.production_task_number || '—' };
}

export function batchFacts(order: PurchaseOrderReadDetail, groupNumber: string) {
  if (!order.purchase_group_id) return [];
  const batchType = order.batch_type === 'SUPPLEMENT' ? '补料' : '正常采购';
  const value = `${groupNumber || '已关联采购需求'} · 第 ${order.batch_number} 批 · ${batchType}`;
  return [{ label: '采购需求 / 批次', value }];
}

export function productLabel(order: PurchaseOrderReadDetail): string {
  const products = order.product_summary ?? [];
  if (!products.length) {
    return [...new Set(order.lines.map(line => line.product_name).filter(Boolean))].join('；') || '—';
  }
  return products
    .map(product => {
      const parts =
        order.source_type === 'SAMPLE'
          ? [
              product.product_name,
              product.specification,
              product.color_name && `颜色：${product.color_name}`,
              product.material && `材质：${product.material}`
            ]
          : [product.product_name, product.color_name];
      return parts.filter(Boolean).join(' · ');
    })
    .join('；');
}

export function deliveryLabel(order: PurchaseOrderReadDetail): string {
  const dates = [...new Set(order.delivery_dates ?? order.lines.map(line => line.delivery_date))]
    .filter(Boolean)
    .sort();
  if (!dates.length) return '—';
  return dates.length === 1 ? dates[0]! : `${dates[0]} ～ ${dates[dates.length - 1]}`;
}

export function supplierLabel(order: PurchaseOrderReadDetail): string {
  const names = new Map((order.supplier_summary ?? []).map(item => [item.id, item.supplier_name || '—']));
  if (!names.size) return '未分配供应商';
  const text = [...names.values()].join('、');
  return names.size > 1 ? `${text}（共 ${names.size} 家）` : text;
}

export function amountFact(order: PurchaseOrderReadDetail): { label: string; value: string } {
  const foreign = order.currency_code && order.currency_code !== 'CNY';
  return {
    label: `采购金额${foreign ? `（${order.currency_code}）` : ''}`,
    value: order.total_amount === null ? '—' : `${order.currency_symbol || ''}${formatMoney(order.total_amount)}`
  };
}
