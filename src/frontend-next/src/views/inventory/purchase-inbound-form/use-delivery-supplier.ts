import { computed, ref } from 'vue';
import type { ShallowRef } from 'vue';
import type { DeliveryDetails } from '@/types/inventory';
import type { ReceivingLine } from './receiving-line';

/** 「没下采购单的到货」这一项的值 */
export const UNORDERED = 'UNORDERED';

const textOf = (value: unknown) => (typeof value === 'string' ? value : '');

/** 这家供应商在这一行订了多少、到了多少、还差多少 */
export function supplierTotalsOf(line: ReceivingLine, supplierId: string) {
  return line.supplier_totals?.find(item => item.supplier_id === supplierId);
}

/** 这家还没到的数量，去掉接口小数末尾的 0；没下过单或已到齐返回空 */
export function remainingOf(line: ReceivingLine, supplierId: string): string {
  const remaining = Number(supplierTotalsOf(line, supplierId)?.remaining_quantity || 0);
  if (!Number.isFinite(remaining) || remaining <= 0) return '';
  return remaining.toLocaleString('en-US', { maximumFractionDigits: 4, useGrouping: false });
}

/** 一车货是谁送的：整张表只选一次，不用每行选 */
export function useDeliverySupplier(details: Readonly<ShallowRef<DeliveryDetails | undefined>>) {
  /** 订了货还没到齐的供应商，或「没下采购单的到货」 */
  const choice = ref('');
  /** 没下采购单时，实际是哪家送的 */
  const actualSupplierId = ref('');

  const pending = computed(() => details.value?.pending_suppliers ?? []);
  const suppliers = computed(() => details.value?.suppliers ?? []);
  const unordered = computed(() => choice.value === UNORDERED);
  const supplierId = computed(() => (unordered.value ? actualSupplierId.value : choice.value));
  const supplierName = computed(() => {
    const id = supplierId.value;
    return (
      pending.value.find(item => item.id === id)?.supplier_name ??
      suppliers.value.find(item => item.id === id)?.supplier_name ??
      ''
    );
  });

  /** 草稿里上次选的供应商 */
  function restore(draft: Record<string, unknown>) {
    choice.value = textOf(draft.supplierChoice);
    actualSupplierId.value = textOf(draft.actualSupplierId);
  }

  /** 明细读回来后核对：选的供应商已到齐或不存在就重选；只有一家没到齐时自动选上 */
  function settle() {
    const known = unordered.value || pending.value.some(item => item.id === choice.value);
    if (!known) {
      const [only, ...others] = pending.value;
      if (!only) choice.value = UNORDERED;
      else choice.value = others.length ? '' : only.id;
    }
    if (!suppliers.value.some(item => item.id === actualSupplierId.value)) actualSupplierId.value = '';
  }

  /** 这张表要列哪些物料：订过货的列这家还没到的；没下采购单的列这家供应商做的那几类 */
  function linesFor(lines: ReceivingLine[]): ReceivingLine[] {
    const id = supplierId.value;
    if (!id) return [];
    if (!unordered.value) return lines.filter(line => remainingOf(line, id));
    const categories = suppliers.value.find(item => item.id === id)?.supplier_categories ?? [];
    return lines.filter(line => {
      const category = line.suggested_supplier_category;
      return !category || categories.includes(category) || Boolean(supplierTotalsOf(line, id));
    });
  }

  /** 填数量的那一栏默认带出多少 */
  const defaultQuantity = (line: ReceivingLine) => (unordered.value ? '' : remainingOf(line, supplierId.value));

  const draft = () => ({ supplierChoice: choice.value, actualSupplierId: actualSupplierId.value });

  return {
    choice,
    actualSupplierId,
    pending,
    suppliers,
    unordered,
    supplierId,
    supplierName,
    restore,
    settle,
    linesFor,
    defaultQuantity,
    draft
  };
}
