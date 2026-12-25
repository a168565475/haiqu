import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import type { PurchaseLineDraft } from './types';
import { useBulkTerms } from './use-bulk-terms';
import { useFinalConfirm } from './use-final-confirm';
import { useFormState } from './use-form-state';
import { useGridNavigation } from './use-grid-navigation';
import { useLinePayload } from './use-line-payload';
import { useLineQuantity } from './use-line-quantity';
import { useLineSummary } from './use-line-summary';
import { useLineValidation } from './use-line-validation';
import { useSource } from './use-source';

/** 打样采购填写页：把各部分接起来，并负责进入、切换和离开页面时的处理 */
export function useOrderForm() {
  const state = useFormState();
  const { router, route, canAdd, isDetailStep, loadError, sourceRequest } = state;
  const quantity = useLineQuantity(state);
  const summary = useLineSummary(state, quantity);
  const terms = useBulkTerms(state);
  const grid = useGridNavigation(state, terms);
  const source = useSource(state);
  const validation = useLineValidation(state, quantity);
  const payload = useLinePayload(state, quantity);
  const { markSaved } = useUnsavedChanges(
    () => (isDetailStep.value ? state.lines.value : null),
    () => !isDetailStep.value || state.lines.value.length > 0
  );
  const final = useFinalConfirm(state, { quantity, validation, payload, markSaved });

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
    if (isDetailStep.value) await source.restoreDetailSource();
  }

  const back = () =>
    router.push(
      isDetailStep.value ? { name: 'purchase-order-create' } : { name: 'purchase-orders', query: { view: 'orders' } }
    );

  watch(
    () => route.fullPath,
    () => {
      state.finalReview.value = null;
      state.selectedSampleId.value = '';
      sourceRequest.id += 1;
      source.resetSource();
      initializePage();
    }
  );

  function handleWindowKeydown(event: KeyboardEvent): void {
    if (pageActive.value && event.key === 'Escape') detailFullscreen.value = false;
  }

  onMounted(() => {
    window.addEventListener('keydown', handleWindowKeydown);
    initializePage();
  });
  onBeforeUnmount(() => {
    sourceRequest.id += 1;
    window.removeEventListener('keydown', handleWindowKeydown);
  });

  return {
    ...state,
    ...quantity,
    ...summary,
    ...terms,
    ...grid,
    ...source,
    ...validation,
    ...payload,
    ...final,
    /** 按套计价只有采购单页面能用 */
    editingSetId: ref(''),
    detailFullscreen,
    editLine,
    initializePage,
    back
  };
}

export type OrderForm = ReturnType<typeof useOrderForm>;
