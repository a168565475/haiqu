import { computed, onBeforeUnmount, ref } from 'vue';
import { fetchSupplierOptions, fetchSupplierStats } from '@/api/suppliers';
import type { SupplierOptions, SupplierStats } from '@/types/supplier';
import { listErrorMessage } from '../list-error';

/** 供应商的筛选选项和统计数字：各自加载、各自报错，不影响列表 */
export function useSupplierSummary() {
  const options = ref<SupplierOptions>({
    supplier_types: [],
    supplier_categories: [],
    payment_cycles: [],
    next_supplier_number: ''
  });
  const stats = ref<SupplierStats | null>(null);
  const optionsLoading = ref(false);
  const statsLoading = ref(false);
  const optionsError = ref('');
  const statsError = ref('');
  let optionsVersion = 0;
  let statsVersion = 0;

  async function loadOptions(): Promise<void> {
    optionsVersion += 1;
    const version = optionsVersion;
    optionsLoading.value = true;
    optionsError.value = '';
    try {
      const response = await fetchSupplierOptions();
      if (version !== optionsVersion) return;
      if (![response.supplier_types, response.supplier_categories, response.payment_cycles].every(Array.isArray)) {
        throw new Error('筛选选项响应不完整');
      }
      options.value = response;
    } catch (error) {
      if (version === optionsVersion) optionsError.value = listErrorMessage(error, '筛选选项加载失败，请刷新重试。');
    } finally {
      if (version === optionsVersion) optionsLoading.value = false;
    }
  }

  async function loadStats(): Promise<void> {
    statsVersion += 1;
    const version = statsVersion;
    statsLoading.value = true;
    statsError.value = '';
    stats.value = null;
    try {
      const response = await fetchSupplierStats();
      if (version !== statsVersion) return;
      const counts = [response.total, response.material, response.finished, response.disabled];
      if (!counts.every(value => Number.isInteger(value) && value >= 0)) throw new Error('供应商统计响应不完整');
      stats.value = response;
    } catch (error) {
      if (version === statsVersion) statsError.value = listErrorMessage(error, '供应商统计加载失败，请刷新重试。');
    } finally {
      if (version === statsVersion) statsLoading.value = false;
    }
  }

  const summaryCards = computed(() => [
    { label: '供应商总数', value: stats.value?.total ?? '—' },
    { label: '材料供应商', value: stats.value?.material ?? '—' },
    { label: '成品供应商', value: stats.value?.finished ?? '—' },
    { label: '已禁用', value: stats.value?.disabled ?? '—' }
  ]);

  onBeforeUnmount(() => {
    optionsVersion += 1;
    statsVersion += 1;
  });

  return {
    options,
    optionsLoading,
    optionsError,
    statsLoading,
    statsError,
    summaryCards,
    loadOptions,
    loadStats
  };
}
