import { computed, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { createClientUuid } from '@/utils/clientUuid';
import { batchInputs, usePurchaseBatchDraft } from '../purchaseBatchDraft';
import { groupDraft } from './group-lines';
import type { PurchaseLineDraft } from './types';
import type { BulkTerms } from './use-bulk-terms';
import type { FormState } from './use-form-state';
import type { Sections } from './use-sections';

const remainingOf = (source: NonNullable<PurchaseLineDraft['batch_source']>) =>
  source.remaining_purchase_quantity ?? source.purchased_quantity;

/** 批次填写进度自动存在本机，离开或刷新后接着填；只存改过的行 */
export function useBatchDraft(state: FormState, terms: BulkTerms, sections: Sections) {
  const { router, route, group, batchType, currentBatchNumber, savedSupplierOrders, canWriteLines } = state;
  const { allLines, selectedSections, sectionPickerOpen, bulkSupplierCategory } = state;
  const batchDrafts = usePurchaseBatchDraft(() => group.value!.id);
  const draftSession = ref('');
  let savedDraftContent = 'null';

  const currentBatchDraft = computed(() => {
    if (!draftSession.value || !group.value || !batchDrafts.isCurrent()) return null;
    const rows = allLines.value.flatMap(line => {
      const source = line.batch_source!;
      const inputs = batchInputs(line);
      if (JSON.stringify(inputs) === JSON.stringify(batchInputs(groupDraft(source)))) return [];
      return [{ id: source.id, remaining: remainingOf(source), inputs }];
    });
    const hasDraft =
      rows.length || savedSupplierOrders.value.length || batchType.value !== 'NORMAL' || bulkSupplierCategory.value;
    if (!hasDraft) return null;
    return {
      sessionId: draftSession.value,
      batchType: batchType.value,
      supplierCategory: bulkSupplierCategory.value,
      rows,
      sections: selectedSections.value ?? undefined
    };
  });

  function rememberBatchDraft(): void {
    if (!draftSession.value || !group.value || !batchDrafts.isCurrent()) return;
    const draft = currentBatchDraft.value;
    const serialized = JSON.stringify(draft);
    if (serialized !== savedDraftContent && batchDrafts.save(draftSession.value, draft)) {
      savedDraftContent = serialized;
    }
  }
  watch(currentBatchDraft, rememberBatchDraft);

  /** 恢复、刷新需求都会更新页面字段，这两种操作不延长草稿期限。 */
  function markDraftSaved(): void {
    savedDraftContent = JSON.stringify(currentBatchDraft.value);
  }

  function clearBatchDraft(): void {
    if (draftSession.value && group.value) batchDrafts.save(draftSession.value, null);
    draftSession.value = '';
  }

  /** 该会话已经确认完，换一个新会话重新开始 */
  function startNewSession(groupId: string): void {
    clearBatchDraft();
    router.replace({
      name: 'purchase-batch-create',
      params: { groupId },
      query: { ...route.query, batch_session_id: createClientUuid() }
    });
  }

  function restoreBatchDraft(): void {
    const draft = batchDrafts.read().find(item => item.sessionId === draftSession.value);
    if (!draft || !group.value) return;
    if (currentBatchNumber.value !== null && !savedSupplierOrders.value.length) {
      startNewSession(group.value.id);
      return;
    }
    batchType.value = draft.batchType;
    bulkSupplierCategory.value = draft.supplierCategory;
    selectedSections.value = draft.sections ?? null;
    sectionPickerOpen.value =
      sections.awaitingSection.value && canWriteLines.value && sections.sectionCounts.value.size > 0;
    const current = new Map(allLines.value.map(line => [line.purchase_group_line_id, line]));
    const changedSets = new Set<string>();
    let skipped = false;
    for (const row of draft.rows) {
      const line = current.get(row.id);
      const source = line?.batch_source;
      if (line && source && row.remaining === remainingOf(source)) {
        Object.assign(line, batchInputs(row.inputs));
      } else {
        // 余量变了：供应商和交期还能用，数量和单价要重填
        skipped = true;
        if (line) {
          line.supplier_id = row.inputs.supplier_id;
          line.delivery_date = row.inputs.delivery_date;
        }
        if (row.inputs.set_pricing) changedSets.add(row.inputs.set_pricing.anchor_id);
      }
    }
    for (const line of allLines.value) {
      if (line.set_pricing && changedSets.has(line.set_pricing.anchor_id)) {
        line.set_pricing = null;
        line.unit_price = '';
      }
    }
    terms.refreshBulkSupplier();
    terms.refreshBulkDeliveryDate();
    if (skipped) ElMessage.warning('部分材料或待采购数量已变化，请按最新余量重新填写这些材料。');
  }

  /** 首次读到需求时绑定会话并恢复填写内容 */
  function attachSession(sessionId: string | undefined): void {
    if (draftSession.value || !sessionId) return;
    draftSession.value = sessionId;
    restoreBatchDraft();
  }

  function detachSession(): void {
    draftSession.value = '';
  }

  const hasDraft = () => currentBatchDraft.value !== null;

  return { hasDraft, rememberBatchDraft, markDraftSaved, clearBatchDraft, attachSession, detachSession };
}

export type BatchDraft = ReturnType<typeof useBatchDraft>;
