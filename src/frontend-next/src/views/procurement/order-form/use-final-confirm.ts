import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import { confirmPurchaseBatchPage } from '@/api/purchaseGroups';
import { confirmVersionedPurchaseOrder, createPurchaseOrder } from '@/api/purchaseOrders';
import { createClientUuid } from '@/utils/clientUuid';
import { useAuthStore } from '@/stores/auth';
import { formatScaled } from '../purchaseAmounts';
import { apiErrorMessage, responseStatus } from './order-form-error';
import type { FinalBatchReview, PurchaseLineDraft } from './types';
import type { BatchDraft } from './use-batch-draft';
import type { FormState } from './use-form-state';
import type { LinePayload } from './use-line-payload';
import type { LineQuantity } from './use-line-quantity';
import type { LineSummary } from './use-line-summary';
import type { LineValidation } from './use-line-validation';
import type { SaveOrder } from './use-save-order';

interface Dependencies {
  quantity: LineQuantity;
  summary: LineSummary;
  validation: LineValidation;
  payload: LinePayload;
  markSaved: () => void;
  draft: BatchDraft;
  order: SaveOrder;
}

/** “确认采购”：弹窗核对供应商、项数和金额，点确认就下单，不再换到确认页 */
export function useFinalConfirm(state: FormState, dependencies: Dependencies) {
  const { quantity, summary, validation, payload, draft, order, markSaved } = dependencies;
  const auth = useAuthStore();
  const { router, group, groupEtag, batchSessionId, currentBatchNumber, savedSupplierOrders, lines, options } = state;
  const { isBatchMode, canWriteLines, canSubmitSupplierBatch, canReadSupplierSheets, sourceLoading, saving } = state;
  const { finalBatchReview, lastSupplierBatch, batchConflict } = state;

  const canConfirmOrder = computed(
    () => auth.user?.is_superuser || auth.hasPermission('procurement.submit_purchaseorder')
  );

  /** 本批已经确认过、又没有新填内容：直接去看采购表 */
  function currentBatchConfirmed(): boolean {
    return Boolean(
      currentBatchNumber.value !== null &&
      !summary.confirmationLines.value.length &&
      canReadSupplierSheets.value &&
      group.value?.batches.some(batch => batch.batch_number === currentBatchNumber.value && batch.status !== 'DRAFT')
    );
  }

  /** 按供应商合计本页填写的明细，顺序和供应商列表一致 */
  function supplierTotals(selection: PurchaseLineDraft[]): FinalBatchReview['additionalSummary'] {
    return options.value.suppliers.flatMap(supplier => {
      const rows = selection.filter(line => line.supplier_id === supplier.id);
      if (!rows.length) return [];
      const amount = rows.reduce((total, line) => total + (quantity.pricedAmount(line) ?? 0n), 0n);
      return [
        {
          supplierId: supplier.id,
          supplier: supplier.supplier_name,
          count: rows.length,
          amount: formatScaled(amount)
        }
      ];
    });
  }

  function openFinalReview(groupId: string, sessionId: string): void {
    if (!canWriteLines.value || !groupEtag.value || sourceLoading.value) return;
    const selection = summary.confirmationLines.value;
    const error = validation.validateConfirmation(selection, lines.value, savedSupplierOrders.value.length > 0);
    if (error) {
      ElMessage.warning(error);
      return;
    }
    const additional = selection.length
      ? { ...payload.batchContent(selection), request_id: createClientUuid() }
      : undefined;
    finalBatchReview.value = {
      groupId,
      etag: groupEtag.value,
      payload: { batch_session_id: sessionId, ...(additional ? { additional } : {}) },
      additionalSummary: supplierTotals(selection),
      skippedCount: selection.length ? lines.value.length - selection.length : 0,
      error: '',
      uncertain: false
    };
  }

  /** 打样单不分批次：弹窗确认后先建单，再确认 */
  function openOrderReview(): void {
    if (sourceLoading.value || saving.value) return;
    const selection = summary.confirmationLines.value;
    const error = validation.validateConfirmation(selection);
    if (error) {
      ElMessage.warning(error);
      return;
    }
    finalBatchReview.value = {
      groupId: '',
      etag: '',
      payload: { batch_session_id: '' },
      additionalSummary: supplierTotals(selection),
      skippedCount: 0,
      error: '',
      uncertain: false
    };
  }

  function confirmPurchase(): void {
    const hasSaved = savedSupplierOrders.value.length > 0;
    if (group.value && canSubmitSupplierBatch.value && (hasSaved || !currentBatchConfirmed())) {
      openFinalReview(group.value.id, batchSessionId.value ?? createClientUuid());
    } else if (group.value && currentBatchConfirmed()) {
      router.push({ name: 'supplier-purchase-sheets', query: { purchase_group_id: group.value.id } });
    } else if (!isBatchMode.value && canConfirmOrder.value) {
      openOrderReview();
    } else {
      // 没有确认权限的人只能存单，由确认页说明后续
      order.createOrder('confirm');
    }
  }

  function closeFinalReview(): void {
    if (!saving.value && !finalBatchReview.value?.uncertain) finalBatchReview.value = null;
  }

  /** 建单成功但确认失败时，单据已经在了，转到它的确认页继续，避免重复建单 */
  async function confirmNewOrder(review: FinalBatchReview): Promise<void> {
    saving.value = true;
    try {
      const { data } = await createPurchaseOrder(payload.buildPayload());
      markSaved();
      let sheets = canReadSupplierSheets.value;
      try {
        await confirmVersionedPurchaseOrder(data.id);
        ElMessage.success('采购订单已确认。');
      } catch (error) {
        sheets = false;
        ElMessage.error(`采购单已保存，但确认没有成功：${apiErrorMessage(error, '请在本页核对后重新确认。')}`);
      }
      finalBatchReview.value = null;
      await router.push(
        sheets
          ? { name: 'supplier-purchase-sheets', query: { purchase_order_id: data.id } }
          : { name: 'purchase-order-confirm', params: { id: data.id } }
      );
    } catch (error) {
      review.error = apiErrorMessage(error, '采购订单保存失败，请核对后重试。');
    } finally {
      saving.value = false;
    }
  }

  async function confirmSavedSupplierOrders(): Promise<void> {
    const review = finalBatchReview.value;
    if (!review || saving.value) return;
    if (!review.groupId) {
      await confirmNewOrder(review);
      return;
    }
    saving.value = true;
    try {
      const result = await confirmPurchaseBatchPage(review.groupId, review.payload, review.etag);
      if (finalBatchReview.value !== review) return;
      draft.clearBatchDraft();
      group.value = result.data;
      groupEtag.value = result.etag;
      finalBatchReview.value = null;
      lastSupplierBatch.value = null;
      ElMessage.success('本批采购已确认。');
      await router.push(
        canReadSupplierSheets.value
          ? { name: 'supplier-purchase-sheets', query: { purchase_group_id: review.groupId } }
          : { name: 'purchase-group-detail', params: { id: review.groupId } }
      );
    } catch (error) {
      if (finalBatchReview.value === review) {
        const status = responseStatus(error);
        review.uncertain = !status || status >= 500;
        review.error = review.uncertain
          ? '确认结果尚未收到，请重试本次确认。'
          : apiErrorMessage(error, '本批采购确认失败，请核对后重试。');
        if (status === 412) batchConflict.value = review.error;
      }
    } finally {
      saving.value = false;
    }
  }

  return { confirmPurchase, closeFinalReview, confirmSavedSupplierOrders };
}
