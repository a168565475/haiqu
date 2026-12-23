import { computed, ref } from 'vue';
import { downloadSearchRun, fetchSearchRun } from '@/api/outreach';
import type { SearchRun, SearchRunDetail } from '@/types/outreach';
import { runFilename } from './search-display';
import type { SearchPageState } from './use-search-page';

/** 一次搜索找到的公司 */
export function useRunResult({ run }: SearchPageState) {
  const detailVisible = ref(false);
  const detail = ref<SearchRunDetail | null>(null);
  let latest = '';

  const detailTerms = computed(() =>
    Object.values(detail.value?.search_terms ?? {}).flatMap(words =>
      Object.entries(words).map(([english, terms]) => `${english}：${terms.join('、')}`)
    )
  );

  async function openRun(id: string) {
    latest = id;
    detail.value = null;
    detailVisible.value = true;
    const result = await run(`run-${id}`, () => fetchSearchRun(id), { success: '' });
    if (latest !== id) return;
    if (result) detail.value = result;
    // 读取失败时提示已经弹出，留一个一直转圈的空窗口没有意义
    else detailVisible.value = false;
  }

  const download = (item: SearchRun) =>
    run(`download-${item.id}`, () => downloadSearchRun(item.id, runFilename(item)), { success: '' });

  return { detailVisible, detail, detailTerms, openRun, download };
}
