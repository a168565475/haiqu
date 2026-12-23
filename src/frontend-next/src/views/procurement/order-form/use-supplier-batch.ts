import { submitPurchaseSupplierBatch } from '@/api/purchaseGroups';
import { createClientUuid } from '@/utils/clientUuid';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import { syncSetTerm } from '../purchaseSetPricing';
import { groupDraft } from './group-lines';
import { hasNoRemainingPurchase } from './line-quantity';
import { apiErrorMessage, responseStatus } from './order-form-error';
import type { PurchaseLineDraft } from './types';
import type { BatchDraft } from './use-batch-draft';
import type { BulkTerms } from './use-bulk-terms';
import type { FormState } from './use-form-state';
import type { GroupBatch } from './use-group-batch';
import type { LinePayload } from './use-line-payload';
import type { LineSummary } from './use-line-summary';
import type { LineValidation } from './use-line-validation';

interface Dependencies {
  terms: BulkTerms;
  summary: LineSummary;
  validation: LineValidation;
  payload: LinePayload;
  draft: BatchDraft;
  batch: GroupBatch;
}

/** 按供应商保存：先存成待确认，全部填完再统一确认 */
export function useSupplierBatch(state: FormState, dependencies: Dependencies) {
  const { terms, summary, validation, payload, draft, batch } = dependencies;
  const { group, groupEtag, lines, allLines, saving, sourceLoading, canWriteLines, canSubmitSupplierBatch } = state;
  const { supplierBatchReview, pendingSupplierBatch, lastSupplierBatch, batchConflict, currentBatchNumber } = state;
  const { fulfilledSupplierLineIds } = state;

  function openSupplierBatchReview(supplierId: string): void {
    const supplier = summary.supplierBatchOptions.value.find(item => item.id === supplierId);
    if (!canSubmitSupplierBatch.value || !canWriteLines.value || !supplier || !group.value || sourceLoading.value) {
      return;
    }
    supplierBatchReview.value = {
      groupId: group.value.id,
      groupEtag: groupEtag.value,
      supplierName: supplier.name,
      // 弹窗里改的是副本，取消时不影响表格
      lines: summary.selectedLines.value.filter(line => line.supplier_id === supplierId).map(line => ({ ...line })),
      error: ''
    };
  }

  function closeSupplierBatchReview(): void {
    supplierBatchReview.value = null;
  }

  function updateSupplierReviewPrice(row: PurchaseLineDraft, price: string): void {
    row.unit_price = price;
    if (supplierBatchReview.value) supplierBatchReview.value.error = '';
  }

  function updateSupplierReviewDate(row: PurchaseLineDraft, date: string | null): void {
    const review = supplierBatchReview.value;
    if (!review) return;
    row.delivery_date = date ?? '';
    syncSetTerm(review.lines, row, 'delivery_date');
    review.error = '';
  }

  /** 已提交的行按服务器余量重新起算；买足的行移出列表 */
  function applySavedGroup(data: PurchaseGroup, submitted: Set<string>): void {
    const remaining = new Map(data.progress.lines.map(line => [line.id, line]));
    allLines.value = allLines.value.flatMap(line => {
      const id = line.purchase_group_line_id!;
      if (!submitted.has(id)) return [line];
      const source = remaining.get(id);
      if (source && hasNoRemainingPurchase(source)) {
        fulfilledSupplierLineIds.add(id);
        return [];
      }
      const next = source ? groupDraft(source) : { ...line, actual_purchase_quantity: '', actual_bar_count: '' };
      return [
        {
          ...next,
          supplier_id: line.supplier_id,
          delivery_date: line.delivery_date,
          unit_price: '',
          set_pricing: null
        }
      ];
    });
    batch.sortBatchLines();
    terms.refreshBulkSupplier();
    terms.refreshBulkDeliveryDate();
  }

  async function submitPendingSupplierBatch(): Promise<void> {
    const submission = pendingSupplierBatch.value;
    if (!submission || saving.value) return;
    saving.value = true;
    try {
      const { data, etag } = await submitPurchaseSupplierBatch(
        submission.groupId,
        submission.payload,
        submission.groupEtag
      );
      if (pendingSupplierBatch.value !== submission) return;
      group.value = data.group;
      groupEtag.value = etag;
      currentBatchNumber.value = data.batch_number;
      const submitted = new Set(submission.payload.lines.map(line => line.purchase_group_line_id));
      applySavedGroup(data.group, submitted);
      lastSupplierBatch.value = {
        number: data.batch_number,
        supplierName: submission.supplierName,
        lineCount: submitted.size
      };
      pendingSupplierBatch.value = null;
      batchConflict.value = '';
      draft.rememberBatchDraft();
    } catch (error) {
      if (pendingSupplierBatch.value !== submission) return;
      const status = responseStatus(error);
      if (!status || status >= 500) {
        batchConflict.value = '保存结果尚未确认，输入已保留。请重试本次保存。';
      } else {
        pendingSupplierBatch.value = null;
        batchConflict.value = apiErrorMessage(error, '采购保存失败，请核对后重试。');
      }
    } finally {
      saving.value = false;
    }
  }

  async function confirmSupplierBatch(): Promise<void> {
    const review = supplierBatchReview.value;
    if (!review) return;
    const changed = group.value?.id !== review.groupId || groupEtag.value !== review.groupEtag;
    if (!canSubmitSupplierBatch.value || !canWriteLines.value || sourceLoading.value || changed) {
      review.error = '采购需求已变化，请关闭弹窗后重新打开。';
      return;
    }
    const selection = summary.reviewedPurchaseLines.value;
    const error = validation.validateConfirmation(selection, review.lines);
    if (error) {
      review.error = error;
      return;
    }
    const input = { ...payload.batchContent(selection), request_id: createClientUuid(), save_as_draft: true };
    const edited = new Map(review.lines.map(line => [line.purchase_group_line_id, line]));
    for (const line of lines.value) {
      const reviewed = edited.get(line.purchase_group_line_id);
      if (reviewed) {
        line.unit_price = reviewed.unit_price;
        line.delivery_date = reviewed.delivery_date;
      }
    }
    terms.refreshBulkDeliveryDate();
    pendingSupplierBatch.value = {
      groupId: review.groupId,
      groupEtag: review.groupEtag,
      supplierName: review.supplierName,
      payload: input
    };
    supplierBatchReview.value = null;
    await submitPendingSupplierBatch();
  }

  return {
    openSupplierBatchReview,
    closeSupplierBatchReview,
    updateSupplierReviewPrice,
    updateSupplierReviewDate,
    confirmSupplierBatch,
    submitPendingSupplierBatch
  };
}
