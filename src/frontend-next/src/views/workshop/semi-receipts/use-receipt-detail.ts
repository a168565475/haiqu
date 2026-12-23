import { onBeforeUnmount, ref } from 'vue';
import { fetchSemiReceiptRecord } from '@/api/internalReceipts';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { receiptErrorMessage } from './use-semi-records';

/** 来源详情；连续打开几张单时只显示最后一张 */
export function useReceiptDetail() {
  const visible = ref(false);
  const detail = ref<SemiReceiptRecord | null>(null);
  const detailLoading = ref(false);
  const detailError = ref('');
  let latest = 0;

  async function open(row: SemiReceiptRecord) {
    latest += 1;
    const current = latest;
    visible.value = true;
    detailLoading.value = true;
    detail.value = null;
    detailError.value = '';
    try {
      const result = await fetchSemiReceiptRecord(row.id, 'IN');
      if (current === latest) detail.value = result;
    } catch (error) {
      if (current === latest) detailError.value = receiptErrorMessage(error);
    } finally {
      if (current === latest) detailLoading.value = false;
    }
  }

  function close() {
    visible.value = false;
    detail.value = null;
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return { visible, detail, detailLoading, detailError, open, close };
}
