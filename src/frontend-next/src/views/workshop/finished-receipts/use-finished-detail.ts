import { onBeforeUnmount, ref } from 'vue';
import { fetchFinishedRecord } from '@/api/finishedReceipts';
import type { FinishedRecord } from '@/types/finishedReceipts';
import { recordErrorMessage } from './use-finished-records';

/** 单张入库单的来源详情，以及一次交多个颜色时的分款明细 */
export function useFinishedDetail() {
  const visible = ref(false);
  const detail = ref<FinishedRecord>();
  const detailLoading = ref(false);
  const detailError = ref('');
  const batchVisible = ref(false);
  const batchTarget = ref<FinishedRecord>();
  let latest = 0;

  async function show(id: string) {
    latest += 1;
    const current = latest;
    visible.value = true;
    detail.value = undefined;
    detailError.value = '';
    detailLoading.value = true;
    try {
      const value = await fetchFinishedRecord(id);
      if (current === latest) detail.value = value;
    } catch (error) {
      if (current === latest) detailError.value = recordErrorMessage(error);
    } finally {
      if (current === latest) detailLoading.value = false;
    }
  }

  function open(row: FinishedRecord) {
    if (!row.batch_items?.length) {
      show(row.id);
      return;
    }
    batchTarget.value = row;
    batchVisible.value = true;
  }

  function closeAll() {
    visible.value = false;
    batchVisible.value = false;
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return { visible, detail, detailLoading, detailError, batchVisible, batchTarget, show, open, closeAll };
}
