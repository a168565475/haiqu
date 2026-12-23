import { ref } from 'vue';
import { fetchPurchaseReceiptRecord } from '@/api/inventory';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { ReceiptRecordDetail } from '@/types/inventory';
import type { MaterialStockRecord } from '@/types/materialStockRecords';

/** 原单明细；采购入库还要另取原采购收货单 */
export function useRecordDetail() {
  const detail = ref<MaterialStockRecord>();
  const detailOpen = ref(false);
  const purchaseDocument = ref<ReceiptRecordDetail>();
  const detailLoading = ref(false);
  const detailError = ref('');
  let latest = 0;

  async function show(row: MaterialStockRecord) {
    latest += 1;
    const request = latest;
    detail.value = row;
    detailOpen.value = true;
    detailError.value = '';
    detailLoading.value = false;
    purchaseDocument.value = undefined;
    if (row.movement_label !== '采购入库') return;
    detailLoading.value = true;
    try {
      const record = await fetchPurchaseReceiptRecord(row.origin_id, 'PURCHASE');
      if (request === latest) purchaseDocument.value = record;
    } catch (error) {
      if (request === latest) detailError.value = workbenchErrorMessage(error, '读取原采购收货单');
    } finally {
      if (request === latest) detailLoading.value = false;
    }
  }

  /** 关掉窗口后迟到的结果作废 */
  function dismiss() {
    latest += 1;
  }

  return { detail, detailOpen, purchaseDocument, detailLoading, detailError, show, dismiss };
}
