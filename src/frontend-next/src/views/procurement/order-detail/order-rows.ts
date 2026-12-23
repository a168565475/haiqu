import { formatDateTime } from '@/utils/format';
import { materialSpecificationValue } from '@/utils/materialAttributes';
import type { PurchaseOrderReadDetail, PurchaseReadLine } from '@/types/purchaseOrderReadDetail';
import { purchaseMaterialColor, purchaseMaterialName, purchaseMaterialSpecification } from '../purchaseMaterialDisplay';
import { formatMoney, formatUnitPrice, purchaseQuantityText } from '../purchaseOrderDetailDisplay';
import { setPriceText } from '../purchaseSetPricing';
import { isKilogramUnit } from '../purchaseWeight';
import { orderedText, receiptText } from './order-quantity';

const UNKNOWN_CURRENCY = '币种未记录';

/** 人民币按习惯写「元」，其他币种写代码 */
export function currencyLabel(order: PurchaseOrderReadDetail): string {
  return order.currency_code === 'CNY' ? '元' : order.currency_code || UNKNOWN_CURRENCY;
}

function priceText(line: PurchaseReadLine, currency: string): string {
  const setPrice = setPriceText(line);
  if (setPrice) return setPrice;
  const price = formatUnitPrice(line.unit_price);
  const kilogram = isKilogramUnit(line.source_unit_text);
  // 管材和按重量计价的材料，单价要写明是每米还是每公斤
  if (line.unit_price === null || (!line.raw_bar_length_m && !kilogram)) return price;
  return `${price} ${currency}/${kilogram ? 'kg' : '米'}`;
}

/** 整套计价的金额只记在主件上 */
function amountText(line: PurchaseReadLine): string {
  const coveredBySet = line.set_pricing && line.set_pricing.anchor_id !== line.purchase_group_line_id;
  return coveredBySet ? '—' : formatMoney(line.amount);
}

export function materialRows(order: PurchaseOrderReadDetail) {
  const sample = order.source_type === 'SAMPLE';
  const currency = currencyLabel(order);
  return order.lines.map((line, index) => ({
    id: line.id,
    source: line,
    index: index + 1,
    name: purchaseMaterialName(line, line.part_name || line.raw_material || '—'),
    specification: purchaseMaterialSpecification(line),
    material: line.material || '—',
    color: purchaseMaterialColor(line, sample ? line.color : undefined),
    purchase: orderedText(line),
    price: priceText(line, currency),
    amount: amountText(line),
    received: receiptText(line, 'received'),
    accepted: receiptText(line, 'accepted'),
    returned: receiptText(line, 'return')
  }));
}

export function inboundRows(order: PurchaseOrderReadDetail) {
  const colors = new Map(order.lines.map(line => [line.id, line.color]));
  return order.inbounds.flatMap(batch => {
    const confirmed = batch.status === 'CONFIRMED';
    return batch.lines.map(line => ({
      id: line.id,
      source: line,
      number: batch.inbound_number,
      date: batch.inbound_date,
      name: line.part_name_snapshot || '—',
      specification: materialSpecificationValue(line),
      material: line.material_snapshot || '—',
      color: colors.get(line.purchase_order_line_id) || '—',
      supplier: line.supplier_name_snapshot || '—',
      received: receiptText(line, 'received'),
      // 品质确认前没有合格和退货结果
      accepted: confirmed ? receiptText(line, 'accepted') : '—',
      returned: confirmed ? receiptText(line, 'return') : '—',
      status: batch.status,
      statusLabel: batch.status_display,
      warehouse: [line.warehouse_name, line.zone_name, line.location_number].filter(Boolean).join(' / ') || '—',
      receiver: batch.received_by_name || '—',
      inspector: batch.quality_confirmed_by_name || '—',
      inspectedAt: formatDateTime(batch.quality_confirmed_at),
      remark: line.quality_remark || '—'
    }));
  });
}

export function returnRows(order: PurchaseOrderReadDetail) {
  return order.returns.flatMap(record =>
    record.lines.map(line => ({
      id: line.id,
      source: line,
      number: record.return_number,
      inbound: record.inbound_number,
      name: line.part_name || '—',
      specification: materialSpecificationValue(line),
      material: line.material || '—',
      color: line.color || '—',
      supplier: record.supplier_name || '—',
      quantity: purchaseQuantityText(line.quantity, line.unit, line.raw_bar_length_m, line.return_bar_count),
      status: record.status,
      statusLabel: record.status_display,
      remark: line.quality_remark || '—',
      confirmedBy: record.confirmed_by_name || '—',
      completedBy: record.completed_by_name || '—',
      completedAt: formatDateTime(record.completed_at)
    }))
  );
}
