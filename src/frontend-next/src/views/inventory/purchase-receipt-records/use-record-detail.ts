import { computed, ref } from 'vue';
import { fetchPurchaseReceiptRecord } from '@/api/inventory';
import type { PurchaseReceiptRecord } from '@/types/inventory';

/** 采购入库记录的详情窗口；连续点开几条时只显示最后一条 */
export function useRecordDetail() {
  const detailOpen = ref(false);
  const detailLoading = ref(false);
  const detailError = ref('');
  const detail = ref<Awaited<ReturnType<typeof fetchPurchaseReceiptRecord>>>();
  const detailRecord = ref<PurchaseReceiptRecord>();
  let latest = 0;

  const receiptReference = computed(() => {
    if (detail.value?.source !== 'PURCHASE' || !detailRecord.value) return undefined;
    const sampleNumber = detail.value.data.sample_number;
    return {
      label: sampleNumber ? '打样单号' : '生产任务单号',
      number: sampleNumber || detailRecord.value.production_task_number,
      purchaseOrderNumber: detailRecord.value.purchase_order_number
    };
  });

  async function openDetail(row: PurchaseReceiptRecord) {
    latest += 1;
    const request = latest;
    detailRecord.value = row;
    detail.value = undefined;
    detailError.value = '';
    detailOpen.value = true;
    detailLoading.value = true;
    try {
      const record = await fetchPurchaseReceiptRecord(row.id, row.source);
      if (request === latest) detail.value = record;
    } catch {
      if (request === latest) detailError.value = '入库记录详情加载失败，请关闭后重试。';
    } finally {
      if (request === latest) detailLoading.value = false;
    }
  }

  /** 关窗或换来源后，迟到的详情不再写回 */
  function dropDetail() {
    latest += 1;
  }

  function closeDetail() {
    detailOpen.value = false;
    dropDetail();
  }

  return {
    detailOpen,
    detailLoading,
    detailError,
    detail,
    detailRecord,
    receiptReference,
    openDetail,
    dropDetail,
    closeDetail
  };
}
