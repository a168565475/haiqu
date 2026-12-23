import { computed, onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { fetchWorkReportProductOptions, fetchWorkReportTaskOptions } from '@/api/workshopReporting';
import type { WorkReportProductOption, WorkReportTaskOption } from '@/types/workshopReporting';
import { recordsError, withSelected } from './report-format';
import type { WorkshopFilter } from './report-scope';

export type OptionKind = 'tasks' | 'products';

/** 生产任务单和订单产品两个多选框：按所选车间远程搜索，只采用最后一次结果 */
export function useReportOptions(draftWorkshop: Ref<WorkshopFilter>) {
  const selectedTasks = ref<WorkReportTaskOption[]>([]);
  const selectedProducts = ref<WorkReportProductOption[]>([]);
  const foundTasks = ref<WorkReportTaskOption[]>([]);
  const foundProducts = ref<WorkReportProductOption[]>([]);
  const optionsLoading = ref({ tasks: false, products: false });
  const optionsError = ref('');
  const optionRequests = { tasks: 0, products: 0 };

  const taskOptions = computed(() => withSelected(foundTasks.value, selectedTasks.value));
  const productOptions = computed(() => withSelected(foundProducts.value, selectedProducts.value));

  function clearOptions(kind: OptionKind) {
    optionRequests[kind] += 1;
    optionsLoading.value[kind] = false;
    if (kind === 'tasks') foundTasks.value = [];
    else foundProducts.value = [];
    optionsError.value = '';
  }

  async function searchOptions(kind: OptionKind, query = '') {
    optionRequests[kind] += 1;
    const requestId = optionRequests[kind];
    optionsLoading.value[kind] = true;
    optionsError.value = '';
    const params = { ...draftWorkshop.value, q: query.trim() || undefined };
    try {
      if (kind === 'tasks') {
        const options = await fetchWorkReportTaskOptions(params);
        if (requestId === optionRequests.tasks) foundTasks.value = options;
      } else {
        const options = await fetchWorkReportProductOptions({
          ...params,
          production_task_ids: selectedTasks.value.map(item => item.id)
        });
        if (requestId === optionRequests.products) foundProducts.value = options;
      }
    } catch (error) {
      if (requestId !== optionRequests[kind]) return;
      clearOptions(kind);
      optionsError.value = recordsError(error, '筛选选项加载失败，请重试。');
    } finally {
      if (requestId === optionRequests[kind]) optionsLoading.value[kind] = false;
    }
  }

  function changeTasks() {
    if (selectedTasks.value.length) {
      const ids = new Set(selectedTasks.value.map(item => item.id));
      selectedProducts.value = selectedProducts.value.filter(item => ids.has(item.production_task_id));
    }
    clearOptions('products');
  }

  function changeWorkshop() {
    clearOptions('tasks');
    clearOptions('products');
  }

  function clearSelection() {
    selectedTasks.value = [];
    selectedProducts.value = [];
  }

  onBeforeUnmount(() => {
    optionRequests.tasks += 1;
    optionRequests.products += 1;
  });

  return {
    selectedTasks,
    selectedProducts,
    taskOptions,
    productOptions,
    optionsLoading,
    optionsError,
    searchOptions,
    changeTasks,
    changeWorkshop,
    clearSelection
  };
}
