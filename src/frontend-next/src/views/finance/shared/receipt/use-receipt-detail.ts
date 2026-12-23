import { onBeforeUnmount, ref } from 'vue';
import { isCancel } from 'axios';
import { fetchFinanceReceipt } from '@/api/financeReceipts';
import type { Receipt } from '@/types/financeReceipts';
import { requestMessage } from '../request-error';

/** 收款详情窗口：打开时读最新单据，只采用最后一次点开的 */
export function useReceiptDetail() {
  const detail = ref(false);
  const record = ref<Receipt>();
  const detailLoading = ref(false);
  const detailError = ref('');
  let controller: AbortController | undefined;

  function stopReading() {
    controller?.abort();
    controller = undefined;
    detailLoading.value = false;
  }

  async function openDetail(row: Pick<Receipt, 'id'>) {
    stopReading();
    const request = new AbortController();
    controller = request;
    detail.value = true;
    record.value = undefined;
    detailLoading.value = true;
    detailError.value = '';
    try {
      const value = await fetchFinanceReceipt(row.id, request.signal);
      if (controller === request) record.value = value;
    } catch (error) {
      if (controller === request && !isCancel(error)) detailError.value = requestMessage(error);
    } finally {
      if (controller === request) detailLoading.value = false;
    }
  }

  /** 传入编号时，只有正在看的就是这一张才关闭 */
  function closeDetail(id?: string) {
    if (id && record.value?.id !== id) return;
    stopReading();
    detail.value = false;
    record.value = undefined;
  }

  async function refreshDetail(row: Pick<Receipt, 'id'>) {
    if (detail.value && record.value?.id === row.id) await openDetail(row);
  }

  onBeforeUnmount(stopReading);

  return { detail, record, detailLoading, detailError, openDetail, closeDetail, refreshDetail };
}
