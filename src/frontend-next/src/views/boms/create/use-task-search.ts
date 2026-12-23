import { computed, onBeforeUnmount, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchBomOptions } from '@/api/boms';
import type { BomOptions, BomProductionTaskProduct } from '@/types/bom';
import { matchesTaskSearch } from './task-products';

export const TASK_ROW_LIMIT = 50;

/** 可建立 BOM 的生产任务产品：先用已加载的选项，输入后再向后端搜索 */
export function useTaskSearch(errorText: (error: unknown) => string) {
  const options = ref<BomOptions | null>(null);
  const optionsLoading = ref(false);
  const keyword = ref('');
  const searching = ref(false);
  const remoteProducts = ref<BomProductionTaskProduct[]>([]);

  // 已经建立过 BOM 的产品不能再选
  const allProducts = computed(() => {
    const products = new Map<string, BomProductionTaskProduct>();
    const sources = [options.value?.production_task_products ?? [], remoteProducts.value];
    sources.flat().forEach(item => {
      if (!item.existing_bom_count) products.set(item.id, item);
    });
    return [...products.values()];
  });
  const matchedProducts = computed(() => allProducts.value.filter(item => matchesTaskSearch(item, keyword.value)));
  const taskRows = computed(() => matchedProducts.value.slice(0, TASK_ROW_LIMIT));
  const hasMoreTasks = computed(() => matchedProducts.value.length > TASK_ROW_LIMIT);

  async function loadOptions() {
    optionsLoading.value = true;
    try {
      options.value = await fetchBomOptions();
    } catch (error) {
      ElMessage.error(errorText(error));
    } finally {
      optionsLoading.value = false;
    }
  }

  let timer: ReturnType<typeof setTimeout> | undefined;
  let latest = 0;

  function cancelSearch() {
    clearTimeout(timer);
    latest += 1;
    searching.value = false;
  }

  async function requestProducts(text: string, request: number) {
    try {
      const result = await fetchBomOptions(text);
      if (request === latest) remoteProducts.value = result.production_task_products;
    } catch (error) {
      if (request === latest) ElMessage.error(errorText(error));
    } finally {
      if (request === latest) searching.value = false;
    }
  }

  function searchTasks(text: string) {
    keyword.value = text;
    cancelSearch();
    const query = text.trim();
    if (!query) {
      remoteProducts.value = [];
      return;
    }
    const request = latest;
    searching.value = true;
    timer = setTimeout(() => requestProducts(query, request), 250);
  }

  onBeforeUnmount(cancelSearch);

  return {
    options,
    optionsLoading,
    keyword,
    searching,
    taskRows,
    hasMoreTasks,
    loadOptions,
    searchTasks
  };
}
