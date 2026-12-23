import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import {
  fetchPurchaseOrderOptions,
  fetchPurchaseOrderSource,
  fetchSamplePurchaseOrderSource
} from '@/api/purchaseOrders';
import type {
  PurchaseOrderBomOption,
  PurchaseOrderProductionTaskOption,
  PurchaseOrderSource
} from '@/types/purchaseOrder';
import { sourceDraft } from './group-lines';
import { apiErrorMessage } from './order-form-error';
import { emptyOptions } from './use-form-state';
import type { FormState } from './use-form-state';

/** 该产品是否已经建过采购需求或采购单 */
export function hasPurchaseDemand(option?: PurchaseOrderBomOption): boolean {
  return Boolean(
    option?.existing_purchase_group_id ||
    option?.blockers?.some(item => ['PURCHASE_GROUP_EXISTS', 'PURCHASE_ORDER_EXISTS'].includes(item.code))
  );
}

const queryValue = (value: unknown) => (typeof value === 'string' ? value : '');

/** 采购来源：选项、选中的订单或打样单，以及从别处带来源进入时的恢复 */
export function useSource(state: FormState) {
  const { route, canAdd, isDetailStep, sourceRequest, options, form, source, sourceOptions, sourceTypeFilter } = state;
  const { selectedTaskId, selectedBomIds, isSampleSource, allLines, lines, sourceBlockerMessage } = state;
  const { optionsLoading, sourceLoading, loadError, sourceError, preselectionError } = state;

  const visibleSourceOptions = computed(() =>
    sourceOptions.value.filter(item => {
      const purchasable = item.can_create && (item.source_type === 'SAMPLE' || item.remaining_product_count !== 0);
      return (
        (purchasable || item.unstarted_purchase_groups?.length) &&
        (sourceTypeFilter.value === 'ALL' || item.source_type === sourceTypeFilter.value)
      );
    })
  );

  function resetBulkTerms(): void {
    state.bulkSupplierCategory.value = null;
    state.bulkSupplierId.value = null;
    state.bulkDeliveryDate.value = '';
  }

  function resetSource(): void {
    source.value = null;
    sourceLoading.value = false;
    allLines.value = [];
    state.selectedSections.value = null;
    state.sectionPickerOpen.value = false;
    selectedBomIds.value = [];
    resetBulkTerms();
    sourceError.value = '';
    preselectionError.value = '';
  }

  function initialBomIds(result: PurchaseOrderSource, selectAvailable: boolean): string[] {
    if (selectAvailable && result.requires_bom_selection) {
      return result.bom_options.flatMap(option =>
        option.can_create && !hasPurchaseDemand(option) && option.bom_id ? [option.bom_id] : []
      );
    }
    const selected = result.bom_options.find(item => item.bom_id === result.selected_bom_id);
    return result.selected_bom_id && result.can_create && !hasPurchaseDemand(selected) ? [result.selected_bom_id] : [];
  }

  function applySource(result: PurchaseOrderSource, selectAvailable = false): void {
    source.value = result;
    selectedBomIds.value = initialBomIds(result, selectAvailable);
    resetBulkTerms();
    if (!form.currencyId && result.default_currency_id) form.currencyId = result.default_currency_id;
    const sourceLines = result.can_create ? result.lines : result.preview_lines;
    const fillPipeWeight = result.can_create && !isSampleSource.value;
    allLines.value = (sourceLines || []).map(line => sourceDraft(line, fillPipeWeight));
    sourceError.value = '';
    if (!result.can_create && !selectedBomIds.value.length) {
      sourceError.value = result.requires_bom_selection
        ? '本单暂无可新建采购需求的产品。'
        : sourceBlockerMessage.value || '当前采购来源暂无可采购的明细。';
    }
  }

  async function fetchOptions() {
    if (!isDetailStep.value) return fetchPurchaseOrderOptions('sources');
    const [detail, sources] = await Promise.all([
      fetchPurchaseOrderOptions('detail'),
      fetchPurchaseOrderOptions('sources')
    ]);
    return {
      ...detail,
      production_tasks: sources.production_tasks || [],
      sample_requests: sources.sample_requests || []
    };
  }

  async function loadOptions(): Promise<void> {
    if (!canAdd.value) {
      optionsLoading.value = false;
      return;
    }
    optionsLoading.value = true;
    loadError.value = '';
    try {
      const result = await fetchOptions();
      options.value = {
        production_tasks: result.production_tasks || [],
        sample_requests: result.sample_requests || [],
        suppliers: result.suppliers || [],
        currencies: result.currencies || [],
        default_currency_id: result.default_currency_id || null
      };
      if (!form.currencyId && result.default_currency_id) form.currencyId = result.default_currency_id;
    } catch (error) {
      options.value = emptyOptions();
      loadError.value = apiErrorMessage(error, '采购订单选项加载失败，请稍后重试。');
    } finally {
      optionsLoading.value = false;
    }
  }

  function clearTask(): void {
    selectedTaskId.value = '';
    resetSource();
  }

  function handleSourceTypeFilterChange(): void {
    if (selectedTaskId.value && !visibleSourceOptions.value.some(item => item.id === selectedTaskId.value)) {
      sourceRequest.id += 1;
      clearTask();
    }
  }

  async function selectTask(task: PurchaseOrderProductionTaskOption): Promise<void> {
    sourceRequest.id += 1;
    const requestId = sourceRequest.id;
    selectedTaskId.value = task.id;
    resetSource();
    sourceLoading.value = true;
    try {
      const result =
        task.source_type === 'SAMPLE'
          ? await fetchSamplePurchaseOrderSource(task.source_id || '')
          : await fetchPurchaseOrderSource(task.id);
      if (requestId !== sourceRequest.id) return;
      applySource(result, true);
    } catch (error) {
      if (requestId !== sourceRequest.id) return;
      const message = apiErrorMessage(error, '采购来源读取失败，请稍后重试。');
      sourceError.value = message;
      ElMessage.warning(message);
    } finally {
      if (requestId === sourceRequest.id) sourceLoading.value = false;
    }
  }

  async function handleTaskSelection(taskId: string): Promise<void> {
    if (!taskId) {
      sourceRequest.id += 1;
      resetSource();
      return;
    }
    const task = visibleSourceOptions.value.find(item => item.id === taskId);
    if (task) await selectTask(task);
    else clearTask();
  }

  /** 从采购跟踪或通知进入：地址里带生产订单，可能还带 BOM。对不上就提示，不改选别的 */
  async function restoreTrackingSource(): Promise<void> {
    const taskId = queryValue(route.query.production_task_id);
    const bomId = queryValue(route.query.bom_id);
    if (!taskId && !bomId) return;
    sourceRequest.id += 1;
    const requestId = sourceRequest.id;
    clearTask();
    sourceTypeFilter.value = 'PRODUCTION';
    if (!taskId) {
      preselectionError.value = '采购跟踪来源信息不完整，请重新选择生产订单和产品 BOM。';
      return;
    }
    sourceLoading.value = true;
    try {
      const result = await fetchPurchaseOrderSource(taskId, bomId || undefined);
      if (requestId !== sourceRequest.id) return;
      if (result.production_task?.id !== taskId) {
        preselectionError.value = '读取到的生产订单与指定来源不一致，请重新选择。';
        return;
      }
      if (bomId && (result.selected_bom_id !== bomId || !result.bom_options.some(item => item.bom_id === bomId))) {
        preselectionError.value = '指定产品 BOM 已不在当前可选来源中，请核对后重新选择。';
        return;
      }
      selectedTaskId.value = taskId;
      applySource(result, !bomId);
    } catch (error) {
      if (requestId === sourceRequest.id) {
        preselectionError.value = apiErrorMessage(error, '采购跟踪来源读取失败，请重试或重新选择。');
      }
    } finally {
      if (requestId === sourceRequest.id) sourceLoading.value = false;
    }
  }

  async function restoreDetailSource(): Promise<void> {
    const sourceType = queryValue(route.query.source_type);
    const sourceId = queryValue(route.query.source_id);
    const bomId = queryValue(route.query.bom_id);
    if (!sourceId || !['PRODUCTION', 'SAMPLE'].includes(sourceType)) {
      ElMessage.warning('采购来源信息不完整，请返回重新选择订单和产品。');
      return;
    }
    const sample = sourceType === 'SAMPLE';
    selectedTaskId.value = sample ? `sample:${sourceId}` : sourceId;
    sourceLoading.value = true;
    try {
      const result = sample
        ? await fetchSamplePurchaseOrderSource(sourceId)
        : await fetchPurchaseOrderSource(sourceId, bomId || undefined);
      applySource(result);
      if (!result.can_create || !lines.value.length) {
        ElMessage.warning(sourceBlockerMessage.value || '当前来源没有可填写的采购明细。');
      }
    } catch (error) {
      ElMessage.warning(apiErrorMessage(error, '所选采购来源已不存在或已发生变化，请返回重新选择。'));
    } finally {
      sourceLoading.value = false;
    }
  }

  async function refreshOptions(): Promise<void> {
    const previousTaskId = selectedTaskId.value;
    await loadOptions();
    if (!previousTaskId || selectedTaskId.value !== previousTaskId) return;
    if (route.query.production_task_id === previousTaskId) {
      await restoreTrackingSource();
      return;
    }
    const task = visibleSourceOptions.value.find(item => item.id === previousTaskId);
    if (task) await selectTask(task);
    else clearTask();
  }

  return {
    visibleSourceOptions,
    resetSource,
    applySource,
    loadOptions,
    refreshOptions,
    handleSourceTypeFilterChange,
    handleTaskSelection,
    restoreTrackingSource,
    restoreDetailSource
  };
}
