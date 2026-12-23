import { computed, onMounted, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute } from 'vue-router';
import { fetchP4Source, fetchP4Sources } from '@/api/metalProcessingP4';
import type { P4Source } from '@/types/metalProcessingP4';
import { errorText } from './metal-text';

const entryKeys = ['production_task_id', 'product_line_id', 'issue_id'];

async function loadAllSources(filters: Record<string, string>) {
  const first = await fetchP4Sources({ ...filters, page: 1, page_size: 100 });
  const others = Array.from({ length: Math.max(0, first.meta.total_pages - 1) }, (_, index) =>
    fetchP4Sources({ ...filters, page: index + 2, page_size: 100 })
  );
  return [first, ...(await Promise.all(others))].flatMap(result => result.data);
}

/** 左侧来源列表和右侧当前来源。locked：登记窗口开着或正在保存时，不能换来源 */
export function useMetalSources(locked: Ref<boolean>) {
  const route = useRoute();

  const sources = ref<P4Source[]>([]);
  const source = ref<P4Source | null>(null);
  const loading = ref(false);
  const detailLoading = ref(false);
  const error = ref('');
  const search = ref('');
  const sourceStatus = ref('ALL');
  let latestList = 0;
  let latestDetail = 0;

  const queryText = (key: string) => {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  };

  const filteredSources = computed(() => {
    const keyword = search.value.trim().toLowerCase();
    return sources.value.filter(
      row =>
        (sourceStatus.value === 'ALL' || row.status === sourceStatus.value) &&
        [row.issue_number, row.part_name, row.component_identity].some(value =>
          String(value || '')
            .toLowerCase()
            .includes(keyword)
        )
    );
  });

  async function selectSource(row: P4Source) {
    if (locked.value) return;
    latestDetail += 1;
    const request = latestDetail;
    detailLoading.value = true;
    source.value = null;
    try {
      const detail = await fetchP4Source(row.issue_line_id);
      if (request === latestDetail) source.value = detail;
    } catch (cause) {
      if (request === latestDetail) error.value = errorText(cause, '来源详情加载失败。');
    } finally {
      if (request === latestDetail) detailLoading.value = false;
    }
  }

  async function loadSources() {
    if (locked.value) return;
    latestList += 1;
    const request = latestList;
    loading.value = true;
    error.value = '';
    try {
      const requestedId = queryText('source_issue_line_id');
      const entry = entryKeys.map(key => [key, queryText(key)]).filter(([, value]) => value);
      const rows = await loadAllSources(Object.fromEntries(entry));
      if (request !== latestList) return;
      sources.value = rows;
      const wantedId = requestedId || source.value?.issue_line_id;
      const matched = rows.find(row => row.issue_line_id === wantedId);
      if (requestedId && !matched) {
        source.value = null;
        throw new Error('所选金工来源已不可访问或不在当前筛选范围，请重新选择。');
      }
      const current = matched || rows[0];
      if (current) await selectSource(current);
      else {
        latestDetail += 1;
        source.value = null;
      }
    } catch (cause) {
      if (request === latestList) error.value = errorText(cause, '外发材料数据加载失败，请稍后重试。');
    } finally {
      if (request === latestList) loading.value = false;
    }
  }

  onMounted(loadSources);
  watch(() => ['source_issue_line_id', ...entryKeys].map(queryText).join('|'), loadSources);

  return {
    source,
    loading,
    detailLoading,
    error,
    search,
    sourceStatus,
    filteredSources,
    selectSource,
    loadSources
  };
}
