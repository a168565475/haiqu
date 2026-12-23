import { onBeforeUnmount, ref } from 'vue';
import { fetchPurchaseContractTemplates } from '@/api/purchaseOrders';

const statuses = [undefined, 'ACTIVE', 'INACTIVE'];
const labels = ['模板总数', '已启用', '已停用'];

/** 没有单独的统计接口，按状态各查一条取总数；取不到的显示“—” */
export function useTemplateStats() {
  const stats = ref<Array<{ label: string; value: number | null }>>(labels.map(label => ({ label, value: null })));
  const statsLoading = ref(false);
  const statsError = ref('');
  let latest = 0;

  async function loadStats(): Promise<void> {
    latest += 1;
    const request = latest;
    statsLoading.value = true;
    statsError.value = '';
    stats.value = labels.map(label => ({ label, value: null }));
    const results = await Promise.allSettled(
      statuses.map(status => fetchPurchaseContractTemplates({ status, page_size: 1 }))
    );
    if (request !== latest) return;
    stats.value = results.map((result, index) => {
      const total = result.status === 'fulfilled' ? result.value.meta?.total : null;
      return { label: labels[index], value: Number.isInteger(total) && total! >= 0 ? total! : null };
    });
    if (stats.value.some(item => item.value === null)) statsError.value = '部分统计加载失败，请刷新重试。';
    statsLoading.value = false;
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return { stats, statsLoading, statsError, loadStats };
}
