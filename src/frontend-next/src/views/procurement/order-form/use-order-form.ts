import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useAutoSavedDraft, useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import type { PurchaseLineDraft } from './types';
import { useBatchDraft } from './use-batch-draft';
import { useBulkTerms } from './use-bulk-terms';
import { useCreateGroup } from './use-create-group';
import { useDraftFill } from './use-draft-fill';
import { useFinalConfirm } from './use-final-confirm';
import { useFormState } from './use-form-state';
import { useGridNavigation } from './use-grid-navigation';
import { useGroupBatch } from './use-group-batch';
import { useLinePayload } from './use-line-payload';
import { useLineQuantity } from './use-line-quantity';
import { useLineSummary } from './use-line-summary';
import { useLineValidation } from './use-line-validation';
import { useProductSelection } from './use-product-selection';
import { useSaveOrder } from './use-save-order';
import { useSections } from './use-sections';
import { useSource } from './use-source';
import { useSupplierBatch } from './use-supplier-batch';

/** 采购填写页：把各部分接起来，并负责进入、切换和离开页面时的处理 */
export function useOrderForm() {
  const state = useFormState();
  const { router, route, canAdd, isBatchMode, isDetailStep, loadError, sourceRequest } = state;
  const quantity = useLineQuantity(state);
  const summary = useLineSummary(state, quantity);
  const terms = useBulkTerms(state);
  const grid = useGridNavigation(state, terms);
  const sections = useSections(state, quantity, terms);
  const source = useSource(state);
  const selection = useProductSelection(state);
  const creation = useCreateGroup(state, selection);
  const draft = useBatchDraft(state, terms, sections);
  const batch = useGroupBatch(state, sections, draft);
  const draftFill = useDraftFill(state, sections);
  const validation = useLineValidation(state, quantity, summary);
  const payload = useLinePayload(state, quantity);
  // 分批采购会自动存在本机，关掉再进也能接着填；打样单没有这份草稿，需要提醒
  useAutoSavedDraft(draft.hasDraft);
  const { markSaved: markUnchanged } = useUnsavedChanges(
    () => (isBatchMode.value || !isDetailStep.value ? null : state.allLines.value),
    () => !isDetailStep.value || state.allLines.value.length > 0
  );
  function markSaved() {
    markUnchanged();
    draftFill.assistantDraft.reportSaved();
  }
  const order = useSaveOrder(state, { summary, validation, payload, draft, markSaved });
  const supplierBatch = useSupplierBatch(state, { terms, summary, validation, payload, draft, batch });
  const final = useFinalConfirm(state, { quantity, summary, validation, payload, draft, order, markSaved });

  const supplierCreateVisible = ref(false);
  const detailFullscreen = ref(false);
  const pageActive = usePageActive();

  /** 单元格里的输入统一从这里写回明细 */
  function editLine(line: PurchaseLineDraft, changes: Partial<PurchaseLineDraft>): void {
    Object.assign(line, changes);
  }

  async function initializePage(): Promise<void> {
    const requestId = sourceRequest.id;
    const initialPath = route.fullPath;
    await source.loadOptions();
    const outdated = requestId !== sourceRequest.id || initialPath !== route.fullPath;
    if (!canAdd.value || loadError.value || outdated) return;
    if (isBatchMode.value) await batch.loadGroup();
    else if (isDetailStep.value) await source.restoreDetailSource();
    else await source.restoreTrackingSource();
    await draftFill.fillDraft();
  }

  function back(): void {
    if (isBatchMode.value) router.push({ name: 'purchase-group-detail', params: { id: route.params.groupId } });
    else router.push({ name: isDetailStep.value ? 'purchase-order-create' : 'purchase-orders' });
  }

  watch(
    () => route.fullPath,
    () => {
      draft.rememberBatchDraft();
      draft.detachSession();
      sections.editingSetId.value = '';
      state.supplierBatchReview.value = null;
      state.finalBatchReview.value = null;
      sourceRequest.id += 1;
      source.resetSource();
      state.pendingSupplierBatch.value = null;
      state.lastSupplierBatch.value = null;
      state.fulfilledSupplierLineIds.clear();
      state.group.value = null;
      state.groupEtag.value = '';
      state.currentBatchNumber.value = null;
      initializePage();
    }
  );

  function handleWindowKeydown(event: KeyboardEvent): void {
    if (pageActive.value && event.key === 'Escape') detailFullscreen.value = false;
  }

  onMounted(() => {
    window.addEventListener('pagehide', draft.rememberBatchDraft);
    window.addEventListener('keydown', handleWindowKeydown);
    initializePage();
  });
  onBeforeUnmount(() => {
    draft.rememberBatchDraft();
    sourceRequest.id += 1;
    window.removeEventListener('pagehide', draft.rememberBatchDraft);
    window.removeEventListener('keydown', handleWindowKeydown);
  });

  return {
    ...state,
    ...quantity,
    ...summary,
    ...terms,
    ...grid,
    ...sections,
    ...source,
    ...selection,
    ...creation,
    ...batch,
    ...validation,
    ...payload,
    ...order,
    ...supplierBatch,
    ...final,
    ...draftFill,
    supplierCreateVisible,
    detailFullscreen,
    editLine,
    initializePage,
    back
  };
}

export type OrderForm = ReturnType<typeof useOrderForm>;
