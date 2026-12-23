import { ElMessage } from 'element-plus';
import { createPurchaseBatch } from '@/api/purchaseGroups';
import { createPurchaseOrder } from '@/api/purchaseOrders';
import { createClientUuid } from '@/utils/clientUuid';
import { apiErrorMessage, responseStatus } from './order-form-error';
import type { PurchaseLineDraft } from './types';
import type { BatchDraft } from './use-batch-draft';
import type { FormState } from './use-form-state';
import type { LinePayload } from './use-line-payload';
import type { LineSummary } from './use-line-summary';
import type { LineValidation } from './use-line-validation';

interface Dependencies {
  summary: LineSummary;
  validation: LineValidation;
  payload: LinePayload;
  draft: BatchDraft;
  markSaved: () => void;
}

/** 保存整单草稿，或保存后进入确认页 */
export function useSaveOrder(state: FormState, dependencies: Dependencies) {
  const { summary, validation, payload, draft, markSaved } = dependencies;
  const { router, isBatchMode, saving, pendingSupplierBatch, group, groupEtag, batchConflict, batchRequest } = state;

  /** 内容不变时沿用同一个请求号，重试不会重复建批次 */
  function batchInput(selection: PurchaseLineDraft[]) {
    const content = payload.batchContent(selection);
    const signature = JSON.stringify(content);
    if (!batchRequest.id || signature !== batchRequest.signature) batchRequest.id = createClientUuid();
    batchRequest.signature = signature;
    return { ...content, request_id: batchRequest.id };
  }

  async function openNextPage(nextStep: 'list' | 'confirm', orderId: string): Promise<void> {
    if (nextStep === 'confirm') {
      ElMessage.success('采购订单已保存，请核对后确认。');
      await router.push({ name: 'purchase-order-confirm', params: { id: orderId } });
      return;
    }
    ElMessage.success('采购订单草稿已创建。');
    await router.push(
      isBatchMode.value && group.value
        ? { name: 'purchase-group-detail', params: { id: group.value.id } }
        : { name: 'purchase-orders', query: { view: 'orders' } }
    );
  }

  async function createOrder(nextStep: 'list' | 'confirm'): Promise<void> {
    if (saving.value || pendingSupplierBatch.value) return;
    const confirming = nextStep === 'confirm';
    const selection = confirming ? summary.confirmationLines.value : summary.selectedLines.value;
    const message = confirming ? validation.validateConfirmation(selection) : validation.validateDraft(selection);
    if (message) {
      ElMessage.warning(message);
      return;
    }
    saving.value = true;
    try {
      const result =
        isBatchMode.value && group.value
          ? await createPurchaseBatch(group.value.id, batchInput(selection), groupEtag.value)
          : await createPurchaseOrder(payload.buildPayload());
      draft.clearBatchDraft();
      markSaved();
      await openNextPage(nextStep, result.data.id);
    } catch (error) {
      const text = apiErrorMessage(error, '采购订单草稿保存失败，请稍后重试。');
      if (isBatchMode.value) {
        batchConflict.value = responseStatus(error)
          ? text
          : '提交结果尚未确认，输入已保留。可重试相同内容；修改内容前请返回采购需求核对是否已创建批次。';
      }
      ElMessage.error(text);
    } finally {
      saving.value = false;
    }
  }

  return { createOrder, saveDraft: () => createOrder('list') };
}

export type SaveOrder = ReturnType<typeof useSaveOrder>;
