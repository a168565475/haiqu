import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { fetchFactoryWorkList } from '@/api/factoryWork';
import { onPageReturn } from '@/composables/usePageActive';
import { taskRequestMessage } from '@/utils/taskFeedback';
import type { FactoryWork } from '@/types/factoryWork';

/** 接口一次给出本人全部工作，搜索、筛选和分页都在本页完成 */
export function useWorkList() {
  const items = ref<FactoryWork[]>([]);
  const loading = ref(true);
  const error = ref('');
  const keyword = ref('');
  const status = ref('');
  const page = ref(1);
  const pageSize = ref(50);
  let request = 0;

  const filtered = computed(() => {
    const text = keyword.value.trim().toLowerCase();
    return items.value.filter(row => {
      if (status.value === 'OVERDUE' && !row.overdue) return false;
      if (status.value && status.value !== 'OVERDUE' && row.status !== status.value) return false;
      const fields = [row.task_number, row.number, row.title, row.assignee, row.manager];
      return !text || fields.some(field => field?.toLowerCase().includes(text));
    });
  });
  const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value));

  async function load() {
    request += 1;
    const current = request;
    loading.value = true;
    error.value = '';
    try {
      const rows = await fetchFactoryWorkList();
      if (current !== request) return;
      items.value = rows;
      page.value = Math.min(page.value, Math.max(1, Math.ceil(filtered.value.length / pageSize.value)));
    } catch (cause) {
      if (current !== request) return;
      items.value = [];
      error.value = taskRequestMessage(cause);
    } finally {
      if (current === request) loading.value = false;
    }
  }

  function reset() {
    keyword.value = '';
    status.value = '';
  }

  watch([keyword, status, pageSize], () => {
    page.value = 1;
  });
  onMounted(load);
  onPageReturn(load);
  onBeforeUnmount(() => {
    request += 1;
  });

  return { items, loading, error, keyword, status, page, pageSize, filtered, visible, load, reset };
}
