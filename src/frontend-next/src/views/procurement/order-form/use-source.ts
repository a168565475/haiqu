import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchPurchaseOrderOptions, fetchSamplePurchaseOrderSource } from '@/api/purchaseOrders';
import type { PurchaseOrderSource } from '@/types/purchaseOrder';
import { sourceDraft } from './group-lines';
import { apiErrorMessage } from './order-form-error';
import { emptyOptions } from './use-form-state';
import type { FormState } from './use-form-state';

/** 打样单：能采购的有哪些、选中的那张要买什么 */
export function useSource(state: FormState) {
  const { router, route, canAdd, isDetailStep, sourceRequest, options, form, source, lines } = state;
  const { sampleOptions, selectedSampleId, selectedSample, sourceBlockerMessage } = state;
  const { optionsLoading, sourceLoading, loadError, sourceError } = state;

  const availableSamples = computed(() => sampleOptions.value.filter(item => item.can_create));
  const canContinue = computed(() => Boolean(source.value?.can_create && lines.value.length));

  function resetSource(): void {
    source.value = null;
    sourceLoading.value = false;
    lines.value = [];
    state.bulkSupplierCategory.value = null;
    state.bulkSupplierId.value = null;
    state.bulkDeliveryDate.value = '';
    sourceError.value = '';
  }

  function applySource(result: PurchaseOrderSource): void {
    resetSource();
    source.value = result;
    if (!form.currencyId && result.default_currency_id) form.currencyId = result.default_currency_id;
    const sourceLines = result.can_create ? result.lines : result.preview_lines;
    lines.value = (sourceLines || []).map(sourceDraft);
    if (!result.can_create) sourceError.value = sourceBlockerMessage.value || '这张打样单暂时没有要采购的明细。';
  }

  async function loadOptions(): Promise<void> {
    if (!canAdd.value) {
      optionsLoading.value = false;
      return;
    }
    optionsLoading.value = true;
    loadError.value = '';
    try {
      const [sources, detail] = await Promise.all([
        fetchPurchaseOrderOptions('sources'),
        isDetailStep.value ? fetchPurchaseOrderOptions('detail') : null
      ]);
      const result = { ...sources, ...detail };
      options.value = {
        production_tasks: [],
        sample_requests: sources.sample_requests || [],
        suppliers: result.suppliers || [],
        currencies: result.currencies || [],
        default_currency_id: result.default_currency_id || null
      };
      if (!form.currencyId && result.default_currency_id) form.currencyId = result.default_currency_id;
    } catch (error) {
      options.value = emptyOptions();
      loadError.value = apiErrorMessage(error, '打样单读取失败，请稍后重试。');
    } finally {
      optionsLoading.value = false;
    }
  }

  async function selectSample(id: string): Promise<void> {
    sourceRequest.id += 1;
    const requestId = sourceRequest.id;
    resetSource();
    selectedSampleId.value = id;
    if (!id) return;
    sourceLoading.value = true;
    try {
      const result = await fetchSamplePurchaseOrderSource(selectedSample.value?.source_id || id);
      if (requestId === sourceRequest.id) applySource(result);
    } catch (error) {
      if (requestId === sourceRequest.id) sourceError.value = apiErrorMessage(error, '打样单读取失败，请稍后重试。');
    } finally {
      if (requestId === sourceRequest.id) sourceLoading.value = false;
    }
  }

  /** 填写页刷新后，按地址里的打样单重新读取 */
  async function restoreDetailSource(): Promise<void> {
    const id = typeof route.query.source_id === 'string' ? route.query.source_id : '';
    if (!id || route.query.source_type !== 'SAMPLE') {
      ElMessage.warning('没有选打样单，请返回重新选择。');
      return;
    }
    await selectSample(id);
    if (sourceError.value) ElMessage.warning(sourceError.value);
  }

  async function refreshOptions(): Promise<void> {
    const previous = selectedSampleId.value;
    await loadOptions();
    await selectSample(availableSamples.value.some(item => item.id === previous) ? previous : '');
  }

  function goToDetails(): void {
    if (!canContinue.value) {
      ElMessage.warning(sourceError.value || '请先选择打样单。');
      return;
    }
    router.push({
      name: 'purchase-order-create-details',
      query: { source_type: 'SAMPLE', source_id: selectedSample.value?.source_id || selectedSampleId.value }
    });
  }

  return {
    availableSamples,
    canContinue,
    resetSource,
    applySource,
    loadOptions,
    refreshOptions,
    selectSample,
    restoreDetailSource,
    goToDetails
  };
}
