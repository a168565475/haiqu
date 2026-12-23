import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { createLookalikeRun, createSearchRun, fetchLeadCompanies } from '@/api/outreach';
import type { LeadCompany } from '@/types/outreach';
import { splitWords } from './search-display';
import type { SearchPageState } from './use-search-page';

type Seed = Pick<LeadCompany, 'id' | 'name' | 'country_code'>;

const DEFAULT_COUNT = 10;

/** 按国家和品类搜索 */
export function useManualSearch({ page, load, run }: SearchPageState) {
  const searchVisible = ref(false);
  /** 搜索窗口的两个页签；每次打开先是普通搜索 */
  const searchTab = ref<'normal' | 'guided'>('normal');
  const searchError = ref('');
  const searchForm = reactive({
    markets: [] as string[],
    products: [] as string[],
    buyer_types: [] as string[],
    count: DEFAULT_COUNT
  });
  const maxCount = computed(() => page.value?.settings.companies_per_search || DEFAULT_COUNT);
  const maxMarkets = computed(() => page.value?.settings.max_markets_per_search || 5);

  function openSearch(prefill: { market?: string; product?: string; buyer_type?: string } = {}) {
    Object.assign(searchForm, {
      markets: prefill.market ? [prefill.market] : [],
      products: splitWords(prefill.product),
      buyer_types: splitWords(prefill.buyer_type),
      count: Math.min(DEFAULT_COUNT, maxCount.value)
    });
    searchError.value = '';
    searchTab.value = 'normal';
    searchVisible.value = true;
  }

  async function startSearch() {
    const { length } = searchForm.markets;
    if (!length || !searchForm.products.length) {
      ElMessage.warning('请选国家和品类');
      return;
    }
    const created = await run('search', () => createSearchRun({ ...searchForm }), {
      success: length > 1 ? `已开始搜索（${length} 个国家各搜一次）` : '已开始搜索',
      errorTo: searchError
    });
    if (!created) return;
    searchVisible.value = false;
    await load(true);
  }

  return { searchVisible, searchTab, searchError, searchForm, maxCount, maxMarkets, openSearch, startSearch };
}

/** 找同类：以现有客户为参考，找相似的公司 */
export function useSimilarSearch({ page, load, run }: SearchPageState) {
  const similarVisible = ref(false);
  const similarError = ref('');
  const similarForm = reactive({ seed_ids: [] as string[], market: '', dimensions: [] as string[] });
  const seedOptions = ref<Seed[]>([]);
  const seedLoading = ref(false);
  let latest = 0;

  async function searchSeeds(keyword: string) {
    latest += 1;
    const request = latest;
    seedLoading.value = true;
    try {
      const result = await fetchLeadCompanies({ q: keyword.trim(), page_size: 20 });
      if (request !== latest) return;
      const isChosen = (item: Seed) => similarForm.seed_ids.includes(item.id);
      // 已选的公司要留在选项里，否则只会显示成编号
      seedOptions.value = [...seedOptions.value.filter(isChosen), ...result.data.filter(item => !isChosen(item))];
    } catch {
      // 下拉搜不到就空着
    } finally {
      if (request === latest) seedLoading.value = false;
    }
  }

  function openSimilar(seed?: Seed) {
    Object.assign(similarForm, {
      seed_ids: seed ? [seed.id] : [],
      market: '',
      dimensions: [...(page.value?.options.lookalike_default ?? [])]
    });
    seedOptions.value = seed ? [seed] : [];
    similarError.value = '';
    similarVisible.value = true;
  }

  async function startSimilar() {
    if (!similarForm.seed_ids.length) {
      ElMessage.warning('请选参考公司');
      return;
    }
    if (!similarForm.dimensions.length) {
      ElMessage.warning('请选比较哪些方面');
      return;
    }
    const payload = { ...similarForm, market: similarForm.market || undefined };
    const created = await run('similar', () => createLookalikeRun(payload), {
      success: '已开始搜索',
      errorTo: similarError
    });
    if (!created) return;
    similarVisible.value = false;
    await load(true);
  }

  return {
    similarVisible,
    similarError,
    similarForm,
    seedOptions,
    seedLoading,
    searchSeeds,
    openSimilar,
    startSimilar
  };
}
