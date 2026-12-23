import { computed, onBeforeUnmount, ref } from 'vue';
import { fetchPurchaseOrderFilterOptions } from '@/api/purchaseOrders';
import type { PurchaseOrderChoice, PurchaseOrderFilterOptions, PurchaseOrderStatus } from '@/types/purchaseOrder';
import { orderErrorMessage } from './order-error';

const fallbackStatuses: Array<PurchaseOrderChoice<PurchaseOrderStatus>> = [
  { value: 'DRAFT', label: '草稿' },
  { value: 'SUBMITTED', label: '已确认' },
  { value: 'PURCHASING', label: '采购中' },
  { value: 'COMPLETED', label: '已完成采购' }
];

export function useOrderOptions() {
  const options = ref<PurchaseOrderFilterOptions>({ production_tasks: [], suppliers: [], statuses: [] });
  const optionsError = ref('');
  const statusOptions = computed(() => (options.value.statuses?.length ? options.value.statuses : fallbackStatuses));
  let latest = 0;

  async function loadOptions(): Promise<void> {
    latest += 1;
    const request = latest;
    optionsError.value = '';
    try {
      const result = await fetchPurchaseOrderFilterOptions();
      if (request === latest) options.value = result;
    } catch (error) {
      if (request === latest) optionsError.value = orderErrorMessage(error, '采购订单筛选项加载失败，请稍后重试。');
    }
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return { options, optionsError, statusOptions, loadOptions };
}
