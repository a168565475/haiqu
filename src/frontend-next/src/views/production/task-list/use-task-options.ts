import { onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { fetchProductionTaskAdvancedFilterOptions, fetchProductionTaskFilterOptions } from '@/api/productionTasks';
import { taskErrorMessage } from './task-error';

/** 读取一组筛选选项；失败时保留报错供重试 */
function useOptionSource<Options>(fetchOptions: () => Promise<Options>) {
  const options = ref(null) as Ref<Options | null>;
  const loading = ref(false);
  const error = ref('');
  let disposed = false;

  async function load() {
    if (options.value || loading.value) return;
    loading.value = true;
    error.value = '';
    try {
      const result = await fetchOptions();
      if (!disposed) options.value = result;
    } catch (cause) {
      if (!disposed) error.value = taskErrorMessage(cause);
    } finally {
      loading.value = false;
    }
  }

  onBeforeUnmount(() => {
    disposed = true;
  });

  return { options, loading, error, load };
}

export const useSalespeople = () => useOptionSource(fetchProductionTaskFilterOptions);
/** 产品和员工数据较多，打开「更多筛选」时才读取 */
export const useAdvancedOptions = () => useOptionSource(fetchProductionTaskAdvancedFilterOptions);
