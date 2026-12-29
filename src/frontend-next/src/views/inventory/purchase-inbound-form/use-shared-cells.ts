import { reactive } from 'vue';
import { cellBounds, mergeRows } from '@/views/procurement/task-order/merged-cells';
import type { ReceivingRow } from './receiving-line';

/** 能几行合填一次的列 */
export type SharedField = 'supplierId' | 'zoneId';

/**
 * 供应商、存放位置默认一行一格。一张表里都一样才合成一格，改一次都改；点“分开选”又各选各的。
 * 供应商有一样没选就不合；位置只看选过的，没选的自己占一格。
 */
export function useSharedCells() {
  const separate = reactive({ supplierId: new Set<string>(), zoneId: new Set<string>() });

  function sharedSizes(field: SharedField, rows: ReceivingRow[]) {
    const values = new Set(rows.map(row => row[field]));
    if (field === 'zoneId') values.delete('');
    const unified = values.size === 1 && !values.has('');
    const alone = (row: ReceivingRow) => !row[field] || separate[field].has(row.line.id);
    return mergeRows(rows.length, (above, below) => unified && !alone(rows[above]!) && !alone(rows[below]!));
  }
  /** 和这一行共用这一格的几行 */
  function sharedRows(field: SharedField, rows: ReceivingRow[], index: number) {
    const { first, last } = cellBounds(sharedSizes(field, rows), index);
    return rows.slice(first, last + 1);
  }
  const separateRows = (field: SharedField, rows: ReceivingRow[]) =>
    rows.forEach(row => separate[field].add(row.line.id));
  const rejoinRows = (field: SharedField, rows: ReceivingRow[]) =>
    rows.forEach(row => separate[field].delete(row.line.id));

  return { sharedSizes, sharedRows, separateRows, rejoinRows };
}
