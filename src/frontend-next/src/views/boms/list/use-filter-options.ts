import { onBeforeUnmount, ref } from 'vue';
import { fetchBomFilterOptions } from '@/api/boms';
import type { BomFilterOptions } from '@/types/bom';
import { bomListError } from './bom-query';

/** 筛选选项单独加载，慢或失败都不影响列表 */
export function useFilterOptions() {
  const options = ref<BomFilterOptions | null>(null);
  const loading = ref(false);
  const error = ref('');
  let latest = 0;

  async function load() {
    latest += 1;
    const request = latest;
    loading.value = true;
    error.value = '';
    try {
      const result = await fetchBomFilterOptions();
      if (request === latest) options.value = result;
    } catch (cause) {
      if (request === latest) error.value = bomListError(cause);
    } finally {
      if (request === latest) loading.value = false;
    }
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return { options, loading, error, load };
}
