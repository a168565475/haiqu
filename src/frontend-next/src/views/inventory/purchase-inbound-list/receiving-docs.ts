import { fetchProcurementInboundOrders } from '@/api/inventory';
import { DOC_LIMIT, joinNote } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import type { ProcurementInboundOrder } from '@/types/inventory';
import {
  acceptsReceiving,
  displayProductField,
  receivingActionLabel,
  sourceNumber,
  supplierText
} from './inbound-order';

export interface ReceivingTarget {
  row: ProcurementInboundOrder;
  /** 只有旧的按采购单收货才分区；生产任务各类材料在一张表上，打样单整单收 */
  section?: string;
}

const productNames = (row: ProcurementInboundOrder) =>
  [...new Set(displayProductField(row, 'product_name').split('、'))].join('、');

function targetsOf(row: ProcurementInboundOrder) {
  const whole = { key: 'all', label: receivingActionLabel(row), value: { row } as ReceivingTarget };
  if (row.task_receipts) return [whole];
  const sections = (row.receiving_sections ?? []).map(section => ({
    key: section.id,
    label: section.name,
    value: { row, section: section.id } as ReceivingTarget
  }));
  return row.source_type === 'SAMPLE' ? [whole, ...sections] : sections;
}

/** 名单太长时只写前几家，其余用总数带过 */
const NAMED_SUPPLIERS = 3;

/** 这张单还在等谁的货：按任务收货的行直接说供应商的名字 */
function waitingNote(row: ProcurementInboundOrder): string {
  const pending = row.pending_suppliers ?? [];
  if (pending.length > NAMED_SUPPLIERS) {
    return `还在等：${pending.slice(0, NAMED_SUPPLIERS).join('、')}等 ${pending.length} 家`;
  }
  if (pending.length) return `还在等：${pending.join('、')}`;
  return row.task_receipts
    ? supplierText(row)
    : joinNote([supplierText(row), `还有 ${row.remaining_line_count} 样没到`]);
}

/** 供应商送货来时收货 */
export const receivingGuide: DocGuide<ReceivingTarget> = {
  key: 'receiving',
  title: '教我收货',
  question: '供应商送来的是哪张单的货？点一下就开始。',
  placeholder: '打任务单号、采购单号或供应商',
  empty: '现在没有等着收货的单子。',
  note: '看送货单上的单号或供应商来找。',
  choiceLabel: '送的是：',
  async load(q) {
    const orders = await fetchProcurementInboundOrders({ q: q || undefined });
    return orders
      .filter(acceptsReceiving)
      .map(row => ({
        key: row.id,
        title: sourceNumber(row),
        note: joinNote([productNames(row), waitingNote(row)]),
        choices: targetsOf(row)
      }))
      .filter(doc => doc.choices.length)
      .slice(0, DOC_LIMIT);
  }
};
