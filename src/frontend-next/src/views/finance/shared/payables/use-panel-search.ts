import { reactive } from 'vue';

/** 手录、期初、历史三个来源各自的搜索框：点查询后才生效 */
export function usePanelSearch<Key extends string>(sources: Key[]) {
  const blank = () => Object.fromEntries(sources.map(source => [source, ''])) as Record<Key, string>;
  const searchDraft = reactive(blank()) as Record<Key, string>;
  const searchApplied = reactive(blank()) as Record<Key, string>;

  function applySearch(source: Key) {
    searchApplied[source] = searchDraft[source].trim();
  }

  function clearSearch(source: Key) {
    searchDraft[source] = '';
    searchApplied[source] = '';
  }

  return { searchDraft, searchApplied, applySearch, clearSearch };
}
