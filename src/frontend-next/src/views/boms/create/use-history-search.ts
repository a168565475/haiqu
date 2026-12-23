import { computed, onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchBoms } from '@/api/boms';
import type { Bom, BomOptions } from '@/types/bom';
import { historyBomLabels } from './task-products';

/** 复制来源：默认列出近期历史 BOM，输入后按任务单号或 BOM 编号搜索 */
export function useHistorySearch(options: Ref<BomOptions | null>, errorText: (error: unknown) => string) {
  const historyKeyword = ref('');
  const results = ref<Bom[] | null>(null);
  const historySearching = ref(false);
  const historyHasMore = ref(false);
  const selectedHistory = ref<{ bom: Bom; label: string } | null>(null);

  const historyRows = computed(() => results.value ?? options.value?.history_boms ?? []);
  const labels = computed(() => historyBomLabels(historyRows.value));

  let timer: ReturnType<typeof setTimeout> | undefined;
  let latest = 0;

  async function requestBoms(query: string, request: number) {
    try {
      const result = await fetchBoms({ q: query, page_size: 100 });
      if (request !== latest) return;
      results.value = result.data;
      historyHasMore.value = result.meta.total > result.data.length;
    } catch (error) {
      if (request === latest) ElMessage.error(errorText(error));
    } finally {
      if (request === latest) historySearching.value = false;
    }
  }

  function searchHistory(text: string) {
    historyKeyword.value = text;
    clearTimeout(timer);
    latest += 1;
    const request = latest;
    const query = text.trim();
    historyHasMore.value = false;
    results.value = query ? [] : null;
    historySearching.value = Boolean(query);
    if (query) timer = setTimeout(() => requestBoms(query, request), 250);
  }

  function selectHistory(bom: Bom | null) {
    selectedHistory.value = bom && { bom, label: labels.value.get(bom.id) ?? bom.bom_number };
  }

  onBeforeUnmount(() => {
    clearTimeout(timer);
    latest += 1;
  });

  return {
    historyKeyword,
    historyRows,
    historySearching,
    historyHasMore,
    selectedHistory,
    searchHistory,
    selectHistory
  };
}
