import { ref } from 'vue';
import { cellBounds, mergeRows } from '@/views/procurement/task-order/merged-cells';
import type { ReceivingRow } from './receiving-line';

/** 供应商默认一行一格。一张表里都是同一家才合成一格，改一次都改；点“分开选”又各选各的 */
export function useSharedSupplier() {
  const separate = ref(new Set<string>());

  function supplierSizes(rows: ReceivingRow[]) {
    const chosen = new Set(rows.map(row => row.supplierId));
    const unified = chosen.size === 1 && !chosen.has('');
    const apart = (row: ReceivingRow) => separate.value.has(row.line.id);
    return mergeRows(rows.length, (above, below) => unified && !apart(rows[above]!) && !apart(rows[below]!));
  }
  /** 和这一行共用供应商那一格的几行 */
  function supplierRows(rows: ReceivingRow[], index: number) {
    const { first, last } = cellBounds(supplierSizes(rows), index);
    return rows.slice(first, last + 1);
  }
  const separateSuppliers = (rows: ReceivingRow[]) => rows.forEach(row => separate.value.add(row.line.id));
  const rejoinSuppliers = (rows: ReceivingRow[]) => rows.forEach(row => separate.value.delete(row.line.id));

  return { supplierSizes, supplierRows, separateSuppliers, rejoinSuppliers };
}
