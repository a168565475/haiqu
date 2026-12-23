import { computed, onBeforeUnmount, ref } from 'vue';
import { fetchPurchasePlanDetail } from '@/api/purchasePlans';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { PurchasePlanCategory, PurchasePlanDetail, PurchasePlanRow } from '@/types/purchasePlans';

/** 采购批次明细：一次只展开一行，展开时才读取 */
export function usePlanDetail() {
  const expanded = ref('');
  const expandedKeys = computed(() => (expanded.value ? [expanded.value] : []));
  const detail = ref<PurchasePlanDetail | null>(null);
  const detailError = ref('');
  let request: AbortController | undefined;

  function closeDetail() {
    request?.abort();
    expanded.value = '';
    detail.value = null;
    detailError.value = '';
  }

  async function expandRow(row: PurchasePlanRow, openRows: PurchasePlanRow[], category: PurchasePlanCategory) {
    const opened = openRows.some(item => item.id === row.id);
    closeDetail();
    if (!opened) return;
    expanded.value = row.id;
    request = new AbortController();
    const { signal } = request;
    try {
      const result = await fetchPurchasePlanDetail(row.id, row.task_id, category, signal);
      if (!signal.aborted) detail.value = result;
    } catch (error) {
      if (!signal.aborted) detailError.value = workbenchErrorMessage(error, '读取采购批次');
    }
  }

  onBeforeUnmount(() => request?.abort());

  return { expandedKeys, detail, detailError, closeDetail, expandRow };
}
