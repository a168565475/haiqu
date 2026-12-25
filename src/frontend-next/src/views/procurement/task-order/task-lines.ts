import { compactDecimal } from '@/utils/compactDecimal';
import { pipeMeters } from '@/utils/pipeQuantities';
import type { PurchaseSetPricing } from '@/types/purchaseOrder';
import type { PurchaseSkipReason, TaskOrderLine, TaskOrderLineInput } from '@/types/taskOrder';
import { groupDraft } from '../order-form/group-lines';
import { isPositiveDecimal, isWeightLine } from '../order-form/line-quantity';
import type { PurchaseLineDraft } from '../order-form/types';
import { purchaseMaterialSpecification } from '../purchaseMaterialDisplay';

/** 待下单表格里的一行：来源资料、填写内容，加上带出的上次采购 */
export interface TaskLineDraft extends PurchaseLineDraft {
  task_line: TaskOrderLine;
  extra: boolean;
}

export const skipReasons: Record<PurchaseSkipReason, string> = {
  IN_STOCK: '有库存',
  SUPPLIED: '客供或外供',
  BOUGHT_OFFLINE: '线下已买',
  OTHER: '其他'
};

/** 待下单：没买够、没标不买、BOM 也没在改的行 */
export const isPending = (line: TaskOrderLine) => !line.is_ordered && !line.skip_reason && !line.blocked_reason;

/** 用户能改的内容，用来判断有没有改过、刷新后要不要接着用 */
export function editable(line: TaskLineDraft) {
  return {
    supplier_id: line.supplier_id,
    delivery_date: line.delivery_date,
    actual_bar_count: line.actual_bar_count,
    actual_purchase_quantity: line.actual_purchase_quantity,
    unit_price: line.unit_price,
    set_pricing: (line.set_pricing ?? null) as PurchaseSetPricing | null,
    extra: line.extra
  };
}

/** 存过的用存的；没存过的带出这个物料上次的供应商和单价，数量默认是还没买的量 */
export function taskDraft(line: TaskOrderLine, extra = Boolean(line.terms.extra)): TaskLineDraft {
  const draft: TaskLineDraft = { ...groupDraft(line), task_line: line, extra };
  const { terms, last_purchase: last } = line;
  if (extra) Object.assign(draft, { actual_purchase_quantity: '', actual_bar_count: '' });
  if (Object.keys(terms).some(key => key !== 'extra')) {
    draft.supplier_id = terms.supplier_id ?? null;
    draft.unit_price = compactDecimal(terms.unit_price, '');
  } else if (last) {
    draft.supplier_id = last.supplier_id;
    draft.unit_price = compactDecimal(last.unit_price, '');
  }
  draft.delivery_date = terms.delivery_date ?? '';
  draft.set_pricing = terms.set_pricing ?? null;
  if (terms.actual_bar_count && draft.raw_bar_length_m && !isWeightLine(draft)) {
    draft.actual_bar_count = String(terms.actual_bar_count);
    draft.actual_purchase_quantity = pipeMeters(draft.actual_bar_count, draft.raw_bar_length_m);
  } else if (terms.actual_purchase_quantity) {
    draft.actual_purchase_quantity = compactDecimal(terms.actual_purchase_quantity, '');
  }
  return draft;
}

/** 定尺管材只交根数，其他交数量；按套计价的行没有单价 */
export function lineInput(line: TaskLineDraft): TaskOrderLineInput {
  const byBar = Boolean(line.raw_bar_length_m) && !isWeightLine(line);
  return {
    id: line.purchase_group_line_id!,
    supplier_id: line.supplier_id || null,
    delivery_date: line.delivery_date || null,
    actual_purchase_quantity: byBar ? null : line.actual_purchase_quantity.trim() || null,
    actual_bar_count: byBar && line.actual_bar_count ? Number(line.actual_bar_count) : null,
    unit_price: line.set_pricing ? null : line.unit_price.trim() || null,
    set_pricing: line.set_pricing ?? null,
    extra: line.extra
  };
}

/** 填了但格式不对的，保存前就要说清楚，不能悄悄丢掉 */
export function formatError(line: TaskLineDraft, quantity: string): string {
  if (line.actual_purchase_quantity.trim() && !isPositiveDecimal(quantity)) return '数量要大于 0，最多 4 位小数';
  if (!line.set_pricing && line.unit_price.trim() && !isPositiveDecimal(line.unit_price)) {
    return '单价要大于 0，最多 4 位小数';
  }
  return '';
}

export function missingTerms(line: TaskLineDraft, quantity: string): string[] {
  return [
    line.supplier_id ? '' : '供应商',
    isPositiveDecimal(quantity) ? '' : '数量',
    line.set_pricing || isPositiveDecimal(line.unit_price) ? '' : '单价',
    line.delivery_date ? '' : '交期'
  ].filter(Boolean);
}

/** 供应商下面的一行小字：说明是哪次带出来的 */
export function supplierHint(line: TaskLineDraft): string {
  const last = line.task_line.last_purchase;
  if (!last) return '没买过，要自己选';
  if (line.supplier_id !== last.supplier_id) return '';
  const day = last.ordered_on.slice(5);
  return last.same_specification ? `带出的是 ${day} 那次的` : `同品名 ${day} 买过，请核对单价`;
}

const unitText = (line: TaskOrderLine) => (line.source_unit_text === 'KG' ? 'kg' : line.source_unit_text);

/** 需求量分两行：管材先说根数，公斤数只作参考，留两位小数 */
export function demandParts(line: TaskOrderLine): { main: string; note: string } {
  const snapshot = line.source_snapshot;
  const bars = snapshot.section_type_snapshot === 'PROFILE' ? snapshot.suggested_bar_count : null;
  if (!bars) return { main: `${compactDecimal(line.required_quantity)} ${unitText(line)}`, note: '' };
  const byWeight = line.source_unit_text === 'KG';
  const amount = byWeight
    ? String(Number(Number(line.required_quantity).toFixed(2)))
    : compactDecimal(line.required_quantity);
  return { main: `${bars} 根`, note: `${byWeight ? '约 ' : ''}${amount} ${unitText(line)}` };
}

export function demandText(line: TaskOrderLine): string {
  const { main, note } = demandParts(line);
  return note ? `${main}，${note}` : main;
}

/** 物料名下面的小字：规格、管材整根长度、颜色。同名同规格的几行靠它分清 */
export function materialNote(line: TaskLineDraft): string {
  const { section_type_snapshot: section, raw_bar_length_m: length } = line.task_line.source_snapshot;
  const color = line.material_color ?? '';
  return [
    purchaseMaterialSpecification(line),
    section === 'PROFILE' && length ? `整根 ${compactDecimal(length)} 米` : '',
    ['—', '无颜色'].includes(color) ? '' : color
  ]
    .filter(text => text && text !== '—')
    .join(' · ');
}

/** 已经买过一部分时说清楚还差多少 */
export function orderedText(line: TaskOrderLine): string {
  const purchased = compactDecimal(line.purchased_quantity, '0');
  if (line.is_ordered || purchased === '0') return '';
  return `已下 ${purchased} ${unitText(line)}`;
}
