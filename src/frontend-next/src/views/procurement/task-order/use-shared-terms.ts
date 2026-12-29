import { computed, reactive } from 'vue';
import type { Ref } from 'vue';
import { cellBounds, mergeRows } from '@/utils/mergedCells';
import type { GridTerm } from '../order-form/types';
import { isSameSet, sectionTitles } from './task-lines';
import type { TaskLineDraft } from './task-lines';

/**
 * 供应商、交期默认一行一格，各填各的。整个分类都填成一样了（例如用了“统一设置”）才合成一格，
 * 改一次都改；点“分开选”又各填各的。一套的料必须同一家、同一天，一直合着。
 */
export function useSharedTerms(lines: Ref<TaskLineDraft[]>) {
  const separate = reactive({ supplier_id: new Set<string>(), delivery_date: new Set<string>() });
  const idOf = (line: TaskLineDraft) => line.purchase_group_line_id!;
  const titles = computed(() => sectionTitles(lines.value));

  /** 整个分类都填了，而且填的一样 */
  const unifiedTitles = (field: GridTerm) =>
    computed(() => {
      const values = new Map<string, Set<string>>();
      lines.value.forEach((line, index) => {
        const title = titles.value[index];
        values.set(title, (values.get(title) ?? new Set()).add(line[field] || ''));
      });
      return new Set([...values].filter(([, found]) => found.size === 1 && !found.has('')).map(([title]) => title));
    });
  const unified = { supplier_id: unifiedTitles('supplier_id'), delivery_date: unifiedTitles('delivery_date') };

  function joins(field: GridTerm, previous: number, current: number): boolean {
    const [a, b] = [lines.value[previous], lines.value[current]];
    if (isSameSet(a, b)) return true;
    if (titles.value[previous] !== titles.value[current]) return false;
    if (separate[field].has(idOf(a)) || separate[field].has(idOf(b))) return false;
    return unified[field].value.has(titles.value[current]);
  }

  const sizesOf = (field: GridTerm) =>
    computed(() => mergeRows(lines.value.length, (previous, current) => joins(field, previous, current)));
  const termSizes = { supplier_id: sizesOf('supplier_id'), delivery_date: sizesOf('delivery_date') };
  /** 单价和金额只有一套的料才合成一格 */
  const setSizes = computed(() =>
    mergeRows(lines.value.length, (previous, current) => isSameSet(lines.value[previous], lines.value[current]))
  );

  const rowsAt = (field: GridTerm, row: number) => {
    const { first, last } = cellBounds(termSizes[field].value, row);
    return lines.value.slice(first, last + 1);
  };
  /** 一套的料必须同一家、同一天，不能分开 */
  const canSeparate = (field: GridTerm, row: number) => {
    const [first, ...rest] = rowsAt(field, row);
    return rest.some(line => !isSameSet(first, line));
  };
  const separateTerm = (field: GridTerm, row: number) =>
    rowsAt(field, row).forEach(line => separate[field].add(idOf(line)));
  const rejoinTerm = (field: GridTerm, rows: TaskLineDraft[]) =>
    rows.forEach(line => separate[field].delete(idOf(line)));

  return { termSizes, setSizes, canSeparate, separateTerm, rejoinTerm };
}
